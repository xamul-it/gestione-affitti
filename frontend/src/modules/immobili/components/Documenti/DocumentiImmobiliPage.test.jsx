import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import DocumentiImmobiliPage from './DocumentiImmobiliPage';
import { documentiAPI } from '../../../../services/documentiAPI';

vi.mock('../../services/immobiliAPI', () => ({
  unitaImmobiliariAPI: { getAll: vi.fn(() => Promise.resolve({ data: [] })) },
  caricamentoDocumentiAPI: { analizza: vi.fn(), stato: vi.fn(), rianalizza: vi.fn(), conferma: vi.fn() },
}));
vi.mock('../../../../services/documentiAPI', () => ({
  documentiAPI: { getTipi: vi.fn(), list: vi.fn(), download: vi.fn(), view: vi.fn() },
}));

const tipi = [
  { codice: 'APE', nome: 'Attestato di prestazione energetica', categoria: 'immobiliare', promemoria_giorni: [90, 30] },
  { codice: 'VISURA_CATASTALE', nome: 'Visura catastale', categoria: 'immobiliare' },
];

function renderAt(url) {
  return render(<MemoryRouter initialEntries={[url]}><DocumentiImmobiliPage /></MemoryRouter>);
}

describe('DocumentiImmobiliPage', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    documentiAPI.getTipi.mockImplementation((et) => Promise.resolve({ data: et === 'RAGGRUPPAMENTO'
      ? [{ codice: 'LIBRETTO_IMPIANTO', nome: 'Libretto impianto' }, tipi[0]] : tipi }));
    documentiAPI.list.mockImplementation(({ entity_type }) => Promise.resolve({ data: entity_type === 'RAGGRUPPAMENTO' ? [
      { id: 8, entity_type: 'RAGGRUPPAMENTO', entity_id: 2, entity_label: 'Corte Nord (Edificio)',
        tipo_codice: 'LIBRETTO_IMPIANTO', tipo_nome: 'Libretto impianto', stato: 'CORRENTE',
        data_riferimento: '2025-01-10', created_at: '2025-01-10T10:00:00', data_scadenza_effettiva: '2027-01-10', files: [] },
    ] : [
      { id: 4, entity_type: 'IMMOBILE', entity_id: 2, entity_label: 'MI-0002 · VIA ARCHIMEDE n. 73A, Milano',
        tipo_codice: 'APE', tipo_nome: 'Attestato di prestazione energetica', stato: 'CORRENTE',
        data_riferimento: '2024-03-15', data_scadenza_effettiva: '2034-03-15', files: [] },
    ]  }));
  });

  it('reads the type filter from the URL', async () => {
    renderAt('/immobili/documenti?tipo=APE');
    await waitFor(() => expect(documentiAPI.list).toHaveBeenCalledWith(
      expect.objectContaining({ entity_type: 'IMMOBILE', modulo: 'immobili', tipo_codice: 'APE', includi_sostituiti: false }),
    ));
    const link = await screen.findByRole('link', { name: /MI-0002/ });
    expect(link).toHaveAttribute('href', '/beni/2');
  });

  it('shows superseded documents on request', async () => {
    renderAt('/immobili/documenti');
    await screen.findByRole('link', { name: /MI-0002/ });
    fireEvent.click(screen.getByLabelText(/mostra anche i sostituiti/i));
    await waitFor(() => expect(documentiAPI.list).toHaveBeenLastCalledWith(
      expect.objectContaining({ includi_sostituiti: true }),
    ));
  });

  it('filters by expiry', async () => {
    renderAt('/immobili/documenti');
    await screen.findByRole('link', { name: /MI-0002/ });
    fireEvent.change(screen.getByLabelText('Scadenza'), { target: { value: '90' } });
    await waitFor(() => expect(documentiAPI.list).toHaveBeenLastCalledWith(
      expect.objectContaining({ scadenza_entro_giorni: 90 }),
    ));
  });

  it('lists the documents of the raggruppamenti too, newest first', async () => {
    renderAt('/immobili/documenti?scadenza=90');
    const ramo = await screen.findByRole('link', { name: 'Corte Nord (Edificio)' });
    expect(ramo).toHaveAttribute('href', '/raggruppamenti/2');
    expect(screen.getByRole('link', { name: /MI-0002/ })).toHaveAttribute('href', '/beni/2');
    expect(screen.getAllByRole('row').slice(1).map((r) => r.querySelector('a').textContent)).toEqual([
      'Corte Nord (Edificio)', 'MI-0002 · VIA ARCHIMEDE n. 73A, Milano']);
    expect(screen.getByRole('columnheader', { name: 'Bene o raggruppamento' })).toBeInTheDocument();
    ['IMMOBILE', 'RAGGRUPPAMENTO'].forEach((entity_type) => expect(documentiAPI.list).toHaveBeenCalledWith({
      entity_type, modulo: 'immobili', includi_sostituiti: false, limit: 500, scadenza_entro_giorni: 90,
    }));
  });

  it('offers the types of both, without duplicates, by name', async () => {
    renderAt('/immobili/documenti');
    await screen.findByRole('option', { name: 'Libretto impianto' });
    const opzioni = Array.from(screen.getByLabelText('Tipologia').querySelectorAll('option')).map((o) => o.textContent);
    expect(opzioni).toEqual(['Tutte', 'Attestato di prestazione energetica', 'Libretto impianto', 'Visura catastale']);
  });
});
