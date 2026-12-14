import { describe, it, expect, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import SezioneBene from './SezioneBene';
import { partiteAPI } from '../services/contabilitaAPI';

vi.mock('../../../contexts/AuthContext', () => ({ useAuth: () => ({ hasPermission: () => true }) }));
vi.mock('../services/contabilitaAPI', () => ({
  partiteAPI: { list: vi.fn() },
  contiAPI: { list: vi.fn() },
  movimentiAPI: { registra: vi.fn() },
}));

describe('SezioneBene', () => {
  it('SezioneBene non mostra nulla se il modulo non è attivo (403)', async () => {
    partiteAPI.list.mockRejectedValue({ response: { status: 403 } });
    const { container } = render(<MemoryRouter><SezioneBene immobileId={4} /></MemoryRouter>);
    await waitFor(() => expect(partiteAPI.list).toHaveBeenCalledWith({ bene_id: 4, limit: 500 }));
    expect(container).toBeEmptyDOMElement();
  });

  it('mostra le partite del bene per anno', async () => {
    partiteAPI.list.mockResolvedValue({ data: { voci: [
      { id: 1, descrizione: 'IMU 2026 SALDO', direzione: 'USCITA', importo: '800.00', residuo: '800.00',
        stato: 'APERTA', data_scadenza: '2026-12-16', competenza_dal: null, in_ritardo: false, quote: [] },
      { id: 2, descrizione: 'IMU 2025 SALDO', direzione: 'USCITA', importo: '780.00', residuo: '0.00',
        stato: 'PAGATA', data_scadenza: '2025-12-16', competenza_dal: null, in_ritardo: false, quote: [] },
    ], totale: 2, totali: {} } });
    render(<MemoryRouter><SezioneBene immobileId={4} /></MemoryRouter>);
    expect(await screen.findByRole('heading', { name: 'Entrate e uscite' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: '2026' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: '2025' })).toBeInTheDocument();
  });

  it('un errore diverso da 403 si vede, con Riprova', async () => {
    partiteAPI.list.mockRejectedValue({ response: { status: 500 } });
    render(<MemoryRouter><SezioneBene immobileId={4} /></MemoryRouter>);
    expect(await screen.findByRole('alert')).toHaveTextContent('Riprova');
  });
});
