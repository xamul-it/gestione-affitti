import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import RaggruppamentoScheda from './RaggruppamentoScheda';
import { beniAPI, raggruppamentiAPI } from '../../services/immobiliAPI';
import { subscribeToToasts } from '../../../../core/hooks/useToast';

vi.mock('../../services/immobiliAPI', () => ({
  raggruppamentiAPI: {
    getById: vi.fn(), getAll: vi.fn(), update: vi.fn(), sposta: vi.fn(), delete: vi.fn(),
    getRelazioni: vi.fn(), createRelazione: vi.fn(), create: vi.fn(),
  },
  beniAPI: { cerca: vi.fn() },
}));
vi.mock('../../../../core/components/Documenti/DocumentiPanel', () => ({
  default: ({ entityType, entityId, readOnly, onChange }) => (
    <div>
      Pannello documenti {entityType} {entityId}{readOnly ? ' sola lettura' : ''}
      <button type="button" onClick={onChange}>documento cambiato</button>
    </div>
  ),
}));
vi.mock('../../../../components/Platform/Scadenze/ScadenzeSection', () => ({
  default: ({ modulo, entityType, entityId }) => <div>Scadenze {modulo} {entityType} {entityId}</div>,
}));
vi.mock('./ApplicaDirittoForm', () => ({
  default: ({ ramoId, nomeRamo, onClose }) => (
    <div>Applica a {ramoId} {nomeRamo}<button type="button" onClick={() => onClose(true)}>Fatto</button></div>
  ),
}));
vi.mock('../BeneScheda/SoggettiSection', () => ({
  default: ({ famiglie }) => <div>Soggetti del ramo {famiglie.join(',')}</div>,
}));

const dettaglio = {
  id: 2, tipo: 'EDIFICIO', nome: 'Edificio A', attivo: true, descrizione: null, note: null, padre_id: 1,
  percorso: [{ id: 1, nome: 'Complesso Forlì', tipo: 'COMPLESSO' }, { id: 2, nome: 'Edificio A', tipo: 'EDIFICIO' }],
  figli: [{ id: 3, tipo: 'ALTRO', nome: 'Cantine', attivo: true }],
  beni: [{ id: 9, codice: 'FO-001', tipo_bene: 'UNITA', descrizione: null },
    { id: 10, codice: 'FO-002', tipo_bene: 'UNITA', descrizione: null }],
};
const albero = [{ id: 1, nome: 'Complesso Forlì', figli: [
  { id: 2, nome: 'Edificio A', figli: [{ id: 3, nome: 'Cantine', figli: [] }] },
  { id: 4, nome: 'Edificio B', figli: [] },
] }];

const renderScheda = () => render(
  <MemoryRouter initialEntries={['/raggruppamenti/2']}>
    <Routes>
      <Route path="/raggruppamenti/:id" element={<RaggruppamentoScheda />} />
      <Route path="/raggruppamenti" element={<div>Albero</div>} />
    </Routes>
  </MemoryRouter>,
);

describe('RaggruppamentoScheda', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    raggruppamentiAPI.getById.mockResolvedValue({ data: dettaglio });
    raggruppamentiAPI.getAll.mockResolvedValue({ data: albero });
    beniAPI.cerca.mockResolvedValue({ data: { voci: [
      { genere: 'RAGGRUPPAMENTO', id: 1, tipo_raggruppamento: 'COMPLESSO', etichetta: 'Complesso Forlì', percorso: 'Complesso Forlì' },
      { genere: 'RAGGRUPPAMENTO', id: 4, tipo_raggruppamento: 'EDIFICIO', etichetta: 'Edificio B', percorso: 'Complesso Forlì › Edificio B' },
    ], totale: 2, altri: false } });
    raggruppamentiAPI.update.mockResolvedValue({ data: { ...dettaglio, attivo: false } });
    raggruppamentiAPI.sposta.mockResolvedValue({ data: dettaglio });
    raggruppamentiAPI.delete.mockResolvedValue({});
  });

  it('shows path, children, beni and the ramo relations without rights in rem', async () => {
    renderScheda();
    expect(await screen.findByRole('heading', { name: 'Edificio A', level: 2 })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Complesso Forlì' })).toHaveAttribute('href', '/raggruppamenti/1');
    expect(screen.getByRole('link', { name: 'Cantine' })).toHaveAttribute('href', '/raggruppamenti/3');
    expect(screen.getByRole('link', { name: /FO-002/ })).toHaveAttribute('href', '/beni/10');
    expect(screen.getByText('Soggetti del ramo godimento,incarichi')).toBeInTheDocument();
  });

  it('archives the ramo once, even on a double click, and confirms it', async () => {
    const toasts = [];
    const stop = subscribeToToasts((t) => toasts.push(t));
    renderScheda();
    await screen.findByRole('heading', { name: 'Edificio A', level: 2 });
    const archivia = screen.getByRole('button', { name: 'Archivia' });
    fireEvent.click(archivia);
    fireEvent.click(archivia);
    await waitFor(() => expect(toasts.map((t) => t.message)).toContain('Raggruppamento archiviato'));
    expect(raggruppamentiAPI.update).toHaveBeenCalledTimes(1);
    expect(raggruppamentiAPI.update).toHaveBeenCalledWith(2, { attivo: false });
    stop?.();
  });

  it('moves the ramo, without itself and its sub-rami among the choices', async () => {
    renderScheda();
    await screen.findByRole('heading', { name: 'Edificio A', level: 2 });
    fireEvent.click(screen.getByRole('button', { name: 'Sposta' }));
    await screen.findByLabelText('Raggruppamento superiore');
    expect(screen.getByText('Complesso Forlì', { selector: 'strong' })).toBeInTheDocument();
    fireEvent.click(await screen.findByRole('button', { name: /Complesso Forlì › Edificio B/ }));
    expect(beniAPI.cerca).toHaveBeenCalledWith(expect.objectContaining({ cosa: 'rami', escludiRamo: 2 }));
    expect(screen.getByRole('button', { name: 'Nessuno (livello più alto)' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Conferma spostamento' }));
    await waitFor(() => expect(raggruppamentiAPI.sposta).toHaveBeenCalledWith(2, 4));
  });

  it('asks before deleting and says what moves up', async () => {
    renderScheda();
    await screen.findByRole('heading', { name: 'Edificio A', level: 2 });
    fireEvent.click(screen.getByRole('button', { name: 'Elimina' }));
    expect(screen.getByText(/1 sottoraggruppamento e 2 beni salgono in Complesso Forlì/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Elimina definitivamente' }));
    await waitFor(() => expect(raggruppamentiAPI.delete).toHaveBeenCalledWith(2));
    expect(await screen.findByText('Albero')).toBeInTheDocument();
  });

  it('shows the server message when the ramo cannot be deleted', async () => {
    raggruppamentiAPI.delete.mockRejectedValue({
      response: { status: 409, data: { detail: 'Il raggruppamento ha relazioni, documenti o scadenze: archivialo' } },
    });
    renderScheda();
    await screen.findByRole('heading', { name: 'Edificio A', level: 2 });
    fireEvent.click(screen.getByRole('button', { name: 'Elimina' }));
    fireEvent.click(screen.getByRole('button', { name: 'Elimina definitivamente' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Il raggruppamento ha relazioni, documenti o scadenze: archivialo');
  });

  it('has its own documents and deadlines', async () => {
    renderScheda();
    expect(await screen.findByText(/Pannello documenti RAGGRUPPAMENTO 2$/)).toBeInTheDocument();
    expect(screen.getByText('Scadenze immobili RAGGRUPPAMENTO 2')).toBeInTheDocument();
  });

  it('cannot be deleted when it has a history, and says why', async () => {
    raggruppamentiAPI.getById.mockResolvedValue({ data: { ...dettaglio, cancellabile: false } });
    renderScheda();
    const elimina = await screen.findByRole('button', { name: 'Elimina' });
    expect(elimina).toBeDisabled();
    expect(elimina).toHaveAccessibleDescription('Ha relazioni, documenti o scadenze: si può solo archiviare');
  });

  it('checks again whether it can be deleted after a document changes', async () => {
    raggruppamentiAPI.getById.mockResolvedValueOnce({ data: { ...dettaglio, cancellabile: false } })
      .mockResolvedValue({ data: { ...dettaglio, cancellabile: true } });
    renderScheda();
    expect(await screen.findByRole('button', { name: 'Elimina' })).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: 'documento cambiato' }));
    await waitFor(() => expect(screen.getByRole('button', { name: 'Elimina' })).toBeEnabled());
    expect(screen.queryByText(/si può solo archiviare/)).not.toBeInTheDocument();
  });

  it('the path stops at the parent', async () => {
    renderScheda();
    const percorso = await screen.findByRole('navigation', { name: 'Percorso del raggruppamento' });
    expect(percorso).toHaveTextContent(/^Complesso Forlì$/);
  });

  it('a root ramo says it is at the top level', async () => {
    raggruppamentiAPI.getById.mockResolvedValue({ data: { ...dettaglio, padre_id: null, percorso: [dettaglio.percorso[1]] } });
    renderScheda();
    const percorso = await screen.findByRole('navigation', { name: 'Percorso del raggruppamento' });
    expect(percorso).toHaveTextContent('Livello più alto');
  });

  it('never shows one ramo while acting on another', async () => {
    let rispondi;
    raggruppamentiAPI.getById.mockImplementation((id) => (id === 2
      ? Promise.resolve({ data: dettaglio }) : new Promise((ok) => { rispondi = ok; })));
    renderScheda();
    fireEvent.click(await screen.findByRole('link', { name: 'Cantine' }));
    await waitFor(() => expect(raggruppamentiAPI.getById).toHaveBeenCalledWith(3));
    expect(screen.queryByRole('heading', { name: 'Edificio A', level: 2 })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Elimina' })).not.toBeInTheDocument();
    rispondi({ data: { ...dettaglio, id: 3, nome: 'Cantine', figli: [], beni: [] } });
    expect(await screen.findByRole('heading', { name: 'Cantine', level: 2 })).toBeInTheDocument();
  });

  it('shows the warnings of a fondo', async () => {
    raggruppamentiAPI.getById.mockResolvedValue({ data: { ...dettaglio, tipo: 'FONDO', avvisi: ['FO-001: non risulta fabbricato rurale'] } });
    renderScheda();
    expect(await screen.findByRole('status')).toHaveTextContent('FO-001: non risulta fabbricato rurale');
  });

  it('has no warning box without warnings', async () => {
    raggruppamentiAPI.getById.mockResolvedValue({ data: { ...dettaglio, avvisi: [] } });
    renderScheda();
    await screen.findByRole('heading', { name: 'Edificio A', level: 2 });
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
  });

  it('applica un diritto a tutti i beni dal raggruppamento con contenuto', async () => {
    renderScheda();
    await screen.findByRole('heading', { name: 'Edificio A', level: 2 });
    fireEvent.click(screen.getByRole('button', { name: 'Applica un diritto a tutti i beni' }));
    expect(screen.getByText('Applica a 2 Edificio A')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Fatto' }));
    await waitFor(() => expect(raggruppamentiAPI.getById).toHaveBeenCalledTimes(2));
    expect(screen.queryByText('Applica a 2 Edificio A')).not.toBeInTheDocument();
  });

  it('niente "applica a tutti" su un raggruppamento vuoto', async () => {
    raggruppamentiAPI.getById.mockResolvedValue({ data: { ...dettaglio, figli: [], beni: [] } });
    renderScheda();
    await screen.findByRole('heading', { name: 'Edificio A', level: 2 });
    expect(screen.queryByRole('button', { name: 'Applica un diritto a tutti i beni' })).not.toBeInTheDocument();
  });
});
