import { useId, useState } from 'react';
import { Button } from '../../../../components/UI';
import { formatApiError } from '../../../../utils/errorHandling';
import SelettoreBeni from '../Selettore/SelettoreBeni';

/**
 * Inline picker of a ramo, with the shared picker on active rami. escludiId leaves out a ramo and
 * its sub-rami; attualePercorso is the text path of the current ramo, shown as already chosen.
 * onConferma(id | null) does the move and may throw: its error is shown here.
 */
export default function SceltaRamo({
  label, vuoto, attuale = null, attualePercorso = '', escludiId = null, onConferma, onAnnulla,
}) {
  const [scelta, setScelta] = useState(attuale == null ? null : {
    genere: 'RAGGRUPPAMENTO', id: attuale, etichetta: attualePercorso, percorso: attualePercorso,
  });
  const uid = useId();
  const [error, setError] = useState(null);
  const [saving, setSaving] = useState(false);

  const conferma = async (e) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      await onConferma(scelta ? scelta.id : null);
    } catch (err) {
      setError(formatApiError(err));
      setSaving(false);
    }
  };

  return (
    <form className="scelta-ramo" onSubmit={conferma}>
      {error && <div className="scheda-error" role="alert">{error}</div>}
      <SelettoreBeni id={`${uid}-ramo`} label={label} cosa="rami" escludiRamo={escludiId ?? undefined}
        voceVuota={vuoto} valore={scelta} onChange={setScelta} autoFocus />
      <Button type="submit" size="sm" disabled={saving}>Conferma spostamento</Button>
      <Button type="button" variant="ghost" size="sm" onClick={onAnnulla} disabled={saving}>Annulla</Button>
    </form>
  );
}
