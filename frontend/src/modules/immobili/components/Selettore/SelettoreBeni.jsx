import { useEffect, useRef, useState } from 'react';
import { Button } from '../../../../components/UI';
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
  const [cercando, setCercando] = useState(false);
  const [caricando, setCaricando] = useState(false);
  const [error, setError] = useState(null);
  const listaRef = useRef(null);
  // Bumped by every new search: a later page of an older search is dropped.
  const ricerca = useRef(0);
  const testo = q.trim();
  const cercaVuoto = cosa === 'rami';

  useEffect(() => {
    setError(null);
    ricerca.current += 1;
    setCaricando(false);
    if (!testo && !cercaVuoto) { setVoci(null); setAltri(false); setCercando(false); return undefined; }
    let attivo = true;
    setCercando(true);
    const t = setTimeout(() => {
      beniAPI.cerca({ q: testo, cosa, tipoBene, escludiRamo, offset: 0, limit: PAGINA })
        .then((r) => { if (attivo) { setVoci(r.data.voci); setAltri(r.data.altri); } })
        .catch((err) => { if (attivo) { setVoci(null); setError(formatApiError(err)); } })
        .finally(() => { if (attivo) setCercando(false); });
    }, testo ? 250 : 0);
    return () => { attivo = false; clearTimeout(t); };
  }, [testo, cercaVuoto, cosa, tipoBene, escludiRamo]);

  const carica = async () => {
    const prima = voci.length;
    const questa = ricerca.current;
    setCaricando(true);
    try {
      const r = await beniAPI.cerca({ q: testo, cosa, tipoBene, escludiRamo, offset: prima, limit: PAGINA });
      if (questa !== ricerca.current) return;
      setVoci((vecchie) => [...vecchie, ...r.data.voci]);
      setAltri(r.data.altri);
      // The focus goes to the first new voce, so the list does not jump away from the user.
      requestAnimationFrame(() => {
        listaRef.current?.querySelectorAll('[data-voce]')[prima]?.focus();
      });
    } catch (err) {
      if (questa === ricerca.current) setError(formatApiError(err));
    } finally {
      if (questa === ricerca.current) setCaricando(false);
    }
  };

  const elenco = (voci ?? (testo ? null : suggeriti) ?? null)
    ?.filter((v) => !(escludiBeneId && v.genere === 'BENE' && v.id === escludiBeneId));
  const scelta = (v) => valore && v && valore.genere === v.genere && valore.id === v.id;

  let stato = '';
  if (cercando) stato = 'Ricerca in corso…';
  else if (elenco && elenco.length === 0 && (testo || !voceVuota)) stato = 'Nessun risultato';
  else if (voci && voci.length > 0) stato = voci.length === 1 ? '1 risultato' : `${voci.length} risultati${altri ? ', altri disponibili' : ''}`;

  return (
    <div className="selettore-beni">
      <label className="selettore-beni__label" htmlFor={id}>{label}</label>
      <input id={id} ref={inputRef} type="search" className="selettore-beni__input" value={q} autoFocus={autoFocus}
        aria-describedby={ariaDescribedBy} aria-invalid={ariaInvalid || undefined}
        onChange={(e) => setQ(e.target.value)} />
      <p className="selettore-beni__scelta" aria-live="polite">
        {valore ? <>Scelto: <strong>{testoVoce(valore)}</strong></> : null}
      </p>
      {error && <p className="selettore-beni__errore" role="alert">{error}</p>}
      <p className="selettore-beni__stato" role="status" aria-live="polite">{stato}</p>
      {elenco && (elenco.length > 0 || voceVuota) && (
        <ul ref={listaRef} className={`selettore-beni__risultati${cercando ? ' is-busy' : ''}`}
          aria-label="Risultati" aria-busy={cercando || undefined}>
          {voceVuota && (
            <li>
              <button type="button" className="selettore-beni__voce" aria-pressed={valore === null}
                onClick={() => onChange(null)}>
                {voceVuota}
              </button>
            </li>
          )}
          {elenco.map((v) => (
            <li key={`${v.genere}-${v.id}`}>
              <button type="button" data-voce className="selettore-beni__voce" aria-pressed={!!scelta(v)}
                onClick={() => onChange(v)}>
                {v.genere === 'RAGGRUPPAMENTO' ? (
                  <>
                    {v.percorso || v.etichetta}
                    <span className="selettore-beni__dettaglio">{etichettaTipo(v.tipo_raggruppamento)}</span>
                  </>
                ) : (
                  <>
                    {v.etichetta}
                    {v.percorso && <span className="selettore-beni__dettaglio">{v.percorso}</span>}
                  </>
                )}
              </button>
            </li>
          ))}
          {voci && altri && (
            <li className="selettore-beni__altri">
              <Button type="button" variant="secondary" size="sm" onClick={carica} disabled={caricando}>
                {caricando ? 'Caricamento…' : 'Altri risultati'}
              </Button>
            </li>
          )}
        </ul>
      )}
    </div>
  );
}

function testoVoce(v) {
  return v.genere === 'RAGGRUPPAMENTO' ? (v.percorso || v.etichetta) : v.etichetta;
}
