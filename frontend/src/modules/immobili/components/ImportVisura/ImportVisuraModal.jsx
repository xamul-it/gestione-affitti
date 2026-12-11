import { useId, useRef, useState } from 'react';
import { AlertTriangle, CircleCheck, FileText, FileUp, X } from 'lucide-react';
import { visuraImportAPI } from '../../services/immobiliAPI';
import { formatApiError } from '../../../../utils/errorHandling';
import { FormModal } from '../../../../core/components/FormBuilder/FormModal';
import { ConfirmDialog } from '../../../../core/components/common/ConfirmDialog';
import { LoadingSpinner } from '../../../../core/components/common/LoadingSpinner';
import { Badge, Button, FormField } from '../../../../components/UI';
import { haAreCa } from '../../utils/superficie';
import { RURALITA } from '../../utils/ruralita';
import './ImportVisuraModal.css';

/**
 * "Carica da documento" for unità immobiliari.
 *
 * Step 1: choose document type + one or more PDFs (drag & drop or picker).
 * Step 2: the files are processed as a queue, one at a time: the backend
 *         builds a proposal (nothing saved), the user reviews it (every row
 *         can be deselected, tipo is required for new units) and imports or
 *         skips it, then the next file is analysed. Analysing only after the
 *         previous import keeps anagrafiche shared by several visure from
 *         being proposed twice.
 * Step 3: per-file outcome and totals.
 *
 * Units and land parcels have the same review (changes, rights, closures);
 * the handlers take the section ("unita" or "terreni") of the bene. New land
 * parcels are listed by group of intestati, shown once per group.
 */

const TIPI_DOCUMENTO = [{ value: 'VISURA_CATASTALE', label: 'Visura catastale' }];

const TIPO_DIRITTO_LABELS = {
  PROPRIETARIO: 'Proprietà',
  COMPROPRIETARIO: 'Comproprietà',
  USUFRUTTUARIO: 'Usufrutto',
  NUDA_PROPRIETA: 'Nuda proprietà',
  USO: 'Uso',
  ABITAZIONE: 'Abitazione',
  SUPERFICIE: 'Superficie',
  ENFITEUSI: 'Enfiteusi',
  ALTRO: 'Altro',
};

const CAMPO_LABELS = {
  categoria_catastale_id: 'Categoria catastale',
  rendita_catastale: 'Rendita',
  superficie_mq: 'Superficie (m²)',
  indirizzo: 'Indirizzo',
  piano: 'Piano',
  note_catastali: 'Dati catastali (note)',
  partita: 'Partita',
  porzioni: 'Porzioni',
  ruralita: 'Annotazione di ruralità',
};

const CAMPI_SOGGETTO_LABELS = {
  codice_fiscale: 'codice fiscale',
  data_nascita: 'data di nascita',
  luogo_nascita: 'luogo di nascita',
};

// Fallback when the proposal carries no suggestions (the server adds the types already in use).
const TIPI_SUGGERITI = ['Appartamento', 'Ufficio', 'Negozio', 'Magazzino', 'Box', 'Posto auto', 'Cantina', 'Laboratorio'];

const unitLabel = (u) => `foglio ${u.foglio} particella ${u.particella} sub ${u.subalterno || '-'}`;

const terrenoLabel = (t) => `foglio ${t.foglio} particella ${t.particella}${t.denominatore ? `/${t.denominatore}` : ''}`;

const formatEuro = (v) => (v === null || v === undefined ? '—'
  : Number(v).toLocaleString('it-IT', { minimumFractionDigits: 2, maximumFractionDigits: 2 }));

const qualitaLabel = (t) => [...new Set(t.porzioni.map((p) => `${p.qualita}${p.classe ? ` ${p.classe}` : ''}`))].join(', ');

const porzioniLabel = (porzioni) => (porzioni || [])
  .map((p) => `${p.porzione ? `${p.porzione} ` : ''}${p.qualita} ${haAreCa(p.superficie_mq)}`)
  .join('; ');

const dirittoLabel = (d) => `${d.nominativo}: ${TIPO_DIRITTO_LABELS[d.tipo_diritto] || d.tipo_diritto}${quotaLabel(d)}`;

const formatValue = (v) => (v === null || v === undefined || v === '' ? '—' : String(v));

// ISO date (YYYY-MM-DD) as dd/mm/yyyy, without going through a timezone.
const formatData = (iso) => (iso ? iso.split('-').reverse().join('/') : '');

// Yesterday as YYYY-MM-DD in local time: a right ending today would still be open today.
const ieri = () => {
  const d = new Date();
  d.setDate(d.getDate() - 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
};

const minData = (a, b) => (a && b ? (a < b ? a : b) : a || b);

const quotaLabel = (x) => (x.quota_numeratore != null ? ` ${x.quota_numeratore}/${x.quota_denominatore}` : '');

const ruralitaLabel = (v) => (v ? RURALITA[v] || v : '—');

// Proposed only from "ruralità accertata": the user picks abitativa or strumentale.
function RuralitaSelect({ unita, value, onChange, disabled = false }) {
  return (
    <select
      className="visura-select"
      aria-label={`Annotazione di ruralità ${unitLabel(unita)}`}
      value={value}
      disabled={disabled}
      onChange={(e) => onChange(e.target.value)}
    >
      {Object.entries(RURALITA).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
    </select>
  );
}

const MOTIVI_CHIUSURA = { assente: 'non più indicato nella visura', quota_cambiata: 'quota cambiata' };

function DataFine({ label, value, min, max, onChange }) {
  const errorId = useId();
  return (
    <label className={`visura-field visura-data-fine${!value ? ' visura-field--missing' : ''}`}>
      Data di fine *
      <input
        type="date"
        // The visible "Data di fine" plus the right it belongs to: several of these fields can be on screen.
        aria-label={`Data di fine ${label}`}
        aria-required="true"
        aria-invalid={!value}
        aria-describedby={!value ? errorId : undefined}
        min={min || undefined}
        max={max || undefined}
        value={value || ''}
        onChange={(e) => onChange(e.target.value || null)}
      />
      {!value && <span id={errorId} className="visura-field__error">Obbligatoria</span>}
    </label>
  );
}

function DirittiList({ unita, dataVisura, onToggle, onDataFine }) {
  const baseId = useId();
  if (!unita.diritti.length) return null;
  return (
    <ul className="visura-diritti">
      {unita.diritti.map((d, idx) => (
        <li key={`${d.soggetto_key}-${d.tipo_diritto}`}>
          {d.azione === 'crea' ? (
            <>
              <label>
                <input
                  type="checkbox"
                  checked={d.selezionato}
                  disabled={!unita.selezionato}
                  aria-describedby={d.superato ? `${baseId}-${idx}` : undefined}
                  onChange={(e) => onToggle(idx, e.target.checked)}
                />
                {' '}{d.nominativo}: {TIPO_DIRITTO_LABELS[d.tipo_diritto] || d.tipo_diritto}{quotaLabel(d)}
              </label>
              {d.superato && (
                <span id={`${baseId}-${idx}`} className="visura-muted visura-nota">
                  Superato dalla visura del {formatData(unita.data_visura_piu_recente)}: selezionalo per
                  registrarlo come diritto già concluso
                </span>
              )}
              {d.superato && d.selezionato && unita.selezionato && (
                <DataFine
                  label={`${d.nominativo}: ${TIPO_DIRITTO_LABELS[d.tipo_diritto] || d.tipo_diritto}${quotaLabel(d)}`}
                  value={d.data_fine}
                  min={dataVisura}
                  max={minData(unita.data_visura_piu_recente, ieri())}
                  onChange={(v) => onDataFine(idx, v)}
                />
              )}
            </>
          ) : (
            <span className="visura-muted">
              {d.nominativo}: {TIPO_DIRITTO_LABELS[d.tipo_diritto] || d.tipo_diritto} (già presente)
            </span>
          )}
        </li>
      ))}
    </ul>
  );
}

function ChiusureList({ unita, dataVisura, onChange }) {
  const baseId = useId();
  if (!unita.chiusure?.length) return null;
  return (
    <div className="visura-chiusure">
      <h4 className="visura-chiusure__titolo">Diritti da chiudere</h4>
      <ul className="visura-diritti">
        {unita.chiusure.map((c, idx) => {
          const label = `${c.nominativo}: ${c.tipo_nome}${quotaLabel(c)}`;
          const legata = Boolean(c.soggetto_key);
          return (
            <li key={c.relazione_id}>
              <label>
                <input
                  type="checkbox"
                  checked={c.selezionato}
                  disabled={!unita.selezionato || legata}
                  aria-describedby={`${baseId}-${idx}`}
                  onChange={(e) => onChange(idx, { selezionato: e.target.checked })}
                />
                {' '}Chiudi {label}
              </label>
              <span id={`${baseId}-${idx}`} className="visura-muted">
                {' '}· {MOTIVI_CHIUSURA[c.motivo] || c.motivo}{legata ? ', si chiude insieme al nuovo diritto' : ''}
              </span>
              {c.selezionato && unita.selezionato && (
                <DataFine
                  label={label}
                  value={c.data_fine}
                  min={c.data_inizio}
                  max={legata ? minData(dataVisura, ieri()) : dataVisura}
                  onChange={(v) => onChange(idx, { data_fine: v })}
                />
              )}
              {c.origine_data && (
                <p className="visura-muted visura-chiusure__origine">Data proposta da: {c.origine_data}</p>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function TerrenoRiga({ terreno: t }) {
  return (
    <>
      <strong>{t.comune} · {terrenoLabel(t)}</strong> · {qualitaLabel(t)} · {haAreCa(t.superficie_mq)}
      {' '}· <abbr title="Reddito dominicale">R.D.</abbr> € {formatEuro(t.reddito_dominicale)}
      {' '}· <abbr title="Reddito agrario">R.A.</abbr> € {formatEuro(t.reddito_agrario)}
      {t.porzioni.length > 1 ? ` · ${t.porzioni.length} porzioni` : ''}
    </>
  );
}

// New land parcels by group of intestati: the rights are shown, and chosen, once per group.
function TerreniNuovi({ terreni, onSeleziona, onToggleDiritto }) {
  const baseId = useId();
  const gruppi = [];
  terreni.forEach((t) => {
    const g = gruppi.find((x) => x.gruppo === t.gruppo);
    if (g) g.terreni.push(t); else gruppi.push({ gruppo: t.gruppo, terreni: [t] });
  });
  const tutti = terreni.every((t) => t.selezionato);
  return (
    <section>
      <div className="visura-section-header">
        <h3>Terreni da aggiungere ({terreni.length})</h3>
        <Button
          variant="secondary"
          size="sm"
          aria-label={tutti ? 'Deseleziona tutti i terreni' : 'Seleziona tutti i terreni'}
          onClick={() => onSeleziona(terreni.map((t) => t.key), !tutti)}
        >
          {tutti ? 'Deseleziona tutti' : 'Seleziona tutti'}
        </Button>
      </div>
      {gruppi.map(({ gruppo, terreni: righe }, n) => {
        const keys = righe.map((t) => t.key);
        const nessuno = righe.every((t) => !t.selezionato);
        const titoloId = `${baseId}-gruppo-${gruppo}`;
        const quanti = righe.length === 1 ? 'del terreno seguente' : `dei ${righe.length} terreni seguenti`;
        return (
          <div key={gruppo} className="visura-unit" role="group" aria-labelledby={titoloId}>
            <p id={titoloId} className="visura-muted visura-gruppo__titolo">
              {gruppi.length > 1 ? `Terreni con gli stessi intestatari (${n + 1} di ${gruppi.length}) · ` : ''}
              Intestatari {quanti}
            </p>
            {righe[0].diritti.length > 0 && (
              <div className="visura-gruppo__intestati">
                <ul className="visura-diritti">
                  {righe[0].diritti.map((d) => (
                    <li key={`${d.soggetto_key}-${d.tipo_diritto}`}>
                      <label>
                        <input
                          type="checkbox"
                          checked={righe.some((t) => t.diritti.some((x) => x.soggetto_key === d.soggetto_key
                            && x.tipo_diritto === d.tipo_diritto && x.selezionato))}
                          disabled={nessuno}
                          onChange={(e) => onToggleDiritto(keys, d, e.target.checked)}
                        />
                        {' '}{dirittoLabel(d)}
                      </label>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            <ul className="visura-terreni">
              {righe.map((t) => (
                <li key={t.key}>
                  <label className="visura-row">
                    <input
                      type="checkbox"
                      aria-label={`Seleziona terreno ${t.comune} ${terrenoLabel(t)}`}
                      checked={t.selezionato}
                      onChange={(e) => onSeleziona([t.key], e.target.checked)}
                    />
                    <span><TerrenoRiga terreno={t} /></span>
                  </label>
                  <Avvisi avvisi={t.avvisi} />
                </li>
              ))}
            </ul>
          </div>
        );
      })}
    </section>
  );
}

// FABBRICATO_SU_PARTICELLA: created only with its unit and, for a parcel of this visura, with it.
function Collegamenti({ proposta, onToggle }) {
  const unita = Object.fromEntries(proposta.unita.map((u) => [u.key, u]));
  const terreni = Object.fromEntries((proposta.terreni || []).map((t) => [t.key, t]));
  return (
    <section>
      <h3>Fabbricati sulle particelle</h3>
      <p className="visura-muted">Collega ogni fabbricato al terreno su cui sorge, come indicato nella visura.</p>
      <ul className="visura-modifiche">
        {proposta.collegamenti.map((c) => {
          const u = unita[c.unita_key];
          const nuovo = c.terreno_key ? terreni[c.terreno_key] : null;
          const attivo = u.selezionato && (!c.terreno_key || Boolean(nuovo?.selezionato));
          return (
            <li key={c.key}>
              <label>
                <input
                  type="checkbox"
                  checked={c.selezionato && attivo}
                  disabled={!attivo}
                  onChange={(e) => onToggle(c.key, e.target.checked)}
                />
                {' '}Collega «{unitLabel(u)}» alla particella {c.foglio}/{c.particella}
                {nuovo ? ' (terreno da aggiungere)' : ' (terreno già presente)'}
              </label>
              {!attivo && (
                <span className="visura-muted">
                  {' '}— seleziona prima {u.selezionato ? 'il terreno' : 'l\'immobile'}
                </span>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function Avvisi({ avvisi }) {
  if (!avvisi?.length) return null;
  return (
    <ul className="visura-avvisi">
      {avvisi.map((a) => (
        <li key={a}>
          <AlertTriangle size={14} strokeWidth={1.7} aria-hidden="true" />
          <span>{a}</span>
        </li>
      ))}
    </ul>
  );
}

const MAX_SIZE = 10 * 1024 * 1024;

const STATO = {
  attesa: { label: 'In attesa', variant: 'neutral' },
  analisi: { label: 'Analisi…', variant: 'neutral' },
  revisione: { label: 'Da rivedere', variant: 'warning' },
  importazione: { label: 'Importazione…', variant: 'neutral' },
  importata: { label: 'Importata', variant: 'success' },
  saltata: { label: 'Saltata', variant: 'neutral' },
  errore: { label: 'Errore', variant: 'danger' },
};

const TOTALI_VUOTI = {
  unita_create: [], unita_aggiornate: [], terreni_creati: [], terreni_aggiornati: [],
  soggetti_creati: 0, soggetti_aggiornati: 0,
  diritti_creati: 0, diritti_chiusi: 0, collegamenti_creati: 0, documenti_allegati: 0,
};

let nextItemId = 0;

const isPdf = (file) => file.type === 'application/pdf' || /\.pdf$/i.test(file.name);

function makeItem(file) {
  nextItemId += 1;
  let errore = null;
  if (!isPdf(file)) errore = 'Non è un file PDF';
  else if (file.size > MAX_SIZE) errore = 'File troppo grande (massimo 10 MB)';
  return { id: nextItemId, file, stato: errore ? 'errore' : 'attesa', errore, risultato: null };
}

function sommaRisultati(items) {
  return items.reduce((tot, it) => {
    const r = it.risultato;
    if (!r) return tot;
    return {
      unita_create: [...tot.unita_create, ...r.unita_create],
      unita_aggiornate: [...tot.unita_aggiornate, ...r.unita_aggiornate],
      terreni_creati: [...tot.terreni_creati, ...(r.terreni_creati || [])],
      terreni_aggiornati: [...tot.terreni_aggiornati, ...(r.terreni_aggiornati || [])],
      soggetti_creati: tot.soggetti_creati + r.soggetti_creati,
      soggetti_aggiornati: tot.soggetti_aggiornati + r.soggetti_aggiornati,
      diritti_creati: tot.diritti_creati + r.diritti_creati,
      diritti_chiusi: tot.diritti_chiusi + (r.diritti_chiusi || 0),
      collegamenti_creati: tot.collegamenti_creati + (r.collegamenti_creati || 0),
      documenti_allegati: tot.documenti_allegati + r.documenti_allegati,
    };
  }, TOTALI_VUOTI);
}

function Dropzone({ onFiles, disabled }) {
  const inputRef = useRef(null);
  const [over, setOver] = useState(false);

  const handleDrop = (e) => {
    e.preventDefault();
    setOver(false);
    if (!disabled) onFiles(Array.from(e.dataTransfer.files || []));
  };

  return (
    <div
      className={`visura-dropzone${over ? ' visura-dropzone--over' : ''}`}
      onDragOver={(e) => { e.preventDefault(); if (!disabled) setOver(true); }}
      onDragLeave={() => setOver(false)}
      onDrop={handleDrop}
      onClick={() => inputRef.current?.click()}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); inputRef.current?.click(); }
      }}
      role="button"
      tabIndex={0}
      aria-label="Scegli i PDF delle visure"
      aria-describedby="visura-dropzone-hint"
    >
      <FileUp size={32} strokeWidth={1.7} className="visura-dropzone__icon" aria-hidden="true" />
      <p className="visura-dropzone__title">Trascina qui i PDF delle visure</p>
      <p id="visura-dropzone-hint" className="visura-muted">oppure fai clic per sceglierli · più file insieme</p>
      <input
        ref={inputRef}
        type="file"
        multiple
        accept="application/pdf,.pdf"
        aria-label="File PDF"
        tabIndex={-1}
        className="visura-dropzone__input"
        onClick={(e) => e.stopPropagation()}
        onChange={(e) => { onFiles(Array.from(e.target.files || [])); e.target.value = ''; }}
      />
    </div>
  );
}

function CodaFile({ items, corrente, onRemove }) {
  if (!items.length) return null;
  return (
    <ol className="visura-coda" aria-label="File da importare">
      {items.map((it, idx) => {
        const stato = STATO[it.stato];
        return (
          <li key={it.id} className={`visura-coda__item${idx === corrente ? ' visura-coda__item--corrente' : ''}`}>
            <FileText size={16} strokeWidth={1.7} className="visura-coda__icon" aria-hidden="true" />
            <span className="visura-coda__nome" title={it.file.name}>{it.file.name}</span>
            <Badge variant={stato.variant}>{stato.label}</Badge>
            {onRemove && (
              <button
                type="button"
                className="visura-coda__remove"
                onClick={() => onRemove(it.id)}
                aria-label={`Rimuovi ${it.file.name}`}
              >
                <X size={16} strokeWidth={1.7} aria-hidden="true" />
              </button>
            )}
            {it.errore && <span className="visura-coda__errore">{it.errore}</span>}
          </li>
        );
      })}
    </ol>
  );
}

function EmbeddedFrame({ children }) {
  return children;
}

function ImportVisuraModal({ onClose, onImported, initialFiles = [], embedded = false }) {
  const [tipoDocumento, setTipoDocumento] = useState('VISURA_CATASTALE');
  // Files handed over by the core document upload (visura chosen as type).
  const [items, setItems] = useState(() => initialFiles.map(makeItem));
  const [fase, setFase] = useState('scelta'); // scelta | revisione | fine
  const [corrente, setCorrente] = useState(-1);
  const [proposta, setProposta] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [confermaChiusura, setConfermaChiusura] = useState(false);

  const setStato = (id, patch) => setItems((prev) => prev.map((it) => (it.id === id ? { ...it, ...patch } : it)));

  const addFiles = (files) => {
    setError(null);
    setItems((prev) => {
      const presenti = new Set(prev.map((it) => `${it.file.name}|${it.file.size}`));
      const nuovi = files.filter((f) => !presenti.has(`${f.name}|${f.size}`)).map(makeItem);
      return [...prev, ...nuovi];
    });
  };

  const removeFile = (id) => setItems((prev) => prev.filter((it) => it.id !== id));

  // Analyse the queue one file at a time: each preview runs only after the
  // previous visura has been imported or skipped, so anagrafiche and units
  // created by an earlier visura are recognised by the next one.
  const analizzaDa = async (startIdx, lista) => {
    setProposta(null);
    setError(null);
    for (let idx = startIdx; idx < lista.length; idx += 1) {
      const it = lista[idx];
      if (it.stato !== 'attesa') continue;
      setCorrente(idx);
      setStato(it.id, { stato: 'analisi' });
      setLoading(true);
      try {
        const { data } = await visuraImportAPI.preview(it.file, tipoDocumento);
        setStato(it.id, { stato: 'revisione' });
        setProposta(data);
        setFase('revisione');
        return;
      } catch (err) {
        setStato(it.id, { stato: 'errore', errore: formatApiError(err) });
      } finally {
        setLoading(false);
      }
    }
    setCorrente(-1);
    setFase('fine');
  };

  const avvia = () => analizzaDa(0, items);

  const prossima = () => analizzaDa(corrente + 1, items);

  const salta = () => {
    setStato(items[corrente].id, { stato: 'saltata' });
    prossima();
  };

  const updateSoggetto = (key, patch) => setProposta((p) => ({
    ...p,
    soggetti: p.soggetti.map((s) => (s.key === key ? { ...s, ...patch } : s)),
  }));

  // sezione: "unita" | "terreni"
  const updateBene = (sezione, key, update) => setProposta((p) => ({
    ...p,
    [sezione]: p[sezione].map((u) => (u.key === key ? update(u) : u)),
  }));

  const updateUnita = (key, update) => updateBene('unita', key, update);

  const setUnitaField = (key, patch) => updateUnita(key, (u) => ({ ...u, ...patch }));

  const setTerreniSelezionati = (keys, selezionato) => setProposta((p) => ({
    ...p,
    terreni: p.terreni.map((t) => (keys.includes(t.key) ? { ...t, selezionato } : t)),
  }));

  // The rurality of a unit on file travels in its modifica too: both change together.
  const setRuralita = (key, ruralita) => updateUnita(key, (u) => ({
    ...u,
    ruralita,
    modifiche: u.modifiche.map((m) => (m.campo === 'ruralita' ? { ...m, nuovo: ruralita } : m)),
  }));

  const toggleCollegamento = (key, selezionato) => setProposta((p) => ({
    ...p,
    collegamenti: p.collegamenti.map((c) => (c.key === key ? { ...c, selezionato } : c)),
  }));

  const toggleModifica = (sezione, key, idx, selezionato) => updateBene(sezione, key, (u) => ({
    ...u,
    modifiche: u.modifiche.map((m, i) => (i === idx ? { ...m, selezionato } : m)),
  }));

  // A closure tied to a new right of the same soggetto follows it; a superseded right chosen as
  // history brings its soggetto (the backend applies the same rules).
  const toggleDiritto = (sezione, key, idx, selezionato) => setProposta((p) => {
    const d = p[sezione].find((u) => u.key === key).diritti[idx];
    return {
      ...p,
      soggetti: d.superato && selezionato
        ? p.soggetti.map((s) => (s.key === d.soggetto_key && !s.ambiguo ? { ...s, selezionato: true } : s))
        : p.soggetti,
      [sezione]: p[sezione].map((u) => (u.key !== key ? u : {
        ...u,
        diritti: u.diritti.map((x, i) => (i === idx ? { ...x, selezionato } : x)),
        chiusure: (u.chiusure || []).map((c) => (
          c.soggetto_key === d.soggetto_key && c.tipo_diritto === d.tipo_diritto ? { ...c, selezionato } : c
        )),
      })),
    };
  });

  // The same right on every new land parcel of a group of intestati.
  const toggleDirittoGruppo = (keys, diritto, selezionato) => setProposta((p) => ({
    ...p,
    terreni: p.terreni.map((t) => (!keys.includes(t.key) ? t : {
      ...t,
      diritti: t.diritti.map((x) => (
        x.soggetto_key === diritto.soggetto_key && x.tipo_diritto === diritto.tipo_diritto ? { ...x, selezionato } : x
      )),
    })),
  }));

  const setDataFineDiritto = (sezione, key, idx, data_fine) => updateBene(sezione, key, (u) => ({
    ...u,
    diritti: u.diritti.map((d, i) => (i === idx ? { ...d, data_fine } : d)),
  }));

  const updateChiusura = (sezione, key, idx, patch) => updateBene(sezione, key, (u) => ({
    ...u,
    chiusure: u.chiusure.map((c, i) => (i === idx ? { ...c, ...patch } : c)),
  }));

  const handleImport = async () => {
    const it = items[corrente];
    setLoading(true);
    setError(null);
    setStato(it.id, { stato: 'importazione' });
    let data;
    try {
      ({ data } = await visuraImportAPI.apply(proposta.upload_token, proposta));
    } catch (err) {
      setStato(it.id, { stato: 'revisione' });
      setError(formatApiError(err));
      setLoading(false);
      return;
    }
    const aggiornati = items.map((x) => (x.id === it.id ? { ...x, stato: 'importata', risultato: data } : x));
    setItems(aggiornati);
    setLoading(false);
    await analizzaDa(corrente + 1, aggiornati);
  };

  const importate = items.filter((it) => it.stato === 'importata');
  const totali = sommaRisultati(items);

  const handleClose = () => {
    if (importate.length && onImported) onImported(totali);
    onClose();
  };

  // Mid-queue, closing would silently drop the review in progress and the
  // files still waiting: ask first.
  const requestClose = () => {
    if (fase === 'revisione') setConfermaChiusura(true);
    else if (!loading) handleClose();
  };

  const fileInAnalisi = items.find((it) => it.stato === 'analisi');

  const daAnalizzare = items.filter((it) => it.stato === 'attesa').length;

  const soggettiNuovi = proposta?.soggetti.filter((s) => s.azione === 'crea') || [];
  const soggettiDaCompletare = proposta?.soggetti.filter((s) => s.azione === 'aggiorna') || [];
  const unitaNuove = proposta?.unita.filter((u) => u.azione === 'crea') || [];
  const unitaDaAggiornare = proposta?.unita.filter((u) => u.azione === 'aggiorna') || [];
  const terreni = proposta?.terreni || [];
  const terreniNuovi = terreni.filter((t) => t.azione === 'crea');
  const terreniDaAggiornare = terreni.filter((t) => t.azione === 'aggiorna');
  const invariati = [
    ...(proposta?.soggetti.filter((s) => s.azione === 'invariato').map((s) => s.nominativo) || []),
    ...(proposta?.unita.filter((u) => u.azione === 'invariato').map((u) => `Immobile ${unitLabel(u)}`) || []),
    ...terreni.filter((t) => t.azione === 'invariato').map((t) => `Terreno ${terrenoLabel(t)}`),
  ];
  const tipoMancante = unitaNuove.some((u) => u.selezionato && !(u.tipo || '').trim());
  const dataFineMancante = [...(proposta?.unita || []), ...terreni].some((u) => u.selezionato && (
    (u.chiusure || []).some((c) => c.selezionato && !c.data_fine)
    || u.diritti.some((d) => d.superato && d.selezionato && !d.data_fine)
  ));
  const bloccoImport = tipoMancante
    ? 'Indica il tipo per ogni immobile da aggiungere'
    : (dataFineMancante ? 'Indica la data di fine dei diritti selezionati' : null);

  // Embedded: rendered inside another modal (core DocumentoUpload), which
  // already provides the dialog frame.
  const Frame = embedded ? EmbeddedFrame : FormModal;

  return (
    <Frame title="Carica da documento" size="large" onClose={requestClose} closeOnBackdrop={false}>
      <div className="visura-import">
        {error && <div className="visura-error" role="alert">{error}</div>}

        {fileInAnalisi && <LoadingSpinner message={`Analisi di ${fileInAnalisi.file.name}…`} />}

        {fase === 'scelta' && !fileInAnalisi && (
          <div className="visura-upload">
            <FormField label="Tipo documento" htmlFor="visura-tipo-documento">
              <select
                id="visura-tipo-documento"
                className="visura-select"
                value={tipoDocumento}
                onChange={(e) => setTipoDocumento(e.target.value)}
              >
                {TIPI_DOCUMENTO.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
              </select>
            </FormField>
            <Dropzone onFiles={addFiles} disabled={loading} />
            <CodaFile items={items} corrente={-1} onRemove={loading ? null : removeFile} />
            <p className="visura-muted">
              Visure catastali per soggetto (sintetiche o analitiche) o per immobile, scaricate
              dall&apos;Agenzia delle Entrate. I file vengono analizzati uno alla volta: per ciascuno
              rivedi la proposta e confermi. Nulla viene salvato finché non confermi.
            </p>
          </div>
        )}

        {fase === 'revisione' && proposta && (
          <div className="visura-review">
            <div className="visura-progress">
              <span className="visura-progress__step">Visura {corrente + 1} di {items.length}</span>
              <span className="visura-progress__file" title={items[corrente]?.file.name}>
                {items[corrente]?.file.name}
              </span>
            </div>
            <p className="visura-summary">
              Visura {proposta.formato.toLowerCase()} n. {proposta.numero_visura} del{' '}
              {new Date(proposta.data_visura).toLocaleDateString('it-IT')}
            </p>
            <Avvisi avvisi={proposta.avvisi} />

            {soggettiNuovi.length > 0 && (
              <section>
                <h3>Anagrafiche da aggiungere</h3>
                {soggettiNuovi.map((s) => (
                  <label key={s.key} className="visura-row">
                    <input
                      type="checkbox"
                      aria-label={`Seleziona ${s.nominativo}`}
                      checked={s.selezionato}
                      onChange={(e) => updateSoggetto(s.key, { selezionato: e.target.checked })}
                    />
                    <span>
                      <strong>{s.nominativo}</strong>{' '}
                      {s.persona_giuridica ? '(ente/società)' : ''}
                      {s.codice_fiscale ? ` · CF ${s.codice_fiscale}` : ''}
                      {s.data_nascita ? ` · nato/a il ${new Date(s.data_nascita).toLocaleDateString('it-IT')}` : ''}
                      {s.luogo_nascita ? ` a ${s.luogo_nascita}` : ''}
                    </span>
                  </label>
                ))}
              </section>
            )}

            {soggettiDaCompletare.length > 0 && (
              <section>
                <h3>Anagrafiche da completare</h3>
                {soggettiDaCompletare.map((s) => (
                  <label key={s.key} className="visura-row">
                    <input
                      type="checkbox"
                      aria-label={`Seleziona ${s.nominativo}`}
                      checked={s.selezionato}
                      onChange={(e) => updateSoggetto(s.key, { selezionato: e.target.checked })}
                    />
                    <span>
                      <strong>{s.nominativo}</strong>: aggiungi{' '}
                      {s.campi_da_completare.map((c) => `${CAMPI_SOGGETTO_LABELS[c] || c.replaceAll('_', ' ')} (${formatValue(s[c])})`).join(', ')}
                    </span>
                  </label>
                ))}
              </section>
            )}

            {unitaNuove.length > 0 && (
              <section>
                <h3>Immobili da aggiungere</h3>
                {unitaNuove.map((u) => (
                  <div key={u.key} className="visura-unit">
                    <label className="visura-row">
                      <input
                        type="checkbox"
                        aria-label={`Seleziona immobile ${unitLabel(u)}`}
                        checked={u.selezionato}
                        onChange={(e) => setUnitaField(u.key, { selezionato: e.target.checked })}
                      />
                      <span>
                        <strong>{u.citta} · {unitLabel(u)}</strong> · cat. {u.categoria}
                        {u.rendita_catastale != null ? ` · rendita € ${u.rendita_catastale}` : ''}
                        {u.superficie_mq != null ? ` · ${u.superficie_mq} m²` : ''}
                      </span>
                    </label>
                    {u.selezionato && (
                      <div className="visura-unit-fields">
                        <label className={`visura-field ${!(u.tipo || '').trim() ? 'visura-field--missing' : ''}`}>
                          Tipo *
                          <input
                            list="visura-tipi"
                            aria-label={`Tipo immobile ${unitLabel(u)}`}
                            aria-invalid={!(u.tipo || '').trim()}
                            value={u.tipo || ''}
                            onChange={(e) => setUnitaField(u.key, { tipo: e.target.value })}
                          />
                          {!(u.tipo || '').trim() && <span className="visura-field__error">Obbligatorio</span>}
                        </label>
                        <label className="visura-field">
                          Indirizzo
                          <input
                            value={u.indirizzo}
                            onChange={(e) => setUnitaField(u.key, { indirizzo: e.target.value })}
                          />
                        </label>
                        <label className="visura-field visura-field--small">
                          Piano
                          <input
                            value={u.piano || ''}
                            onChange={(e) => setUnitaField(u.key, { piano: e.target.value })}
                          />
                        </label>
                        {u.ruralita && (
                          <label className="visura-field visura-field--small">
                            Annotazione di ruralità
                            <RuralitaSelect unita={u} value={u.ruralita} onChange={(v) => setRuralita(u.key, v)} />
                          </label>
                        )}
                      </div>
                    )}
                    <DirittiList
                      unita={u}
                      dataVisura={proposta.data_visura}
                      onToggle={(idx, v) => toggleDiritto('unita', u.key, idx, v)}
                      onDataFine={(idx, v) => setDataFineDiritto('unita', u.key, idx, v)}
                    />
                    <ChiusureList
                      unita={u}
                      dataVisura={proposta.data_visura}
                      onChange={(idx, patch) => updateChiusura('unita', u.key, idx, patch)}
                    />
                    <Avvisi avvisi={u.avvisi} />
                  </div>
                ))}
                <datalist id="visura-tipi">
                  {(proposta.tipi_suggeriti?.length ? proposta.tipi_suggeriti : TIPI_SUGGERITI).map((t) => <option key={t} value={t} />)}
                </datalist>
              </section>
            )}

            {unitaDaAggiornare.length > 0 && (
              <section>
                <h3>Immobili da aggiornare</h3>
                {unitaDaAggiornare.map((u) => (
                  <div key={u.key} className="visura-unit">
                    <label className="visura-row">
                      <input
                        type="checkbox"
                        aria-label={`Seleziona immobile ${unitLabel(u)}`}
                        checked={u.selezionato}
                        onChange={(e) => setUnitaField(u.key, { selezionato: e.target.checked })}
                      />
                      <span><strong>{u.citta} · {unitLabel(u)}</strong> · {u.tipo}</span>
                    </label>
                    {u.modifiche.length > 0 && (
                      <ul className="visura-modifiche">
                        {u.modifiche.map((m, idx) => (
                          <li key={m.campo}>
                            <label>
                              <input
                                type="checkbox"
                                checked={m.selezionato}
                                disabled={!u.selezionato}
                                onChange={(e) => toggleModifica('unita', u.key, idx, e.target.checked)}
                              />
                              {' '}{CAMPO_LABELS[m.campo] || m.campo}:{' '}
                              {m.campo === 'note_catastali' && 'aggiorna dati catastali da visura'}
                              {m.campo === 'ruralita' && (
                                <>
                                  <span className="visura-old">{ruralitaLabel(m.attuale)}</span>
                                  {' → '}
                                  {m.nuovo == null && <span className="visura-new">{ruralitaLabel(m.nuovo)}</span>}
                                </>
                              )}
                              {m.campo !== 'note_catastali' && m.campo !== 'ruralita' && (
                                <>
                                  <span className="visura-old">{formatValue(m.attuale)}</span>
                                  {' → '}
                                  <span className="visura-new">{formatValue(m.nuovo)}</span>
                                </>
                              )}
                            </label>
                            {m.campo === 'ruralita' && m.nuovo != null && (
                              <RuralitaSelect
                                unita={u}
                                value={m.nuovo}
                                disabled={!u.selezionato || !m.selezionato}
                                onChange={(v) => setRuralita(u.key, v)}
                              />
                            )}
                          </li>
                        ))}
                      </ul>
                    )}
                    <DirittiList
                      unita={u}
                      dataVisura={proposta.data_visura}
                      onToggle={(idx, v) => toggleDiritto('unita', u.key, idx, v)}
                      onDataFine={(idx, v) => setDataFineDiritto('unita', u.key, idx, v)}
                    />
                    <ChiusureList
                      unita={u}
                      dataVisura={proposta.data_visura}
                      onChange={(idx, patch) => updateChiusura('unita', u.key, idx, patch)}
                    />
                    <Avvisi avvisi={u.avvisi} />
                  </div>
                ))}
              </section>
            )}

            {terreniNuovi.length > 0 && (
              <TerreniNuovi
                terreni={terreniNuovi}
                onSeleziona={setTerreniSelezionati}
                onToggleDiritto={toggleDirittoGruppo}
              />
            )}

            {terreniDaAggiornare.length > 0 && (
              <section>
                <h3>Terreni da aggiornare</h3>
                {terreniDaAggiornare.map((t) => (
                  <div key={t.key} className="visura-unit" role="group" aria-label={`Terreno ${t.comune} ${terrenoLabel(t)}`}>
                    <label className="visura-row">
                      <input
                        type="checkbox"
                        aria-label={`Seleziona terreno ${t.comune} ${terrenoLabel(t)}`}
                        checked={t.selezionato}
                        onChange={(e) => updateBene('terreni', t.key, (x) => ({ ...x, selezionato: e.target.checked }))}
                      />
                      <span><TerrenoRiga terreno={t} /></span>
                    </label>
                    {t.modifiche.length > 0 && (
                      <ul className="visura-modifiche">
                        {t.modifiche.map((m, idx) => (
                          <li key={m.campo}>
                            <label>
                              <input
                                type="checkbox"
                                checked={m.selezionato}
                                disabled={!t.selezionato}
                                onChange={(e) => toggleModifica('terreni', t.key, idx, e.target.checked)}
                              />
                              {' '}{CAMPO_LABELS[m.campo] || m.campo}:{' '}
                              <span className="visura-old">
                                {m.campo === 'porzioni' ? porzioniLabel(m.attuale) || '—' : formatValue(m.attuale)}
                              </span>
                              {' → '}
                              <span className="visura-new">
                                {m.campo === 'porzioni' ? porzioniLabel(m.nuovo) : formatValue(m.nuovo)}
                              </span>
                            </label>
                          </li>
                        ))}
                      </ul>
                    )}
                    <DirittiList
                      unita={t}
                      dataVisura={proposta.data_visura}
                      onToggle={(idx, v) => toggleDiritto('terreni', t.key, idx, v)}
                      onDataFine={(idx, v) => setDataFineDiritto('terreni', t.key, idx, v)}
                    />
                    <ChiusureList
                      unita={t}
                      dataVisura={proposta.data_visura}
                      onChange={(idx, patch) => updateChiusura('terreni', t.key, idx, patch)}
                    />
                    <Avvisi avvisi={t.avvisi} />
                  </div>
                ))}
              </section>
            )}

            {proposta.collegamenti?.length > 0 && <Collegamenti proposta={proposta} onToggle={toggleCollegamento} />}

            {invariati.length > 0 && (
              <details className="visura-invariati">
                <summary>Già presenti, nessuna modifica ({invariati.length})</summary>
                <ul>{invariati.map((n) => <li key={n}>{n}</li>)}</ul>
                <p className="visura-muted">La visura verrà comunque allegata ai beni che non la hanno già.</p>
              </details>
            )}

            {items.length > 1 && <CodaFile items={items} corrente={corrente} />}
          </div>
        )}

        {fase === 'fine' && (
          <div className="visura-result">
            <h3>
              {importate.length ? (
                <CircleCheck size={20} strokeWidth={1.7} className="visura-result__ok" aria-hidden="true" />
              ) : null}
              {importate.length
                ? `Import completato: ${importate.length} di ${items.length} visure importate`
                : 'Nessuna visura importata'}
            </h3>
            <CodaFile items={items} corrente={-1} />
            {importate.length > 0 && (
              <ul className="visura-result__totali">
                <li>Immobili creati: {totali.unita_create.length}</li>
                <li>Immobili aggiornati: {totali.unita_aggiornate.length}</li>
                {(totali.terreni_creati.length > 0 || totali.terreni_aggiornati.length > 0) && (
                  <>
                    <li>Terreni creati: {totali.terreni_creati.length}</li>
                    <li>Terreni aggiornati: {totali.terreni_aggiornati.length}</li>
                  </>
                )}
                <li>Anagrafiche create: {totali.soggetti_creati}</li>
                <li>Anagrafiche completate: {totali.soggetti_aggiornati}</li>
                <li>Diritti aggiunti: {totali.diritti_creati}</li>
                <li>Diritti chiusi: {totali.diritti_chiusi}</li>
                {totali.collegamenti_creati > 0 && (
                  <li>Fabbricati collegati alle particelle: {totali.collegamenti_creati}</li>
                )}
                <li>Visure allegate: {totali.documenti_allegati}</li>
              </ul>
            )}
          </div>
        )}

        <div className="visura-actions">
          {fase === 'scelta' && (
            <>
              <Button variant="secondary" onClick={handleClose} disabled={loading}>Annulla</Button>
              <Button variant="primary" onClick={avvia} disabled={!daAnalizzare || loading} loading={loading}>
                {loading ? 'Analisi in corso…' : (daAnalizzare > 1 ? `Analizza ${daAnalizzare} file` : 'Analizza')}
              </Button>
            </>
          )}
          {fase === 'revisione' && (
            <>
              {bloccoImport && !loading && (
                <span id="visura-blocco-import" className="visura-actions__hint">{bloccoImport}</span>
              )}
              <Button variant="secondary" onClick={salta} disabled={loading}>
                {corrente < items.length - 1 ? 'Salta questa visura' : 'Salta'}
              </Button>
              <Button
                variant="primary"
                onClick={handleImport}
                disabled={loading || Boolean(bloccoImport)}
                loading={loading}
                aria-describedby={bloccoImport && !loading ? 'visura-blocco-import' : undefined}
              >
                {loading ? 'Importazione…' : 'Importa'}
              </Button>
            </>
          )}
          {fase === 'fine' && <Button variant="primary" onClick={handleClose}>Chiudi</Button>}
        </div>
      </div>
      <ConfirmDialog
        isOpen={confermaChiusura}
        title="Interrompere l'importazione?"
        message="La visura in revisione e quelle ancora in coda non verranno importate. Quelle già importate restano salvate."
        confirmLabel="Interrompi"
        cancelLabel="Continua"
        onConfirm={() => { setConfermaChiusura(false); handleClose(); }}
        onCancel={() => setConfermaChiusura(false)}
      />
    </Frame>
  );
}

export default ImportVisuraModal;
