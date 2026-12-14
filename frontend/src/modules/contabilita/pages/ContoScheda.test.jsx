import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import ContoScheda from './ContoScheda';
import { contiAPI, movimentiAPI } from '../services/contabilitaAPI';

vi.mock('../services/contabilitaAPI', () => ({
  contiAPI: { get: vi.fn(), movimenti: vi.fn() },
  movimentiAPI: { delete: vi.fn() },
}));
vi.mock('../../../contexts/AuthContext', () => ({ useAuth: () => ({ hasPermission: () => true }) }));
vi.mock('../../../core/hooks/useToast', () => ({ useToast: () => ({ success: vi.fn(), error: vi.fn() }) }));

describe('ContoScheda', () => {
  it('chiede conferma con il dialogo prima di eliminare un movimento', async () => {
    contiAPI.get.mockResolvedValue({ data: { id: 3, nome: 'Conto BPER', saldo: '100.00', intestatari: [], tecnico: false } });
    contiAPI.movimenti.mockResolvedValue({ data: [{ id: 7, data: '2026-01-07', descrizione: 'Bonifico', importo: '100.00',
      non_abbinato: '0.00', abbinamenti: [] }] });
    movimentiAPI.delete.mockResolvedValue({});
    render(<MemoryRouter initialEntries={['/contabilita/conti/3']}>
      <Routes><Route path="/contabilita/conti/:id" element={<ContoScheda />} /></Routes></MemoryRouter>);
    fireEvent.click(await screen.findByRole('button', { name: /Elimina movimento Bonifico/ }));
    const dialogo = screen.getByRole('dialog');
    expect(movimentiAPI.delete).not.toHaveBeenCalled();
    fireEvent.click(within(dialogo).getByRole('button', { name: 'Elimina' }));
    await waitFor(() => expect(movimentiAPI.delete).toHaveBeenCalledWith(7));
    expect(screen.getByRole('columnheader', { name: 'Partite collegate' })).toBeInTheDocument();
  });
});
