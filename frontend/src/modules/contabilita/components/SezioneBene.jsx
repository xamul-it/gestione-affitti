import { useCallback, useEffect, useId, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Button } from '../../../components/UI';
import { partiteAPI } from '../services/contabilitaAPI';
import { anno, data, euro } from '../formato';
import RegistraMovimentoDialog from './RegistraMovimentoDialog';
import StatoPartita from './StatoPartita';
import './contabilita.css';

const DA_PAGARE = ['APERTA', 'PARZIALE'];

/**
 * "Entrate e uscite" on the scheda of a bene (extension point immobile.detail.sections).
 * Renders nothing when contabilita is not enabled in the tenant (403) or the bene is not visible.
 */
export default function SezioneBene({ immobileId }) {
  const uid = useId();
  const [partite, setPartite] = useState(null);
  const [scelte, setScelte] = useState([]);
  const [dialogo, setDialogo] = useState(false);

  const carica = useCallback(async () => {
    try {
      const r = await partiteAPI.list({ bene_id: immobileId, limit: 500 });
      setPartite(r.data.voci);
    } catch {
      setPartite(null);
    }
  }, [immobileId]);

  useEffect(() => { if (immobileId) carica(); }, [immobileId, carica]);

  const perAnno = useMemo(() => {
    const gruppi = {};
    (partite || []).forEach((p) => { (gruppi[anno(p)] ||= []).push(p); });
    return Object.entries(gruppi).sort(([a], [b]) => b.localeCompare(a));
  }, [partite]);

  if (!partite) return null;

  const selezionate = partite.filter((p) => scelte.includes(p.id));
  const stessaDirezione = new Set(selezionate.map((p) => p.direzione)).size === 1;
  const commuta = (id) => setScelte((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));

  return (
    <div className="scheda-card">
      <section aria-labelledby={`${uid}-titolo`} className="cont-sezione-bene">
        <div className="cont-sezione-bene__testa">
          <h3 id={`${uid}-titolo`} className="scheda-card__title">Entrate e uscite</h3>
          <Button size="sm" variant="secondary" disabled={!selezionate.length || !stessaDirezione}
            onClick={() => setDialogo(true)}>
            Registra incasso/pagamento
          </Button>
        </div>
        {selezionate.length > 0 && !stessaDirezione && (
          <p className="cont-nota" role="status">Scegli solo entrate o solo uscite.</p>
        )}
        {partite.length === 0 ? <p className="scheda-empty">Nessuna partita su questo bene</p> : perAnno.map(([a, righe]) => (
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
                      <td>{DA_PAGARE.includes(p.stato) && (
                        <input type="checkbox" aria-label={`Scegli ${p.descrizione}`} checked={scelte.includes(p.id)}
                          onChange={() => commuta(p.id)} />)}</td>
                      <td>{data(p.data_scadenza)}</td>
                      <td>{p.direzione === 'ENTRATA' ? 'Entrata' : 'Uscita'}: {p.descrizione}</td>
                      <td className="cont-num">{euro(p.importo)}</td>
                      <td className="cont-num">{euro(p.residuo)}</td>
                      <td><StatoPartita partita={p} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        ))}
        <p className="cont-nota"><Link to={`/contabilita/partite?bene_id=${immobileId}`}>Apri in Contabilità</Link></p>
      </section>
      {dialogo && (
        <RegistraMovimentoDialog partite={selezionate} onClose={() => setDialogo(false)}
          onSalvato={() => { setDialogo(false); setScelte([]); carica(); }} />
      )}
    </div>
  );
}
