import { useId, useRef, useState } from 'react';
import { Button } from '../../../../components/UI';
import { FormModal } from '../../../../core/components/FormBuilder/FormModal';
import { beniAPI } from '../../services/immobiliAPI';
import { formatApiError } from '../../../../utils/errorHandling';
import { opzioniCollegamento } from './opzioniCollegamento';
import SelettoreBeni from '../Selettore/SelettoreBeni';

/**
 * Modal to link the bene to another one: pick what to link, search the other
 * bene with the shared picker, optional start date and notes.
 */
export default function CollegamentoForm({ beneId, bene, onClose }) {
  const opzioni = opzioniCollegamento(bene);
  const uid = useId();
  const cercaRef = useRef(null);
  const [scelta, setScelta] = useState(0);
  const [altro, setAltro] = useState(null);
  const [dataInizio, setDataInizio] = useState('');
  const [note, setNote] = useState('');
  const [error, setError] = useState(null);
  const [manca, setManca] = useState(false);
  const [saving, setSaving] = useState(false);
  const tipoAltro = opzioni[scelta]?.tipoAltro;

  const salva = async (e) => {
    e.preventDefault();
    if (!altro) {
      setManca(true);
      cercaRef.current?.focus();
      return;
    }
    const opzione = opzioni[scelta];
    setSaving(true);
    setError(null);
    try {
      await beniAPI.creaCollegamento(beneId, {
        altro_bene_id: altro.id,
        tipo: opzione.tipo,
        questo_e: opzione.questo_e,
        data_inizio: dataInizio || null,
        note: note.trim() || null,
      });
      onClose(true);
    } catch (err) {
      setError(formatApiError(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <FormModal title="Collega un bene" size="small" onClose={() => onClose(false)}>
      <form className="collegamento-form" onSubmit={salva}>
        {error && <div className="collegamento-form__errore" role="alert">{error}</div>}
        <fieldset className="collegamento-form__campo">
          <legend>Collegamento</legend>
          {opzioni.map((o, i) => (
            <label key={`${o.tipo}-${o.questo_e}`} className="collegamento-opzione">
              <input type="radio" name={`${uid}-opzione`} checked={scelta === i}
                onChange={() => { setScelta(i); setAltro(null); }} />
              {o.etichetta}
            </label>
          ))}
        </fieldset>
        <div className="collegamento-form__campo">
          <SelettoreBeni key={tipoAltro} id={`${uid}-cerca`} inputRef={cercaRef}
            label="Cerca il bene (codice, indirizzo, comune o foglio/particella)"
            cosa="beni" tipoBene={tipoAltro} escludiBeneId={beneId} valore={altro}
            ariaDescribedBy={manca ? `${uid}-manca` : undefined} ariaInvalid={manca}
            onChange={(v) => { setAltro(v); setManca(false); }} />
          {manca && !altro && (
            <p id={`${uid}-manca`} className="collegamento-form__errore-campo">Scegli il bene da collegare</p>
          )}
        </div>
        <div className="collegamento-form__campo">
          <label htmlFor={`${uid}-inizio`}>Dal</label>
          <input id={`${uid}-inizio`} type="date" value={dataInizio} onChange={(e) => setDataInizio(e.target.value)} />
        </div>
        <div className="collegamento-form__campo">
          <label htmlFor={`${uid}-note`}>Note</label>
          <textarea id={`${uid}-note`} rows={2} value={note} onChange={(e) => setNote(e.target.value)} />
        </div>
        <div className="collegamento-form__azioni">
          <Button variant="secondary" type="button" onClick={() => onClose(false)} disabled={saving}>Annulla</Button>
          <Button type="submit" disabled={saving}>{saving ? 'Salvataggio…' : 'Salva'}</Button>
        </div>
      </form>
    </FormModal>
  );
}
