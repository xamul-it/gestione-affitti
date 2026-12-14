import { useEffect, useId, useMemo, useState } from 'react';
import { FormModal } from '../../../core/components/FormBuilder';
import { Button } from '../../../components/UI';
import { contiAPI, movimentiAPI } from '../services/contabilitaAPI';
import { centesimi, euro, messaggioErrore, oggi } from '../formato';
import Errore from './Errore';
import './contabilita.css';

/**
 * One dialog to record a receipt or a payment on one or more partite of the same direction:
 * account, date, amount (proposed: the sum of what each partita still lacks), split per partita.
 * The technical account of the payments recorded before the accounting is not offered.
 */
export default function RegistraMovimentoDialog({ partite, onSalvato, onClose }) {
  const uid = useId();
  const entrata = partite[0]?.direzione !== 'USCITA';
  const azione = entrata ? 'Registra incasso' : 'Registra pagamento';
  const [conti, setConti] = useState([]);
  const [contoId, setContoId] = useState('');
  const [giorno, setGiorno] = useState(oggi());
  const [righe, setRighe] = useState(() => Object.fromEntries(partite.map((p) => [p.id, String(Number(p.residuo))])));
  const [importoManuale, setImportoManuale] = useState(null);
  const [descrizione, setDescrizione] = useState(partite.length === 1 ? partite[0].descrizione : '');
  const [errore, setErrore] = useState(null);
  const [salvando, setSalvando] = useState(false);

  useEffect(() => {
    contiAPI.list({ attivi: true }).then((r) => {
      const veri = r.data.filter((c) => !c.tecnico);
      setConti(veri);
      if (veri.length) setContoId(String(veri[0].id));
    }).catch(() => setErrore('Impossibile caricare i conti'));
  }, []);

  const sommaRighe = useMemo(
    () => Object.values(righe).reduce((t, v) => t + Number(centesimi(v)), 0), [righe]);
  const importo = importoManuale ?? sommaRighe;
  const nonAbbinato = Number(centesimi(importo)) - sommaRighe;

  const salva = async (e) => {
    e.preventDefault();
    if (!contoId) { setErrore('Scegli il conto'); return; }
    setSalvando(true);
    setErrore(null);
    try {
      await movimentiAPI.registra({
        conto_id: Number(contoId), data: giorno, importo: centesimi(importo),
        descrizione: descrizione.trim() || azione,
        abbinamenti: partite.filter((p) => Number(centesimi(righe[p.id])) > 0)
          .map((p) => ({ partita_id: p.id, importo: centesimi(righe[p.id]) })),
      });
      onSalvato?.();
    } catch (err) {
      setErrore(messaggioErrore(err, 'Errore nella registrazione'));
    } finally {
      setSalvando(false);
    }
  };

  return (
    <FormModal title={azione} onClose={onClose}>
      <form className="cont-form" onSubmit={salva}>
        <div className="cont-form__riga">
          <div className="cont-form__campo">
            <label htmlFor={`${uid}-conto`}>Conto</label>
            <select id={`${uid}-conto`} value={contoId} onChange={(e) => setContoId(e.target.value)}>
              {conti.map((c) => <option key={c.id} value={c.id}>{c.nome}</option>)}
            </select>
            {conti.length === 0 && <p className="cont-nota">Nessun conto attivo: creane uno in Conti.</p>}
          </div>
          <div className="cont-form__campo">
            <label htmlFor={`${uid}-data`}>Data</label>
            <input id={`${uid}-data`} type="date" value={giorno} required onChange={(e) => setGiorno(e.target.value)} />
          </div>
          <div className="cont-form__campo">
            <label htmlFor={`${uid}-importo`}>Importo del movimento</label>
            <input id={`${uid}-importo`} type="number" step="0.01" min="0.01" required value={importo}
              onChange={(e) => setImportoManuale(e.target.value === '' ? '' : Number(e.target.value))} />
          </div>
        </div>
        <div className="cont-form__campo">
          <label htmlFor={`${uid}-descrizione`}>Descrizione</label>
          <input id={`${uid}-descrizione`} type="text" maxLength={300} value={descrizione}
            placeholder="es. Bonifico canone gennaio" onChange={(e) => setDescrizione(e.target.value)} />
        </div>
        <fieldset className="cont-form__ripartizione">
          <legend>Ripartizione sulle partite</legend>
          {partite.map((p) => (
            <div key={p.id} className="cont-form__partita">
              <label htmlFor={`${uid}-p${p.id}`}>Importo per {p.descrizione}</label>
              <span id={`${uid}-r${p.id}`} className="cont-nota">resta {euro(p.residuo)}</span>
              <input id={`${uid}-p${p.id}`} type="number" step="0.01" min="0" aria-describedby={`${uid}-r${p.id}`}
                value={righe[p.id]} onChange={(e) => setRighe({ ...righe, [p.id]: e.target.value })} />
            </div>
          ))}
          {nonAbbinato > 0.004 && (
            <p className="cont-nota" role="status">{euro(nonAbbinato)} non abbinati a nessuna partita</p>
          )}
        </fieldset>
        <Errore messaggio={errore} />
        <div className="cont-form__azioni">
          <Button type="button" variant="secondary" onClick={onClose}>Annulla</Button>
          <Button type="submit" disabled={salvando}>{salvando ? 'Salvataggio…' : azione}</Button>
        </div>
      </form>
    </FormModal>
  );
}
