import { useCallback, useEffect, useId, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { Button } from '../../../components/UI';
import { useAuth } from '../../../contexts/AuthContext';
import PartitaForm from '../components/PartitaForm';
import RegistraMovimentoDialog from '../components/RegistraMovimentoDialog';
import StatoPartita from '../components/StatoPartita';
import { partiteAPI } from '../services/contabilitaAPI';
import { data, euro, messaggioErrore } from '../formato';
import '../components/contabilita.css';

const STATI = { aperte: 'APERTA,PARZIALE', pagate: 'PAGATA', annullate: 'ANNULLATA', tutte: '' };
const PAGINA = 50;

/** Partite: what is to be collected and paid, with filters, totals and "Registra incasso/pagamento". */
export default function PartitePage() {
  const uid = useId();
  const { hasPermission } = useAuth();
  const [params] = useSearchParams();
  const beneId = params.get('bene_id');
  const [filtri, setFiltri] = useState({ stato: 'aperte', direzione: '', in_ritardo: false,
    quote_da_completare: false, anno: '' });
  const [offset, setOffset] = useState(0);
  const [risposta, setRisposta] = useState(null);
  const [errore, setErrore] = useState(null);
  const [messaggio, setMessaggio] = useState(null);
  const [scelte, setScelte] = useState([]);
  const [dialogo, setDialogo] = useState(false);
  const [nuova, setNuova] = useState(false);

  const carica = useCallback(async () => {
    try {
      const r = await partiteAPI.list({
        stato: STATI[filtri.stato] || undefined, direzione: filtri.direzione || undefined,
        in_ritardo: filtri.in_ritardo || undefined, quote_da_completare: filtri.quote_da_completare || undefined,
        anno: filtri.anno || undefined, bene_id: beneId || undefined, offset, limit: PAGINA,
      });
      setRisposta(r.data);
      setErrore(null);
    } catch (err) {
      setErrore(messaggioErrore(err, 'Errore nel caricamento delle partite'));
    }
  }, [filtri, offset, beneId]);

  useEffect(() => { carica(); }, [carica]);

  const cambia = (campo, valore) => { setOffset(0); setScelte([]); setFiltri({ ...filtri, [campo]: valore }); };
  const voci = risposta?.voci || [];
  const selezionate = voci.filter((p) => scelte.includes(p.id));
  const stessaDirezione = new Set(selezionate.map((p) => p.direzione)).size === 1;

  const accetta = async (p) => {
    try {
      await partiteAPI.accettaDifferenza(p.id);
      carica();
    } catch (err) {
      setErrore(messaggioErrore(err, 'Impossibile accettare la differenza'));
    }
  };

  const riallinea = async () => {
    try {
      const r = await partiteAPI.riallinea();
      setMessaggio(`Riallineamento: ${r.data.create} create, ${r.data.aggiornate} aggiornate, `
        + `${r.data.pagamenti_importati} pagamenti importati`
        + (r.data.conflitti.length ? `, ${r.data.conflitti.length} da verificare` : ''));
      carica();
    } catch (err) {
      setErrore(messaggioErrore(err, 'Errore nel riallineamento'));
    }
  };

  const totale = risposta?.totale ?? 0;

  return (
    <div className="cont-pagina">
      <div className="cont-pagina__testa">
        <h1>Partite</h1>
        <div className="cont-pagina__azioni">
          {hasPermission('contabilita.edit') && (
            <Button variant="secondary" onClick={riallinea}>Riallinea</Button>)}
          {hasPermission('contabilita.create') && (
            <Button variant="secondary" disabled={!selezionate.length || !stessaDirezione}
              onClick={() => setDialogo(true)}>Registra incasso/pagamento</Button>)}
          {hasPermission('contabilita.create') && <Button onClick={() => setNuova(true)}>Nuova partita</Button>}
        </div>
      </div>

      <form className="cont-filtri" onSubmit={(e) => e.preventDefault()} aria-label="Filtri">
        <div className="cont-form__campo">
          <label htmlFor={`${uid}-stato`}>Stato</label>
          <select id={`${uid}-stato`} value={filtri.stato} onChange={(e) => cambia('stato', e.target.value)}>
            <option value="aperte">Da incassare o pagare</option>
            <option value="pagate">Pagate</option>
            <option value="annullate">Annullate</option>
            <option value="tutte">Tutte</option>
          </select>
        </div>
        <div className="cont-form__campo">
          <label htmlFor={`${uid}-dir`}>Tipo</label>
          <select id={`${uid}-dir`} value={filtri.direzione} onChange={(e) => cambia('direzione', e.target.value)}>
            <option value="">Entrate e uscite</option>
            <option value="ENTRATA">Entrate</option>
            <option value="USCITA">Uscite</option>
          </select>
        </div>
        <div className="cont-form__campo">
          <label htmlFor={`${uid}-anno`}>Anno</label>
          <input id={`${uid}-anno`} type="number" min="1900" max="2100" value={filtri.anno}
            onChange={(e) => cambia('anno', e.target.value)} />
        </div>
        <label className="cont-check"><input type="checkbox" checked={filtri.in_ritardo}
          onChange={(e) => cambia('in_ritardo', e.target.checked)} /> Solo in ritardo</label>
        <label className="cont-check"><input type="checkbox" checked={filtri.quote_da_completare}
          onChange={(e) => cambia('quote_da_completare', e.target.checked)} /> Quote da completare</label>
      </form>
      {beneId && <p className="cont-nota">Solo le partite del bene scelto. <Link to="/contabilita/partite">Tutte</Link></p>}

      {risposta && (
        <p className="cont-totali" role="status">
          <span>{totale === 1 ? '1 partita' : `${totale} partite`}</span>
          <span>Da incassare: {euro(risposta.totali.entrate_aperte)}</span>
          <span>Da pagare: {euro(risposta.totali.uscite_aperte)}</span>
        </p>
      )}
      {messaggio && <p className="cont-nota" role="status">{messaggio}</p>}
      {selezionate.length > 0 && !stessaDirezione && (
        <p className="cont-nota" role="status">Scegli solo entrate o solo uscite.</p>)}
      {errore && <p className="cont-errore" role="alert">{errore}</p>}

      <div className="cont-tabella-wrap">
        <table className="cont-tabella">
          <thead>
            <tr><th scope="col"><span className="cont-sr">Scegli</span></th><th scope="col">Scadenza</th>
              <th scope="col">Descrizione</th><th scope="col">Beni</th><th scope="col" className="cont-num">Importo</th>
              <th scope="col" className="cont-num">Resta</th><th scope="col">Stato</th></tr>
          </thead>
          <tbody>
            {voci.map((p) => (
              <tr key={p.id}>
                <td>{['APERTA', 'PARZIALE'].includes(p.stato) && (
                  <input type="checkbox" aria-label={`Scegli ${p.descrizione}`} checked={scelte.includes(p.id)}
                    onChange={() => setScelte((s) => (s.includes(p.id) ? s.filter((x) => x !== p.id) : [...s, p.id]))} />)}</td>
                <td>{data(p.data_scadenza)}</td>
                <td>
                  <span className="cont-direzione">{p.direzione === 'ENTRATA' ? 'Entrata' : 'Uscita'}</span> {p.descrizione}
                  {p.link_origine && <> · <Link to={p.link_origine}>origine</Link></>}
                  {p.differenza_origine != null && (
                    <span className="cont-differenza">
                      Il modulo indica {euro(p.differenza_origine)}, registrati {euro(p.importo)}
                      {hasPermission('contabilita.edit') && (
                        <Button size="sm" variant="secondary" onClick={() => accetta(p)}
                          aria-label={`Accetta ${euro(p.differenza_origine)} per ${p.descrizione}`}>Accetta</Button>)}
                    </span>
                  )}
                </td>
                <td>{p.beni.map((b) => b.codice).join(', ') || '—'}</td>
                <td className="cont-num">{euro(p.importo)}</td>
                <td className="cont-num">{euro(p.residuo)}</td>
                <td><StatoPartita partita={p} /></td>
              </tr>
            ))}
          </tbody>
        </table>
        {risposta && voci.length === 0 && <p className="scheda-empty">Nessuna partita con questi filtri</p>}
      </div>
      {totale > PAGINA && (
        <div className="cont-paginazione">
          <Button variant="secondary" size="sm" disabled={offset === 0}
            onClick={() => setOffset(Math.max(0, offset - PAGINA))}>Precedenti</Button>
          <span>{offset + 1}–{Math.min(offset + PAGINA, totale)} di {totale}</span>
          <Button variant="secondary" size="sm" disabled={offset + PAGINA >= totale}
            onClick={() => setOffset(offset + PAGINA)}>Successive</Button>
        </div>
      )}

      {dialogo && (
        <RegistraMovimentoDialog partite={selezionate} onClose={() => setDialogo(false)}
          onSalvato={() => { setDialogo(false); setScelte([]); carica(); }} />)}
      {nuova && <PartitaForm onClose={(salvata) => { setNuova(false); if (salvata) carica(); }} />}
    </div>
  );
}
