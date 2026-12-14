import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import RegistraMovimentoDialog from './RegistraMovimentoDialog';
import { contiAPI, movimentiAPI } from '../services/contabilitaAPI';

vi.mock('../services/contabilitaAPI', () => ({
  contiAPI: { list: vi.fn() },
  movimentiAPI: { registra: vi.fn() },
}));

const PARTITE = [
  { id: 1, descrizione: 'Canone', direzione: 'ENTRATA', residuo: '500.00' },
  { id: 2, descrizione: 'Spese', direzione: 'ENTRATA', residuo: '80.00' },
];

describe('RegistraMovimentoDialog', () => {
  it('RegistraMovimentoDialog propone i residui e invia gli abbinamenti', async () => {
    contiAPI.list.mockResolvedValue({ data: [{ id: 9, nome: 'Conto BPER', attivo: true }] });
    movimentiAPI.registra.mockResolvedValue({ data: { id: 3 } });
    const onSalvato = vi.fn();
    render(<RegistraMovimentoDialog partite={PARTITE} onSalvato={onSalvato} onClose={() => {}} />);
    expect(await screen.findByRole('option', { name: 'Conto BPER' })).toBeInTheDocument();
    expect(screen.getByLabelText('Importo del movimento')).toHaveValue(580);
    fireEvent.change(screen.getByLabelText('Importo per Spese'), { target: { value: '50' } });
    expect(screen.getByLabelText('Importo del movimento')).toHaveValue(550);
    fireEvent.click(screen.getByRole('button', { name: 'Registra incasso' }));
    await waitFor(() => expect(onSalvato).toHaveBeenCalled());
    const body = movimentiAPI.registra.mock.calls[0][0];
    expect(body.conto_id).toBe(9);
    expect(body.importo).toBe('550.00');
    expect(body.data).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    expect(body.abbinamenti).toEqual([{ partita_id: 1, importo: '500.00' }, { partita_id: 2, importo: '50.00' }]);
  });

  it('mostra l\'errore del backend nel dialogo', async () => {
    contiAPI.list.mockResolvedValue({ data: [{ id: 9, nome: 'Conto BPER', attivo: true }] });
    movimentiAPI.registra.mockRejectedValue({ response: { data: { detail: 'L\'importo supera quanto resta' } } });
    render(<RegistraMovimentoDialog partite={PARTITE} onSalvato={() => {}} onClose={() => {}} />);
    await screen.findByRole('option', { name: 'Conto BPER' });
    fireEvent.click(screen.getByRole('button', { name: 'Registra incasso' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('L\'importo supera quanto resta');
  });

  it('non propone il conto tecnico e avvisa del non abbinato', async () => {
    contiAPI.list.mockResolvedValue({ data: [{ id: 9, nome: 'Conto BPER', attivo: true, tecnico: false },
      { id: 1, nome: 'Pagamenti registrati prima della contabilità', attivo: true, tecnico: true }] });
    render(<RegistraMovimentoDialog partite={PARTITE} onSalvato={() => {}} onClose={() => {}} />);
    await screen.findByRole('option', { name: 'Conto BPER' });
    expect(screen.queryByRole('option', { name: /prima della contabilità/ })).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Importo del movimento'), { target: { value: '600' } });
    expect(screen.getByText(/20,00\s€ non abbinati a nessuna partita/)).toBeInTheDocument();
  });
});
