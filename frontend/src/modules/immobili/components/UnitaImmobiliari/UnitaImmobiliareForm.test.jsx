import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import UnitaImmobiliareForm from './UnitaImmobiliareForm';
import { unitaImmobiliariAPI } from '../../services/immobiliAPI';

vi.mock('../../services/immobiliAPI', () => ({
  unitaImmobiliariAPI: { create: vi.fn(), update: vi.fn() },
  categorieCatastaliAPI: { getAll: () => Promise.resolve({ data: [{ id: 3, codice: 'A/3', nome: 'Economica' }] }) },
}));
vi.mock('../SpeseRicorrenti/SpeseRicorrentiSection', () => ({ default: () => null }));

describe('UnitaImmobiliareForm', () => {
  beforeEach(() => { vi.clearAllMocks(); unitaImmobiliariAPI.update.mockResolvedValue({}); });

  it('il form non mostra la classe energetica (viene dall\'APE)', () => {
    const { container } = render(
      <MemoryRouter><UnitaImmobiliareForm onClose={() => {}} onSave={() => {}} /></MemoryRouter>,
    );
    expect(screen.getByText(/Rendita Catastale/i)).toBeInTheDocument();
    expect(container.querySelector('[name="classe_energetica"]')).toBeNull();
  });

  const unita = { id: 5, codice: 'FO-1', tipo: 'Casa', categoria_catastale_id: 3, indirizzo: 'Via A', citta: 'Forlì', ruralita: null };
  const apri = (ruralita) => render(
    <MemoryRouter><UnitaImmobiliareForm unitaImmobiliare={{ ...unita, ruralita }} onClose={() => {}} /></MemoryRouter>,
  );

  it('registra l\'annotazione di ruralità', async () => {
    apri(null);
    const campo = screen.getByLabelText('Annotazione di ruralità in catasto');
    expect(Array.from(campo.options).map((o) => o.textContent)).toEqual(['—', 'Abitativa', 'Strumentale']);
    expect(campo).toHaveAccessibleDescription('Le unità in D/10 sono rurali senza annotazione.');
    expect(campo).toHaveValue('');
    await screen.findByRole('option', { name: 'A/3 - Economica' });
    fireEvent.change(campo, { target: { value: 'STRUMENTALE' } });
    fireEvent.click(screen.getByRole('button', { name: 'Salva' }));
    await waitFor(() => expect(unitaImmobiliariAPI.update).toHaveBeenCalledWith(5, expect.objectContaining({ ruralita: 'STRUMENTALE' })));
  });

  it('toglie l\'annotazione', async () => {
    apri('ABITATIVA');
    await screen.findByRole('option', { name: 'A/3 - Economica' });
    fireEvent.change(screen.getByLabelText('Annotazione di ruralità in catasto'), { target: { value: '' } });
    fireEvent.click(screen.getByRole('button', { name: 'Salva' }));
    await waitFor(() => expect(unitaImmobiliariAPI.update).toHaveBeenCalledWith(5, expect.objectContaining({ ruralita: null })));
  });
});
