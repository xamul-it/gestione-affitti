import { ErrorMessage } from '../../../core/components/common';

/** Shared error message, announced to screen readers; onRetry adds "Riprova" for loadings. */
export default function Errore({ messaggio, onRetry }) {
  if (!messaggio) return null;
  return (
    <div role="alert">
      <ErrorMessage message={messaggio} onRetry={onRetry} />
    </div>
  );
}
