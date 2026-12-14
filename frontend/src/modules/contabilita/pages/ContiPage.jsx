import { useCallback, useEffect, useId, useState } from 'react';
import { Link } from 'react-router-dom';
import { Badge, Button } from '../../../components/UI';
import { EmptyState, LoadingSpinner } from '../../../core/components/common';
import Errore from '../components/Errore';
import { FormModal } from '../../../core/components/FormBuilder';
import { useAuth } from '../../../contexts/AuthContext';
import SoggettoPicker from '../../anagrafica_italiana/components/SoggettiAnagrafici/SoggettoPicker';
import { contiAPI } from '../services/contabilitaAPI';
import { centesimi, euro, messaggioErrore } from '../formato';
import '../components/contabilita.css';

const TIPI = { BANCA: 'Conto in banca', CASSA: 'Contanti', CARTA: 'Carta', ALTRO: 'Altro' };

function nomeSoggetto(s) {
  return s?.nome_completo || [s?.nome, s?.cognome].filter(Boolean).join(' ') || s?.ragione_sociale || '';
}

/** New account (or edit): owners with shares; all shares empty = equal parts. */
export function ContoForm({ conto, onClose }) {
  const uid = useId();
  const [dati, setDati] = useState({
    nome: conto?.nome || '', tipo: conto?.tipo || 'BANCA', banca: conto?.banca || '', iban: conto?.iban || '',
    saldo_iniziale: conto ? String(Number(conto.saldo_iniziale)) : '0', data_saldo_iniziale: conto?.data_saldo_iniziale || '',
    attivo: conto ? conto.attivo : true, note: conto?.note || '',
  });
  const [intestatari, setIntestatari] = useState(
    (conto?.intestatari || []).map((i) => ({ soggetto_id: i.soggetto_id, nome: i.nome, quota: i.quota })));
  const [errore, setErrore] = useState(null);
  const campo = (k) => (e) => setDati({ ...dati, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value });

  const salva = async (e) => {
    e.preventDefault();
    setErrore(null);
    const quoteVuote = intestatari.every((i) => !i.quota);
    const corpo = {
      ...dati, banca: dati.banca || null, iban: dati.iban || null, note: dati.note || null,
      saldo_iniziale: centesimi(dati.saldo_iniziale), data_saldo_iniziale: dati.data_saldo_iniziale || null,
      intestatari: intestatari.map((i) => ({ soggetto_id: i.soggetto_id, quota: quoteVuote ? null : i.quota || null })),
    };
    try {
      if (conto) await contiAPI.update(conto.id, corpo);
      else await contiAPI.create(corpo);
      onClose(true);
    } catch (err) {
      setErrore(messaggioErrore(err, 'Errore nel salvataggio del conto'));
    }
  };

  return (
    <FormModal title={conto ? 'Modifica conto' : 'Nuovo conto'} onClose={() => onClose(false)} size="large">
      <form className="cont-form" onSubmit={salva}>
        <div className="cont-form__riga">
          <div className="cont-form__campo">
            <label htmlFor={`${uid}-nome`}>Nome</label>
            <input id={`${uid}-nome`} required maxLength={150} value={dati.nome} onChange={campo('nome')}
              placeholder="es. Conto BPER Mario" />
          </div>
          <div className="cont-form__campo">
            <label htmlFor={`${uid}-tipo`}>Tipo</label>
            <select id={`${uid}-tipo`} value={dati.tipo} onChange={campo('tipo')}>
              {Object.entries(TIPI).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </div>
        </div>
        <div className="cont-form__riga">
          <div className="cont-form__campo">
            <label htmlFor={`${uid}-banca`}>Banca</label>
            <input id={`${uid}-banca`} maxLength={150} value={dati.banca} onChange={campo('banca')} />
          </div>
          <div className="cont-form__campo">
            <label htmlFor={`${uid}-iban`}>IBAN</label>
            <input id={`${uid}-iban`} maxLength={42} value={dati.iban} onChange={campo('iban')} />
          </div>
        </div>
        <div className="cont-form__riga">
          <div className="cont-form__campo">
            <label htmlFor={`${uid}-saldo`}>Saldo iniziale (€)</label>
            <input id={`${uid}-saldo`} type="number" step="0.01" value={dati.saldo_iniziale} onChange={campo('saldo_iniziale')} />
          </div>
          <div className="cont-form__campo">
            <label htmlFor={`${uid}-dsaldo`}>alla data</label>
            <input id={`${uid}-dsaldo`} type="date" value={dati.data_saldo_iniziale} onChange={campo('data_saldo_iniziale')} />
          </div>
          <label className="cont-check"><input type="checkbox" checked={dati.attivo} onChange={campo('attivo')} /> Attivo</label>
        </div>
        <fieldset className="cont-form__ripartizione">
          <legend>Intestatari</legend>
          {intestatari.map((i, n) => (
            <div key={i.soggetto_id} className="cont-form__partita">
              <span>{i.nome}</span>
              <input type="text" aria-label={`Quota di ${i.nome}`} placeholder="parti uguali" value={i.quota || ''}
                onChange={(e) => setIntestatari(intestatari.map((x, k) => (k === n ? { ...x, quota: e.target.value } : x)))} />
              <Button type="button" size="sm" variant="ghost" aria-label={`Togli ${i.nome}`}
                onClick={() => setIntestatari(intestatari.filter((_, k) => k !== n))}>Togli</Button>
            </div>
          ))}
          <SoggettoPicker label="Aggiungi intestatario" value={null}
            onSelect={(s) => s && !intestatari.some((i) => i.soggetto_id === s.id)
              && setIntestatari([...intestatari, { soggetto_id: s.id, nome: nomeSoggetto(s), quota: '' }])} />
          <p className="cont-nota">Quote come frazioni (es. 1/2); lasciale vuote per parti uguali.</p>
        </fieldset>
        <Errore messaggio={errore} />
        <div className="cont-form__azioni">
          <Button type="button" variant="secondary" onClick={() => onClose(false)}>Annulla</Button>
          <Button type="submit">Salva</Button>
        </div>
      </form>
    </FormModal>
  );
}

/** Accounts with their computed balance. */
export default function ContiPage() {
  const { hasPermission } = useAuth();
  const [conti, setConti] = useState(null);
  const [errore, setErrore] = useState(null);
  const [nuovo, setNuovo] = useState(false);

  const carica = useCallback(async () => {
    try {
      setConti((await contiAPI.list()).data);
      setErrore(null);
    } catch (err) {
      setErrore(messaggioErrore(err, 'Errore nel caricamento dei conti'));
    }
  }, []);

  useEffect(() => { carica(); }, [carica]);

  return (
    <div className="cont-pagina">
      <div className="cont-pagina__testa">
        <h1>Conti</h1>
        {hasPermission('contabilita.create') && <Button onClick={() => setNuovo(true)}>Nuovo conto</Button>}
      </div>
      <Errore messaggio={errore} onRetry={carica} />
      {!conti && !errore && <LoadingSpinner message="Caricamento conti…" />}
      {conti && conti.length === 0 && (
        <EmptyState title="Nessun conto" message="Crea un conto per registrare incassi e pagamenti." />)}
      {conti && conti.length > 0 && (
        <div className="cont-tabella-wrap">
          <table className="cont-tabella">
            <thead>
              <tr><th scope="col">Conto</th><th scope="col">Tipo</th><th scope="col">Intestatari</th>
                <th scope="col" className="cont-num">Saldo</th></tr>
            </thead>
            <tbody>
              {conti.map((c) => (
                <tr key={c.id} className={c.attivo ? '' : 'cont-riga--spenta'}>
                  <td data-label="Conto"><Link to={`/contabilita/conti/${c.id}`}>{c.nome}</Link>
                    {!c.attivo && <> <Badge variant="neutral">Archiviato</Badge></>}</td>
                  <td data-label="Tipo">{TIPI[c.tipo] || c.tipo}</td>
                  <td data-label="Intestatari">{c.intestatari.map((i) => `${i.nome} ${i.quota}`).join(', ') || '—'}</td>
                  <td data-label="Saldo" className="cont-num">{euro(c.saldo)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {nuovo && <ContoForm onClose={(salvato) => { setNuovo(false); if (salvato) carica(); }} />}
    </div>
  );
}
