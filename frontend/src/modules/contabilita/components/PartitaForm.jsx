import { useEffect, useId, useState } from 'react';
import { FormModal } from '../../../core/components/FormBuilder';
import { Button } from '../../../components/UI';
import SelettoreBeni from '../../immobili/components/Selettore/SelettoreBeni';
import { partiteAPI, vociAPI } from '../services/contabilitaAPI';
import { centesimi, messaggioErrore } from '../formato';
import Errore from './Errore';
import './contabilita.css';

/**
 * New manual partita: direction, voce, amount, due date, period, counterpart and the beni it
 * concerns (with the amount of each when there are several). Shares come from the roles of the beni.
 */
export default function PartitaForm({ onClose }) {
  const uid = useId();
  const [direzione, setDirezione] = useState('USCITA');
  const [voci, setVoci] = useState([]);
  const [voce, setVoce] = useState('');
  const [descrizione, setDescrizione] = useState('');
  const [importo, setImporto] = useState('');
  const [scadenza, setScadenza] = useState('');
  const [dal, setDal] = useState('');
  const [al, setAl] = useState('');
  const [controparte, setControparte] = useState('');
  const [beni, setBeni] = useState([]);
  const [errore, setErrore] = useState(null);
  const [salvando, setSalvando] = useState(false);

  useEffect(() => {
    vociAPI.list({ tipo: direzione === 'ENTRATA' ? 'RICAVO' : 'COSTO' }).then((r) => {
      setVoci(r.data);
      setVoce((v) => (r.data.some((x) => x.codice === v) ? v : (r.data[0]?.codice || '')));
    }).catch(() => setErrore('Impossibile caricare le voci'));
  }, [direzione]);

  const aggiungiBene = (v) => {
    if (v && v.genere === 'BENE' && !beni.some((b) => b.bene_id === v.id)) {
      setBeni([...beni, { bene_id: v.id, etichetta: v.etichetta, importo: '' }]);
    }
  };

  const salva = async (e) => {
    e.preventDefault();
    setSalvando(true);
    setErrore(null);
    try {
      await partiteAPI.create({
        direzione, voce_codice: voce, descrizione: descrizione.trim(), importo: centesimi(importo),
        data_scadenza: scadenza || null, competenza_dal: dal || null, competenza_al: al || null,
        controparte_testo: controparte.trim() || null,
        beni: beni.map((b) => ({ bene_id: b.bene_id, importo: beni.length > 1 ? centesimi(b.importo) : null })),
      });
      onClose(true);
    } catch (err) {
      setErrore(messaggioErrore(err, 'Errore nel salvataggio della partita'));
    } finally {
      setSalvando(false);
    }
  };

  return (
    <FormModal title="Nuova partita" onClose={() => onClose(false)} size="large">
      <form className="cont-form" onSubmit={salva}>
        <div className="cont-form__riga">
          <div className="cont-form__campo">
            <label htmlFor={`${uid}-dir`}>Tipo</label>
            <select id={`${uid}-dir`} value={direzione} onChange={(e) => setDirezione(e.target.value)}>
              <option value="USCITA">Da pagare</option>
              <option value="ENTRATA">Da incassare</option>
            </select>
          </div>
          <div className="cont-form__campo">
            <label htmlFor={`${uid}-voce`}>Categoria</label>
            <select id={`${uid}-voce`} value={voce} required onChange={(e) => setVoce(e.target.value)}>
              {voci.map((v) => <option key={v.codice} value={v.codice}>{v.nome}</option>)}
            </select>
          </div>
          <div className="cont-form__campo">
            <label htmlFor={`${uid}-importo`}>Importo (€)</label>
            <input id={`${uid}-importo`} type="number" step="0.01" min="0" required value={importo}
              onChange={(e) => setImporto(e.target.value)} />
          </div>
        </div>
        <div className="cont-form__campo">
          <label htmlFor={`${uid}-desc`}>Descrizione</label>
          <input id={`${uid}-desc`} type="text" required maxLength={300} value={descrizione}
            placeholder="es. IMU 2026 acconto" onChange={(e) => setDescrizione(e.target.value)} />
        </div>
        <div className="cont-form__riga">
          <div className="cont-form__campo">
            <label htmlFor={`${uid}-scad`}>Scadenza</label>
            <input id={`${uid}-scad`} type="date" value={scadenza} onChange={(e) => setScadenza(e.target.value)} />
          </div>
          <div className="cont-form__campo">
            <label htmlFor={`${uid}-dal`}>Competenza dal</label>
            <input id={`${uid}-dal`} type="date" value={dal} onChange={(e) => setDal(e.target.value)} />
          </div>
          <div className="cont-form__campo">
            <label htmlFor={`${uid}-al`}>al</label>
            <input id={`${uid}-al`} type="date" value={al} onChange={(e) => setAl(e.target.value)} />
          </div>
        </div>
        <div className="cont-form__campo">
          <label htmlFor={`${uid}-contro`}>{direzione === 'ENTRATA' ? 'Chi paga' : 'A chi si paga'}</label>
          <input id={`${uid}-contro`} type="text" maxLength={200} value={controparte}
            placeholder="es. Comune di Bologna" onChange={(e) => setControparte(e.target.value)} />
        </div>
        <SelettoreBeni id={`${uid}-beni`} label="Aggiungi un bene" cosa="beni" valore={null} onChange={aggiungiBene} />
        {beni.length > 0 && (
          <ul className="cont-beni">
            {beni.map((b) => (
              <li key={b.bene_id}>
                <span>{b.etichetta}</span>
                {beni.length > 1 && (
                  <input type="number" step="0.01" min="0" required aria-label={`Importo per ${b.etichetta}`}
                    value={b.importo}
                    onChange={(e) => setBeni(beni.map((x) => (x.bene_id === b.bene_id ? { ...x, importo: e.target.value } : x)))} />
                )}
                <Button type="button" size="sm" variant="ghost" aria-label={`Togli ${b.etichetta}`}
                  onClick={() => setBeni(beni.filter((x) => x.bene_id !== b.bene_id))}>Togli</Button>
              </li>
            ))}
          </ul>
        )}
        <p className="cont-nota">Le quote di ciascuno si calcolano da chi ha diritti sui beni alla data di competenza.</p>
        <Errore messaggio={errore} />
        <div className="cont-form__azioni">
          <Button type="button" variant="secondary" onClick={() => onClose(false)}>Annulla</Button>
          <Button type="submit" disabled={salvando || !voce}>{salvando ? 'Salvataggio…' : 'Salva'}</Button>
        </div>
      </form>
    </FormModal>
  );
}
