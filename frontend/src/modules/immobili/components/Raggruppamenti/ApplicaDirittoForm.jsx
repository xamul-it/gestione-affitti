import { useEffect, useId, useState } from 'react';
import { Button } from '../../../../components/UI';
import { FormModal } from '../../../../core/components/FormBuilder/FormModal';
import { useToast } from '../../../../core/hooks/useToast';
import { relazioniAPI } from '../../../../services/relazioniAPI';
import { raggruppamentiAPI } from '../../services/immobiliAPI';
import SoggettoPicker from '../../../anagrafica_italiana/components/SoggettiAnagrafici/SoggettoPicker';
import { formatApiError } from '../../../../utils/errorHandling';
import { normalizzaQuota } from '../BeneScheda/RelazioneBeneForm';
import './ApplicaDirittoForm.css';

const plurale = (n, uno, molti) => (n === 1 ? `1 ${uno}` : `${n} ${molti}`);

function messaggioFinale(creati, saltati) {
  const parte1 = creati === 1 ? 'Creato 1 diritto' : `Creati ${creati} diritti`;
  if (!saltati) return parte1;
  return `${parte1}, ${saltati === 1 ? 'saltato 1 bene' : `saltati ${saltati} beni`}`;
}

/**
 * "Applica un diritto a tutti i beni" of a raggruppamento: the same real right on every bene below it
 * (sub-raggruppamenti included). The preview lists what is created and what is skipped, with the reason;
 * the confirmation sends the ids seen in the preview, and changing a field cancels the preview.
 */
export default function ApplicaDirittoForm({ ramoId, nomeRamo, onClose }) {
  const uid = useId();
  const toast = useToast();
  const [tipi, setTipi] = useState([]);
  const [tipo, setTipo] = useState('');
  const [soggetto, setSoggetto] = useState(null);
  const [quota, setQuota] = useState('');
  const [dataInizio, setDataInizio] = useState('');
  const [dataFine, setDataFine] = useState('');
  const [note, setNote] = useState('');
  const [esiti, setEsiti] = useState(null); // null = no preview (or cancelled by a change)
  const [annullata, setAnnullata] = useState(false);
  const [error, setError] = useState(null);
  const [errQuota, setErrQuota] = useState(null);
  const [manca, setManca] = useState(false);
  const [lavoro, setLavoro] = useState(false);

  useEffect(() => {
    let attivo = true;
    relazioniAPI.getTipi('IMMOBILE', 'diritti_reali')
      .then((r) => {
        if (!attivo) return;
        const lista = r.data || [];
        setTipi(lista);
        setTipo((corrente) => corrente || lista[0]?.codice || '');
      })
      .catch((err) => { if (attivo) setError(formatApiError(err)); });
    return () => { attivo = false; };
  }, []);

  const conQuota = Boolean(tipi.find((t) => t.codice === tipo)?.ammette_quota);
  // Every change of a field cancels the preview: it has to be redone.
  const cambia = (setter) => (valore) => {
    setter(valore);
    if (esiti) setAnnullata(true);
    setEsiti(null);
  };

  const corpo = () => {
    setError(null);
    setErrQuota(null);
    if (!soggetto) { setManca(true); return null; }
    let quotaOut = null;
    if (conQuota && quota.trim()) {
      try {
        quotaOut = normalizzaQuota(quota);
      } catch (err) {
        setErrQuota(err.message);
        return null;
      }
    }
    if (dataInizio && dataFine && dataFine < dataInizio) {
      setError('La data di fine non può precedere la data di inizio');
      return null;
    }
    return {
      soggetto_id: soggetto.id, tipo, quota: quotaOut, data_inizio: dataInizio || null,
      data_fine: dataFine || null, note: note.trim() || null,
    };
  };

  const anteprima = async (dati) => {
    const r = await raggruppamentiAPI.anteprimaApplica(ramoId, dati);
    setEsiti(r.data.esiti);
    setAnnullata(false);
  };

  const mostra = async (e) => {
    e.preventDefault();
    const dati = corpo();
    if (!dati) return;
    setLavoro(true);
    try {
      await anteprima(dati);
    } catch (err) {
      setError(formatApiError(err));
    } finally {
      setLavoro(false);
    }
  };

  const conferma = async () => {
    const dati = corpo();
    if (!dati) return;
    setLavoro(true);
    try {
      const beni = esiti.filter((x) => x.crea).map((x) => x.bene_id);
      const r = await raggruppamentiAPI.applica(ramoId, { ...dati, beni_attesi: beni });
      toast.success(messaggioFinale(r.data.creati, r.data.saltati.length));
      (r.data.avvisi || []).forEach((a) => toast.warning(a));
      onClose(true);
    } catch (err) {
      setError(formatApiError(err));
      if (err?.response?.status === 409) {
        try { await anteprima(dati); } catch (err2) { setEsiti(null); }
      }
    } finally {
      setLavoro(false);
    }
  };

  const daCreare = esiti ? esiti.filter((x) => x.crea).length : 0;
  const saltati = esiti ? esiti.length - daCreare : 0;
  let riepilogo = '';
  if (esiti && daCreare === 0) riepilogo = 'Nessun bene a cui applicare il diritto';
  else if (esiti) {
    riepilogo = (daCreare === 1 ? '1 bene riceve il diritto' : `${daCreare} beni ricevono il diritto`)
      + (saltati > 0 ? `, ${saltati === 1 ? '1 si salta' : `${saltati} si saltano`}` : '');
  } else if (annullata) riepilogo = 'Anteprima annullata: premi Mostra i beni';

  return (
    <FormModal title={`Applica un diritto a tutti i beni · ${nomeRamo}`} onClose={() => onClose(false)}>
      <form className="collegamento-form" onSubmit={mostra} noValidate>
        <p className="scheda-muted">
          Il diritto si crea su ogni bene del raggruppamento, anche nei sottoraggruppamenti, come se lo
          registrassi bene per bene. Dopo non resta alcun legame col raggruppamento.
        </p>
        <div className="collegamento-form__campo">
          <label htmlFor={`${uid}-tipo`}>Diritto</label>
          <select id={`${uid}-tipo`} value={tipo} disabled={!tipi.length} onChange={(e) => cambia(setTipo)(e.target.value)}>
            {!tipi.length && <option value="">Caricamento…</option>}
            {tipi.map((t) => <option key={t.codice} value={t.codice}>{t.nome}</option>)}
          </select>
        </div>
        <div className="collegamento-form__campo">
          <SoggettoPicker label="Anagrafica" value={soggetto}
            onSelect={(s) => { cambia(setSoggetto)(s); setManca(false); }} />
          {manca && <p className="collegamento-form__errore-campo">Scegli l&apos;anagrafica</p>}
        </div>
        {conQuota && (
          <div className="collegamento-form__campo">
            <label htmlFor={`${uid}-quota`}>Quota (frazione, es. 1/2)</label>
            <input id={`${uid}-quota`} type="text" value={quota}
              aria-invalid={errQuota ? true : undefined}
              aria-describedby={errQuota ? `${uid}-errquota` : undefined}
              onChange={(e) => cambia(setQuota)(e.target.value)} />
            {errQuota && <p id={`${uid}-errquota`} className="collegamento-form__errore-campo">{errQuota}</p>}
          </div>
        )}
        <div className="collegamento-form__campo">
          <label htmlFor={`${uid}-inizio`}>Dal</label>
          <input id={`${uid}-inizio`} type="date" value={dataInizio} onChange={(e) => cambia(setDataInizio)(e.target.value)} />
        </div>
        <div className="collegamento-form__campo">
          <label htmlFor={`${uid}-fine`}>Al</label>
          <input id={`${uid}-fine`} type="date" value={dataFine} onChange={(e) => cambia(setDataFine)(e.target.value)} />
        </div>
        <div className="collegamento-form__campo">
          <label htmlFor={`${uid}-note`}>Note</label>
          <textarea id={`${uid}-note`} rows={2} value={note} onChange={(e) => cambia(setNote)(e.target.value)} />
        </div>

        <p className={`applica-diritto__riepilogo${esiti && daCreare === 0 ? ' is-vuoto' : ''}`}
          role="status" aria-live="polite">{riepilogo}</p>
        {esiti && esiti.length > 0 && (
          <div className="applica-diritto__tabella" role="region" aria-label="Beni del raggruppamento" tabIndex={0}>
            <table>
              <thead>
                <tr><th scope="col">Bene</th><th scope="col">Dove</th><th scope="col">Esito</th></tr>
              </thead>
              <tbody>
                {esiti.map((x) => (
                  <tr key={x.bene_id} className={x.crea ? undefined : 'is-saltato'}>
                    <td>{x.codice}</td>
                    <td>{x.percorso}</td>
                    <td>{x.crea ? 'Si crea' : `Si salta: ${x.motivo}`}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {error && <div className="collegamento-form__errore" role="alert">{error}</div>}

        <div className="collegamento-form__azioni">
          <Button variant="secondary" type="button" onClick={() => onClose(false)} disabled={lavoro}>Annulla</Button>
          {esiti && daCreare > 0 ? (
            <Button type="button" onClick={conferma} disabled={lavoro}>
              {lavoro ? 'Creazione…' : `Crea ${plurale(daCreare, 'diritto', 'diritti')}`}
            </Button>
          ) : (
            <Button type="submit" disabled={lavoro || !tipo}>{lavoro ? 'Calcolo…' : 'Mostra i beni'}</Button>
          )}
        </div>
      </form>
    </FormModal>
  );
}
