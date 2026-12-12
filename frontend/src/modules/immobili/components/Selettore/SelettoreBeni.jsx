import { useEffect, useState } from 'react';
import { beniAPI } from '../../services/immobiliAPI';
import { formatApiError } from '../../../../utils/errorHandling';
import { etichettaTipo } from '../Raggruppamenti/rami';
import './SelettoreBeni.css';

const PAGINA = 25;

/**
 * Shared picker of beni and/or raggruppamenti, backed by GET /beni/cerca.
 *
 * - cosa: 'beni' | 'rami' | 'tutti'; tipoBene narrows the beni to 'UNITA' or 'TERRENO'.
 * - valore: the chosen voce ({ genere, id, etichetta, percorso, ... }) or null; onChange(voce | null).
 * - voceVuota: label of a first choice that picks null (e.g. "Nessun raggruppamento").
 * - suggeriti: voci shown while the search is empty.
 * - escludiRamo: hides that raggruppamento and the ones below it; escludiBeneId hides one bene.
 * With cosa="rami" an empty search lists the first page, since raggruppamenti are few.
 */
export default function SelettoreBeni({
  id, label, cosa = 'beni', tipoBene, escludiRamo, escludiBeneId, valore = null, onChange,
  suggeriti, voceVuota, autoFocus = false, inputRef, ariaDescribedBy, ariaInvalid,
}) {
  const [q, setQ] = useState('');
  const [voci, setVoci] = useState(null); // null = nothing searched
  const [altri, setAltri] = useState(false);
  const [caricando, setCaricando] = useState(false);
  const [error, setError] = useState(null);
  const testo = q.trim();
  const cercaVuoto = cosa === 'rami';

  useEffect(() => {
    setError(null);
    if (!testo && !cercaVuoto) { setVoci(null); setAltri(false); return undefined; }
    let attivo = true;
    const t = setTimeout(() => {
      beniAPI.cerca({ q: testo, cosa, tipoBene, escludiRamo, offset: 0, limit: PAGINA })
        .then((r) => { if (attivo) { setVoci(r.data.voci); setAltri(r.data.altri); } })
        .catch((err) => { if (attivo) { setVoci(null); setError(formatApiError(err)); } });
    }, testo ? 250 : 0);
    return () => { attivo = false; clearTimeout(t); };
  }, [testo, cercaVuoto, cosa, tipoBene, escludiRamo]);

  const carica = async () => {
    setCaricando(true);
    try {
      const r = await beniAPI.cerca({ q: testo, cosa, tipoBene, escludiRamo, offset: voci.length, limit: PAGINA });
      setVoci((prima) => [...prima, ...r.data.voci]);
      setAltri(r.data.altri);
    } catch (err) {
      setError(formatApiError(err));
    } finally {
      setCaricando(false);
    }
  };

  const elenco = (voci ?? (testo ? null : suggeriti) ?? null)
    ?.filter((v) => !(escludiBeneId && v.genere === 'BENE' && v.id === escludiBeneId));
  const scelta = (v) => valore && v && valore.genere === v.genere && valore.id === v.id;

  return (
    <div className="selettore-beni">
      <label htmlFor={id}>{label}</label>
      <input id={id} ref={inputRef} type="search" value={q} autoFocus={autoFocus}
        aria-describedby={ariaDescribedBy} aria-invalid={ariaInvalid || undefined}
        onChange={(e) => setQ(e.target.value)} />
      {valore && (
        <p className="selettore-beni__scelta">Scelto: <strong>{testoVoce(valore)}</strong></p>
      )}
      {error && <p className="selettore-beni__errore" role="alert">{error}</p>}
      {elenco && elenco.length === 0 && !voceVuota && (
        <p className="scheda-muted" role="status">Nessun risultato</p>
      )}
      {elenco && (elenco.length > 0 || voceVuota) && (
        <ul className="collegamento-risultati selettore-beni__risultati" aria-label="Risultati">
          {voceVuota && (
            <li>
              <button type="button" aria-pressed={valore === null}
                className={valore === null ? 'is-selected' : undefined} onClick={() => onChange(null)}>
                {voceVuota}
              </button>
            </li>
          )}
          {elenco.map((v) => (
            <li key={`${v.genere}-${v.id}`}>
              <button type="button" aria-pressed={!!scelta(v)}
                className={scelta(v) ? 'is-selected' : undefined} onClick={() => onChange(v)}>
                {v.genere === 'RAGGRUPPAMENTO' ? (
                  <>
                    {v.percorso || v.etichetta}
                    <span className="selettore-beni__tipo"> · {etichettaTipo(v.tipo_raggruppamento)}</span>
                  </>
                ) : (
                  <>
                    {v.etichetta}
                    {v.percorso && <span className="selettore-beni__percorso">{v.percorso}</span>}
                  </>
                )}
              </button>
            </li>
          ))}
        </ul>
      )}
      {voci && voci.length === 0 && voceVuota && testo && (
        <p className="scheda-muted" role="status">Nessun risultato</p>
      )}
      {voci && altri && (
        <button type="button" className="selettore-beni__altri" onClick={carica} disabled={caricando}>
          {caricando ? 'Caricamento…' : 'Altri risultati'}
        </button>
      )}
    </div>
  );
}

function testoVoce(v) {
  return v.genere === 'RAGGRUPPAMENTO' ? (v.percorso || v.etichetta) : v.etichetta;
}
