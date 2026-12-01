import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import RaggruppamentiAlbero from './RaggruppamentiAlbero';
import { raggruppamentiAPI } from '../../services/immobiliAPI';

vi.mock('../../services/immobiliAPI', () => ({
  raggruppamentiAPI: { getAll: vi.fn(), create: vi.fn() },
}));

const albero = [
  { id: 1, tipo: 'COMPLESSO', nome: 'Complesso Forlì', attivo: true, beni: [], figli: [
    { id: 2, tipo: 'EDIFICIO', nome: 'Edificio A', attivo: true, figli: [],
      beni: [{ id: 9, codice: 'FO-001', tipo_bene: 'UNITA', descrizione: null }] },
  ] },
];

const renderAlbero = () => render(<MemoryRouter><RaggruppamentiAlbero /></MemoryRouter>);

describe('RaggruppamentiAlbero', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    raggruppamentiAPI.getAll.mockResolvedValue({ data: albero });
    raggruppamentiAPI.create.mockResolvedValue({ data: { id: 3 } });
  });

  afterEach(() => vi.restoreAllMocks());

  it('shows nested rami with their beni', async () => {
    renderAlbero();
    expect(await screen.findByRole('link', { name: 'Complesso Forlì' })).toHaveAttribute('href', '/raggruppamenti/1');
    expect(screen.getByRole('link', { name: 'Edificio A' })).toHaveAttribute('href', '/raggruppamenti/2');
    expect(screen.getByRole('link', { name: /FO-001/ })).toHaveAttribute('href', '/beni/9');
    expect(screen.getByText('Edificio')).toBeInTheDocument();
    expect(raggruppamentiAPI.getAll).toHaveBeenCalledWith({ vista: 'albero', includi_archiviati: false });
  });

  it('reloads with the archived rami', async () => {
    renderAlbero();
    await screen.findByText('Complesso Forlì');
    fireEvent.click(screen.getByLabelText('Mostra archiviati'));
    await waitFor(() => expect(raggruppamentiAPI.getAll).toHaveBeenLastCalledWith({ vista: 'albero', includi_archiviati: true }));
  });

  it('creates a root ramo', async () => {
    renderAlbero();
    await screen.findByText('Complesso Forlì');
    fireEvent.click(screen.getByRole('button', { name: /nuovo raggruppamento/i }));
    fireEvent.change(screen.getByLabelText(/^Nome/), { target: { value: 'Fondo Bertinoro' } });
    fireEvent.change(screen.getByLabelText('Tipo'), { target: { value: 'FONDO' } });
    fireEvent.click(screen.getByRole('button', { name: 'Salva' }));
    await waitFor(() => expect(raggruppamentiAPI.create).toHaveBeenCalledWith({
      tipo: 'FONDO', nome: 'Fondo Bertinoro', descrizione: null, note: null, padre_id: null,
    }));
  });

  it('shows an empty state', async () => {
    raggruppamentiAPI.getAll.mockResolvedValue({ data: [] });
    renderAlbero();
    expect(await screen.findByText('Nessun raggruppamento')).toBeInTheDocument();
  });

  it('collapses a ramo and remembers it', async () => {
    const { unmount } = renderAlbero();
    const comprimi = await screen.findByRole('button', { name: 'Contenuto di Complesso Forlì' });
    expect(comprimi).toHaveAttribute('aria-expanded', 'true');
    fireEvent.click(comprimi);
    expect(screen.queryByRole('link', { name: 'Edificio A' })).not.toBeInTheDocument();
    expect(JSON.parse(localStorage.getItem('immobili.raggruppamenti.chiusi'))).toEqual([1]);
    unmount();
    renderAlbero();
    const espandi = await screen.findByRole('button', { name: 'Contenuto di Complesso Forlì' });
    expect(espandi).toHaveAttribute('aria-expanded', 'false');
    fireEvent.click(espandi);
    expect(screen.getByRole('link', { name: 'Edificio A' })).toBeInTheDocument();
    expect(JSON.parse(localStorage.getItem('immobili.raggruppamenti.chiusi'))).toEqual([]);
  });

  it('a ramo with nothing inside has no toggle', async () => {
    raggruppamentiAPI.getAll.mockResolvedValue({ data: [
      { id: 5, tipo: 'ALTRO', nome: 'Vuoto', attivo: true, figli: [], beni: [] }] });
    renderAlbero();
    await screen.findByRole('link', { name: 'Vuoto' });
    expect(screen.queryByRole('button', { name: /Vuoto/ })).not.toBeInTheDocument();
  });

  it('works without storage, all open', async () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('bloccato'); });
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('bloccato'); });
    renderAlbero();
    fireEvent.click(await screen.findByRole('button', { name: 'Contenuto di Complesso Forlì' }));
    expect(screen.queryByRole('link', { name: 'Edificio A' })).not.toBeInTheDocument();
  });

  it('a corrupt stored value is ignored', async () => {
    localStorage.setItem('immobili.raggruppamenti.chiusi', '{"a":1}');
    renderAlbero();
    expect(await screen.findByRole('link', { name: 'Edificio A' })).toBeInTheDocument();
  });

  it('says it is updating while the archived rami load', async () => {
    renderAlbero();
    await screen.findByText('Complesso Forlì');
    let rispondi;
    raggruppamentiAPI.getAll.mockReturnValue(new Promise((ok) => { rispondi = ok; }));
    const casella = screen.getByLabelText('Mostra archiviati');
    fireEvent.click(casella);
    expect(await screen.findByText('Aggiornamento…')).toHaveAttribute('aria-live', 'polite');
    expect(casella).toBeEnabled(); // disabling it would drop the keyboard focus
    rispondi({ data: albero });
    await waitFor(() => expect(screen.queryByText('Aggiornamento…')).not.toBeInTheDocument());
  });

  it('a late answer to an older request does not replace the current tree', async () => {
    renderAlbero();
    await screen.findByText('Complesso Forlì');
    const risposte = [];
    raggruppamentiAPI.getAll.mockImplementation(() => new Promise((ok) => { risposte.push(ok); }));
    const casella = screen.getByLabelText('Mostra archiviati');
    fireEvent.click(casella); // with archived
    fireEvent.click(casella); // and back
    const ramo = (nome) => ({ data: [{ id: 7, tipo: 'ALTRO', nome, attivo: true, figli: [], beni: [] }] });
    risposte[1](ramo('Attuale'));
    await screen.findByText('Attuale');
    risposte[0](ramo('Vecchio'));
    await new Promise((ok) => { setTimeout(ok, 20); });
    expect(screen.getByText('Attuale')).toBeInTheDocument();
    expect(screen.queryByText('Vecchio')).not.toBeInTheDocument();
  });
});
