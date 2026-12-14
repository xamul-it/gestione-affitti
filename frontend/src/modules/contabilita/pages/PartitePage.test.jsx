import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import PartitePage from './PartitePage';
import { partiteAPI, contiAPI, vociAPI } from '../services/contabilitaAPI';

vi.mock('../services/contabilitaAPI', () => ({
  partiteAPI: { list: vi.fn(), accettaDifferenza: vi.fn(), riallinea: vi.fn() },
  contiAPI: { list: vi.fn() },
  vociAPI: { list: vi.fn() },
  movimentiAPI: { registra: vi.fn() },
}));
vi.mock('../../../core/hooks/useToast', () => ({ useToast: () => ({ success: vi.fn(), error: vi.fn() }) }));
vi.mock('../../../contexts/AuthContext', () => ({ useAuth: () => ({ hasPermission: () => true }) }));

const PARTITA = {
  id: 5, direzione: 'ENTRATA', voce_codice: 'CANONE_LOCAZIONE', descrizione: 'Canone gennaio', importo: '500.00',
  pagato: '300.00', residuo: '200.00', data_scadenza: '2026-01-05', stato: 'PARZIALE', in_ritardo: true,
  quote_da_completare: true, differenza_origine: '412.00', modulo: 'immobili', origine: 'MODULO',
  beni: [{ bene_id: 1, codice: 'U1', importo: '500.00' }], quote: [],
};

describe('PartitePage', () => {
  beforeEach(() => {
    partiteAPI.list.mockResolvedValue({ data: { voci: [PARTITA], totale: 1,
      totali: { entrate_aperte: '200.00', uscite_aperte: '0.00' } } });
    contiAPI.list.mockResolvedValue({ data: [] });
    vociAPI.list.mockResolvedValue({ data: [] });
  });

  it('PartitePage mostra in ritardo e totale', async () => {
    render(<MemoryRouter><PartitePage /></MemoryRouter>);
    const riga = (await screen.findByText('Canone gennaio')).closest('tr');
    expect(within(riga).getByText('In ritardo')).toBeInTheDocument();
    expect(within(riga).getByText('Quote da completare')).toBeInTheDocument();
    expect(within(riga).getByRole('button', { name: /accetta/i })).toBeInTheDocument();
    expect(screen.getByText(/^Da incassare:/)).toHaveTextContent('200,00');
    expect(screen.getByText('1 partita')).toBeInTheDocument();
  });

  it('segnala i dati diversi dal modulo e si accettano', async () => {
    partiteAPI.list.mockResolvedValue({ data: { voci: [{ ...PARTITA, differenza_origine: null, dati_origine_diversi: true }],
      totale: 1, totali: { entrate_aperte: '200.00', uscite_aperte: '0.00' } } });
    render(<MemoryRouter><PartitePage /></MemoryRouter>);
    expect(await screen.findByText(/Nel modulo di origine i dati sono cambiati/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Accetta i dati del modulo/ })).toBeInTheDocument();
  });
});
