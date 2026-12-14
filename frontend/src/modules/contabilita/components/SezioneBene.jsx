import { useCallback, useEffect, useId, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Button } from '../../../components/UI';
import { useAuth } from '../../../contexts/AuthContext';
import { partiteAPI } from '../services/contabilitaAPI';
import { anno, data, euro } from '../formato';
import Errore from './Errore';
import RegistraMovimentoDialog from './RegistraMovimentoDialog';
import StatoPartita from './StatoPartita';
import './contabilita.css';

const DA_SALDARE = ['APERTA', 'PARZIALE'];
const SENZA_DATA = 'Senza data';

/**
 * "Entrate e uscite" on the scheda of a bene (extension point immobile.detail.sections).
 * Renders nothing when contabilita is not enabled in the tenant (403) or the bene is not visible
 * (404); other errors are shown with "Riprova".
 */
export default function SezioneBene({ immobileId }) {
  const uid = useId();
  const { hasPermission } = useAuth();
  const [partite, setPartite] = useState(null);
  const [nascosta, setNascosta] = useState(false);
  const [errore, setErrore] = useState(null);
  const [scelte, setScelte] = useState([]);
  const [dialogo, setDialogo] = useState(false);

  const carica = useCallback(async () => {
    try {
      const r = await partiteAPI.list({ bene_id: immobileId, limit: 500 });
      setPartite(r.data.voci);
      setErrore(null);
    } catch (err) {
      const stato = err?.response?.status;
      if (stato === 403 || stato === 404) setNascosta(true);
      else setErrore('Impossibile caricare le entrate e le uscite del bene');
    }
  }, [immobileId]);

  useEffect(() => { if (immobileId) carica(); }, [immobileId, carica]);

  const perAnno = useMemo(() => {
    const gruppi = {};
    (partite || []).forEach((p) => { (gruppi[anno(p)] ||= []).push(p); });
    return Object.entries(gruppi).sort(([a], [b]) => {
      if (a === SENZA_DATA) return 1;
      if (b === SENZA_DATA) return -1;
      return b.localeCompare(a);
    });
  }, [partite]);

  if (nascosta || (!partite && !errore)) return null;

  const righeTutte = partite || [];
  const selezionate = righeTutte.filter((p) => scelte.includes(p.id));
  const stessaDirezione = new Set(selezionate.map((p) => p.direzione)).size === 1;
  const puoRegistrare = hasPermission('contabilita.create');
  const commuta = (id) => setScelte((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));

  return (
    <div className="scheda-card">
      <section aria-labelledby={`${uid}-titolo`} className="cont-sezione-bene">
        <div className="cont-sezione-bene__testa">
          <h3 id={`${uid}-titolo`} className="scheda-card__title">Entrate e uscite</h3>
          {puoRegistrare && righeTutte.length > 0 && (
            <Button size="sm" variant="secondary" disabled={!selezionate.length || !stessaDirezione}
              aria-describedby={`${uid}-aiuto`} onClick={() => setDialogo(true)}>
              Registra incasso/pagamento
            </Button>
          )}
        </div>
        {puoRegistrare && righeTutte.some((p) => DA_SALDARE.includes(p.stato)) && (
          <p id={`${uid}-aiuto`} className="cont-nota">
            {selezionate.length && !stessaDirezione
              ? 'Scegli solo entrate o solo uscite.'
              : 'Scegli con le caselle le partite da incassare o pagare.'}
          </p>
        )}
        <Errore messaggio={errore} onRetry={carica} />
        {partite && (partite.length === 0 ? <p className="scheda-empty">Nessuna partita su questo bene</p> : perAnno.map(([a, righe]) => (
          <div key={a} className="cont-sezione-bene__anno">
            <h4>{a}</h4>
            <div className="cont-tabella-wrap">
              <table className="cont-tabella">
                <thead>
                  <tr><th scope="col"><span className="cont-sr">Scegli</span></th><th scope="col">Scadenza</th>
                    <th scope="col">Descrizione</th><th scope="col" className="cont-num">Importo</th>
                    <th scope="col" className="cont-num">Resta</th><th scope="col">Stato</th></tr>
                </thead>
                <tbody>
                  {righe.map((p) => (
                    <tr key={p.id}>
                      <td data-label="">{puoRegistrare && DA_SALDARE.includes(p.stato) && (
                        <input type="checkbox" aria-label={`Scegli ${p.descrizione}`} checked={scelte.includes(p.id)}
                          onChange={() => commuta(p.id)} />)}</td>
                      <td data-label="Scadenza">{data(p.data_scadenza)}</td>
                      <td data-label="Descrizione">{p.direzione === 'ENTRATA' ? 'Entrata' : 'Uscita'}: {p.descrizione}</td>
                      <td data-label="Importo" className="cont-num">{euro(p.importo)}</td>
                      <td data-label="Resta" className="cont-num">{euro(p.residuo)}</td>
                      <td data-label="Stato"><StatoPartita partita={p} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )))}
        <p className="cont-nota"><Link to={`/contabilita/partite?bene_id=${immobileId}`}>Apri in Contabilità</Link></p>
      </section>
      {dialogo && (
        <RegistraMovimentoDialog partite={selezionate} onClose={() => setDialogo(false)}
          onSalvato={() => { setDialogo(false); setScelte([]); carica(); }} />
      )}
    </div>
  );
}
