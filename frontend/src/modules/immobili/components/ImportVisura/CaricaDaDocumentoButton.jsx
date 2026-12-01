import { useState } from 'react';
import { renderIcon } from '../../../../components/Navigation/iconRegistry.jsx';
import ImportVisuraModal from './ImportVisuraModal';
import '../../../../components/Platform/ImportButton.css';

/** "Carica da documento" of the lists of beni: opens the visura import, refreshes the list after it. */
function CaricaDaDocumentoButton({ title, onImported }) {
  const [aperto, setAperto] = useState(false);
  return (
    <>
      <button type="button" className="btn-import" onClick={() => setAperto(true)} title={title}>
        <span className="btn-import-icon" aria-hidden="true">
          {renderIcon('upload', { size: 16, className: 'btn-import-icon-svg', fallbackClassName: 'btn-import-icon-svg' })}
        </span>
        Carica da documento
      </button>
      {aperto && <ImportVisuraModal onClose={() => setAperto(false)} onImported={onImported} />}
    </>
  );
}

export default CaricaDaDocumentoButton;
