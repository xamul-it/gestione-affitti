import { Link } from 'react-router-dom';
import { SEPARATORE } from './rami';

/** Breadcrumb of raggruppamenti ([{ id, nome }], root first); each step links to its page. */
export default function PercorsoRamo({ percorso, vuoto = 'Nessun raggruppamento' }) {
  return (
    <nav aria-label="Percorso del raggruppamento" className="percorso-ramo">
      {(!percorso || percorso.length === 0) ? (
        <span className="scheda-muted">{vuoto}</span>
      ) : (
        <ol>
          {percorso.map((p, i) => (
            <li key={p.id}>
              {i > 0 && <span aria-hidden="true" className="percorso-ramo__sep">{SEPARATORE.trim()}</span>}
              <Link to={`/raggruppamenti/${p.id}`}>{p.nome}</Link>
            </li>
          ))}
        </ol>
      )}
    </nav>
  );
}
