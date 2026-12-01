import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { ChevronDown, ChevronRight, Plus } from 'lucide-react';
import { Button } from '../../../../components/UI';
import { EmptyState } from '../../../../core/components/common/EmptyState';
import { ErrorMessage } from '../../../../core/components/common/ErrorMessage';
import { LoadingSpinner } from '../../../../core/components/common/LoadingSpinner';
import { raggruppamentiAPI } from '../../services/immobiliAPI';
import { formatApiError } from '../../../../utils/errorHandling';
import { useToast } from '../../../../core/hooks/useToast';
import RaggruppamentoForm from './RaggruppamentoForm';
import { etichettaTipo } from './rami';
import '../BeneScheda/BeneScheda.css';
import './Raggruppamenti.css';

const CHIUSI_KEY = 'immobili.raggruppamenti.chiusi';

// A per-browser convenience: without storage, or with a bad value, everything is open.
function leggiChiusi() {
  try {
    const ids = JSON.parse(localStorage.getItem(CHIUSI_KEY));
    return new Set(Array.isArray(ids) ? ids : []);
  } catch {
    return new Set();
  }
}

function salvaChiusi(chiusi) {
  try {
    localStorage.setItem(CHIUSI_KEY, JSON.stringify([...chiusi]));
  } catch {
    // Not remembered.
  }
}

function Nodo({ ramo, chiusi, onToggle }) {
  const pieno = ramo.figli.length > 0 || ramo.beni.length > 0;
  const aperto = !chiusi.has(ramo.id);
  const Freccia = aperto ? ChevronDown : ChevronRight;
  return (
    <li className={ramo.attivo ? undefined : 'is-archiviato'}>
      <div className="albero-rami__ramo">
        {pieno ? (
          <button type="button" className="albero-rami__toggle" aria-expanded={aperto}
            aria-label={`Contenuto di ${ramo.nome}`} onClick={() => onToggle(ramo.id)}>
            <Freccia size={16} aria-hidden="true" />
          </button>
        ) : <span className="albero-rami__spazio" aria-hidden="true" />}
        <Link to={`/raggruppamenti/${ramo.id}`}>{ramo.nome}</Link>
        <span className="albero-rami__tipo">{etichettaTipo(ramo.tipo)}</span>
        {!ramo.attivo && <span className="scheda-muted">(archiviato)</span>}
      </div>
      {pieno && aperto && (
        <ul>
          {ramo.figli.map((f) => <Nodo key={f.id} ramo={f} chiusi={chiusi} onToggle={onToggle} />)}
          {ramo.beni.map((b) => (
            <li key={`b-${b.id}`} className="albero-rami__bene">
              <span className="albero-rami__spazio" aria-hidden="true" />
              <Link to={`/beni/${b.id}`}>{b.codice}{b.descrizione ? ` · ${b.descrizione}` : ''}</Link>
              <span className="scheda-muted">{b.tipo_bene === 'TERRENO' ? 'Terreno' : 'Unità immobiliare'}</span>
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}

/** /raggruppamenti: tree of the rami (complexes, buildings, farms…) with the beni inside. */
export default function RaggruppamentiAlbero() {
  const [albero, setAlbero] = useState([]);
  const [archiviati, setArchiviati] = useState(false);
  const [loading, setLoading] = useState(true);
  const [caricato, setCaricato] = useState(false);
  const [error, setError] = useState(null);
  const [nuovo, setNuovo] = useState(false);
  const [chiusi, setChiusi] = useState(leggiChiusi);
  const richiesta = useRef(0); // only the answer to the last request counts
  const toast = useToast();

  const carica = useCallback(async () => {
    richiesta.current += 1;
    const questa = richiesta.current;
    setLoading(true);
    try {
      const r = await raggruppamentiAPI.getAll({ vista: 'albero', includi_archiviati: archiviati });
      if (questa !== richiesta.current) return;
      setAlbero(r.data || []);
      setCaricato(true);
      setError(null);
    } catch (err) {
      if (questa === richiesta.current) setError(formatApiError(err));
    } finally {
      if (questa === richiesta.current) setLoading(false);
    }
  }, [archiviati]);

  useEffect(() => { carica(); }, [carica]);

  const toggle = (id) => {
    const next = new Set(chiusi);
    if (!next.delete(id)) next.add(id);
    setChiusi(next);
    salvaChiusi(next);
  };

  return (
    <div className="immobile-scheda raggruppamenti">
      <header className="scheda-header">
        <div>
          <h2>Raggruppamenti</h2>
          <p className="scheda-muted">Complessi, edifici e fondi con i beni che contengono.</p>
        </div>
        <Button onClick={() => setNuovo(true)}><Plus size={16} aria-hidden="true" /> Nuovo raggruppamento</Button>
      </header>
      <div className="scheda-card">
        <label className="collegamenti__storico">
          <input type="checkbox" checked={archiviati} onChange={(e) => setArchiviati(e.target.checked)} />
          Mostra archiviati
        </label>
        <span className="albero-rami__stato" aria-live="polite">{loading && caricato ? 'Aggiornamento…' : ''}</span>
        {error && !caricato && <ErrorMessage message={error} onRetry={carica} />}
        {error && caricato && <div className="scheda-error" role="alert">{error}</div>}
        {loading && !caricato && !error && <LoadingSpinner message="Caricamento raggruppamenti…" />}
        {caricato && albero.length === 0 && (
          <EmptyState title="Nessun raggruppamento"
            description="Crea un complesso, un edificio o un fondo e sposta dentro i beni dalla loro scheda." />
        )}
        {caricato && albero.length > 0 && (
          <ul className="albero-rami">
            {albero.map((r) => <Nodo key={r.id} ramo={r} chiusi={chiusi} onToggle={toggle} />)}
          </ul>
        )}
      </div>
      {nuovo && (
        <RaggruppamentoForm onClose={(salvato) => {
          setNuovo(false);
          if (salvato) { toast.success('Raggruppamento creato'); carica(); }
        }} />
      )}
    </div>
  );
}
