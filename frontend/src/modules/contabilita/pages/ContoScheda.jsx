import { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { Button } from '../../../components/UI';
import { ConfirmDialog } from '../../../core/components/common';
import { useAuth } from '../../../contexts/AuthContext';
import { contiAPI, movimentiAPI } from '../services/contabilitaAPI';
import { data, euro, messaggioErrore } from '../formato';
import { ContoForm } from './ContiPage';
import '../components/contabilita.css';

/** One account: balance, movements and what each movement paid. */
export default function ContoScheda() {
  const { id } = useParams();
  const { hasPermission } = useAuth();
  const [conto, setConto] = useState(null);
  const [movimenti, setMovimenti] = useState([]);
  const [errore, setErrore] = useState(null);
  const [modifica, setModifica] = useState(false);
  const [daEliminare, setDaEliminare] = useState(null);

  const carica = useCallback(async () => {
    try {
      const [c, m] = await Promise.all([contiAPI.get(id), contiAPI.movimenti(id)]);
      setConto(c.data);
      setMovimenti(m.data);
    } catch (err) {
      setErrore(messaggioErrore(err, 'Errore nel caricamento del conto'));
    }
  }, [id]);

  useEffect(() => { carica(); }, [carica]);

  const elimina = async (m) => {
    setDaEliminare(null);
    try {
      await movimentiAPI.delete(m.id);
      carica();
    } catch (err) {
      setErrore(messaggioErrore(err, 'Errore nell\'eliminazione del movimento'));
    }
  };

  return (
    <div className="cont-pagina">
      <p className="cont-nota"><Link to="/contabilita/conti">Conti</Link></p>
      {errore && <p className="cont-errore" role="alert">{errore}</p>}
      {conto && (
        <>
          <div className="cont-pagina__testa">
            <h1>{conto.nome}</h1>
            {hasPermission('contabilita.edit') && !conto.tecnico && (
              <Button variant="secondary" onClick={() => setModifica(true)}>Modifica</Button>)}
          </div>
          <p className="cont-totali">
            <span>Saldo: {euro(conto.saldo)}</span>
            {conto.iban && <span>IBAN {conto.iban}</span>}
            <span>{conto.intestatari.map((i) => `${i.nome} ${i.quota}`).join(', ') || 'Senza intestatari'}</span>
          </p>
          {conto.tecnico && (
            <p className="cont-nota">Qui finiscono i pagamenti segnati nei moduli prima di attivare la contabilità:
              riassegnali ai conti veri quando puoi.</p>)}
          <div className="cont-tabella-wrap">
            <table className="cont-tabella">
              <thead>
                <tr><th scope="col">Data</th><th scope="col">Descrizione</th><th scope="col">Paga</th>
                  <th scope="col" className="cont-num">Importo</th><th scope="col"><span className="cont-sr">Azioni</span></th></tr>
              </thead>
              <tbody>
                {movimenti.map((m) => (
                  <tr key={m.id}>
                    <td>{data(m.data)}</td>
                    <td>{m.descrizione}</td>
                    <td>
                      {m.abbinamenti.map((a) => (
                        <div key={a.id}>{a.nascosta ? 'Partita non visibile' : a.descrizione}: {euro(a.importo)}</div>))}
                      {Number(m.non_abbinato) > 0 && <div className="cont-nota">Non abbinato: {euro(m.non_abbinato)}</div>}
                    </td>
                    <td className="cont-num">{euro(m.importo)}</td>
                    <td>{hasPermission('contabilita.delete') && (
                      <Button size="sm" variant="ghost" onClick={() => setDaEliminare(m)}
                        aria-label={`Elimina movimento ${m.descrizione}`}>Elimina</Button>)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {movimenti.length === 0 && <p className="scheda-empty">Nessun movimento</p>}
          </div>
        </>
      )}
      <ConfirmDialog isOpen={!!daEliminare} title="Elimina movimento" variant="danger" confirmLabel="Elimina"
        message={daEliminare ? `Eliminare il movimento "${daEliminare.descrizione}" del ${data(daEliminare.data)}? Le partite che pagava tornano da pagare.` : ''}
        onConfirm={() => elimina(daEliminare)} onCancel={() => setDaEliminare(null)} />
      {modifica && <ContoForm conto={conto} onClose={(s) => { setModifica(false); if (s) carica(); }} />}
    </div>
  );
}
