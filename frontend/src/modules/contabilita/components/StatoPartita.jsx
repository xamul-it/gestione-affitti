import { Badge } from '../../../components/UI';

const STATI = {
  APERTA: { testo: 'Aperta', variante: 'neutral' },
  PARZIALE: { testo: 'Parziale', variante: 'warning' },
  PAGATA: { testo: 'Pagata', variante: 'success' },
  ANNULLATA: { testo: 'Annullata', variante: 'neutral' },
};

/** State of a partita plus the "in ritardo" and "quote da completare" signals. */
export default function StatoPartita({ partita }) {
  const stato = STATI[partita.stato] || { testo: partita.stato, variante: 'neutral' };
  return (
    <span className="cont-stato">
      <Badge variant={stato.variante}>{stato.testo}</Badge>
      {partita.in_ritardo && <Badge variant="danger">In ritardo</Badge>}
      {partita.quote_da_completare && <Badge variant="warning">Quote da completare</Badge>}
    </span>
  );
}
