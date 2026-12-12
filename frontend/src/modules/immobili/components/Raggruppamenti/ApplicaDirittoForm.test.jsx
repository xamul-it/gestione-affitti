import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import ApplicaDirittoForm from './ApplicaDirittoForm';
import { raggruppamentiAPI } from '../../services/immobiliAPI';
import { relazioniAPI } from '../../../../services/relazioniAPI';
import { subscribeToToasts } from '../../../../core/hooks/useToast';

vi.mock('../../services/immobiliAPI', () => ({
  raggruppamentiAPI: { anteprimaApplica: vi.fn(), applica: vi.fn() },
}));
vi.mock('../../../../services/relazioniAPI', () => ({ relazioniAPI: { getTipi: vi.fn() } }));
vi.mock('../../../anagrafica_italiana/components/SoggettiAnagrafici/SoggettoPicker', () => ({
  default: ({ label, onSelect }) => (
    <button type="button" onClick={() => onSelect({ id: 7, nome: 'Mario', cognome: 'Rossi' })}>{label}: scegli</button>
  ),
}));

const TIPI = [
  { codice: 'proprieta', nome: 'Proprietà', ammette_quota: true },
  { codice: 'uso', nome: 'Uso', ammette_quota: false },
];
const ESITI = [
  { bene_id: 1, codice: 'U-1', tipo_bene: 'UNITA', percorso: 'Fondo', crea: true, motivo: null },
  { bene_id: 2, codice: 'T-1', tipo_bene: 'TERRENO', percorso: 'Fondo › Campi', crea: true, motivo: null },
  { bene_id: 3, codice: 'U-2', tipo_bene: 'UNITA', percorso: 'Fondo', crea: false, motivo: 'Bene non attivo' },
];

const apri = (onClose = vi.fn()) => {
  render(<ApplicaDirittoForm ramoId={4} nomeRamo="Fondo" onClose={onClose} />);
  return onClose;
};

const compila = async () => {
  fireEvent.click(await screen.findByRole('button', { name: /Anagrafica: scegli/ }));
  await screen.findByRole('option', { name: 'Proprietà' });
  fireEvent.change(screen.getByLabelText(/Quota/), { target: { value: '1/2' } });
  fireEvent.change(screen.getByLabelText('Dal'), { target: { value: '2024-01-01' } });
};

describe('ApplicaDirittoForm', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    relazioniAPI.getTipi.mockResolvedValue({ data: TIPI });
    raggruppamentiAPI.anteprimaApplica.mockResolvedValue({ data: { esiti: ESITI } });
    raggruppamentiAPI.applica.mockResolvedValue({ data: { creati: 2, saltati: [ESITI[2]], avvisi: ['U-1: quote oltre'] } });
  });

  it('mostra anteprima con creati e saltati e motivi', async () => {
    apri();
    await compila();
    fireEvent.click(screen.getByRole('button', { name: 'Mostra i beni' }));
    await waitFor(() => expect(raggruppamentiAPI.anteprimaApplica).toHaveBeenCalledWith(4, {
      soggetto_id: 7, tipo: 'proprieta', quota: '1/2', data_inizio: '2024-01-01', data_fine: null, note: null,
    }));
    const tabella = await screen.findByRole('table');
    expect(within(tabella).getByText('U-1')).toBeInTheDocument();
    expect(within(tabella).getByText('Si salta: Bene non attivo')).toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('2 beni ricevono il diritto, 1 si salta');
    const scorrimento = screen.getByRole('region', { name: 'Beni del raggruppamento' });
    expect(scorrimento).toHaveAttribute('tabindex', '0');
    expect(relazioniAPI.getTipi).toHaveBeenCalledWith('IMMOBILE', 'diritti_reali');
  });

  it('conferma invia beni_attesi e chiude', async () => {
    const messaggi = [];
    const stop = subscribeToToasts((t) => { messaggi.push(t); });
    const onClose = apri();
    await compila();
    fireEvent.click(screen.getByRole('button', { name: 'Mostra i beni' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Crea 2 diritti' }));
    await waitFor(() => expect(raggruppamentiAPI.applica).toHaveBeenCalledWith(4, expect.objectContaining({
      soggetto_id: 7, tipo: 'proprieta', quota: '1/2', beni_attesi: [1, 2],
    })));
    await waitFor(() => expect(onClose).toHaveBeenCalledWith(true));
    expect(messaggi.some((t) => t.type === 'success' && t.message === 'Creati 2 diritti, saltato 1 bene')).toBe(true);
    expect(messaggi.some((t) => t.type === 'warning' && t.message === 'U-1: quote oltre')).toBe(true);
    stop();
  });

  it('modificare un campo annulla l\'anteprima', async () => {
    apri();
    await compila();
    fireEvent.click(screen.getByRole('button', { name: 'Mostra i beni' }));
    await screen.findByRole('table');
    fireEvent.change(screen.getByLabelText(/Quota/), { target: { value: '1/3' } });
    expect(screen.queryByRole('table')).not.toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('Anteprima annullata: premi Mostra i beni');
    expect(screen.queryByRole('button', { name: /Crea/ })).not.toBeInTheDocument();
  });

  it('nessun bene da creare: niente pulsante di conferma', async () => {
    raggruppamentiAPI.anteprimaApplica.mockResolvedValue({ data: { esiti: [ESITI[2]] } });
    apri();
    await compila();
    fireEvent.click(screen.getByRole('button', { name: 'Mostra i beni' }));
    expect(await screen.findByText('Nessun bene a cui applicare il diritto')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Crea/ })).not.toBeInTheDocument();
  });

  it('su 409 rifà l\'anteprima', async () => {
    raggruppamentiAPI.applica.mockRejectedValueOnce({ response: { status: 409, data: {
      detail: "I beni del raggruppamento sono cambiati: rifai l'anteprima" } } });
    raggruppamentiAPI.anteprimaApplica.mockResolvedValueOnce({ data: { esiti: ESITI } })
      .mockResolvedValueOnce({ data: { esiti: [ESITI[0], ESITI[2]] } });
    const onClose = apri();
    await compila();
    fireEvent.click(screen.getByRole('button', { name: 'Mostra i beni' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Crea 2 diritti' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('rifai l\'anteprima');
    expect(await screen.findByRole('button', { name: 'Crea 1 diritto' })).toBeInTheDocument();
    expect(raggruppamentiAPI.anteprimaApplica).toHaveBeenCalledTimes(2);
    expect(onClose).not.toHaveBeenCalled();
  });

  it('senza anagrafica non chiede l\'anteprima', async () => {
    apri();
    await screen.findByRole('option', { name: 'Proprietà' });
    fireEvent.click(screen.getByRole('button', { name: 'Mostra i beni' }));
    expect(screen.getByText('Scegli l\'anagrafica')).toBeInTheDocument();
    expect(raggruppamentiAPI.anteprimaApplica).not.toHaveBeenCalled();
  });

  it('senza tipi caricati non si chiede l\'anteprima', async () => {
    relazioniAPI.getTipi.mockReturnValue(new Promise(() => {}));
    apri();
    expect(screen.getByRole('option', { name: 'Caricamento…' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Mostra i beni' })).toBeDisabled();
  });
});
