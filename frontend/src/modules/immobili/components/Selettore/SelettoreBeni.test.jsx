import { describe, it, expect, vi, beforeEach } from 'vitest';
import { useState } from 'react';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import SelettoreBeni from './SelettoreBeni';
import { beniAPI } from '../../services/immobiliAPI';

vi.mock('../../services/immobiliAPI', () => ({ beniAPI: { cerca: vi.fn() } }));

const bene = (id, codice) => ({
  genere: 'BENE', id, tipo_bene: 'UNITA', tipo_raggruppamento: null, codice,
  etichetta: `${codice} · Via Roma`, percorso: 'Edificio A',
});
const ramo = (id, nome, percorso = nome) => ({
  genere: 'RAGGRUPPAMENTO', id, tipo_bene: null, tipo_raggruppamento: 'EDIFICIO', codice: null,
  etichetta: nome, percorso,
});
const pagina = (voci, altri = false) => ({ data: { voci, totale: voci.length, altri } });

function Prova({ onChange = () => {}, ...props }) {
  const [valore, setValore] = useState(null);
  return (
    <SelettoreBeni id="sel" label="Bene" valore={valore}
      onChange={(v) => { setValore(v); onChange(v); }} {...props} />
  );
}

const cerca = (testo) => fireEvent.change(screen.getByLabelText('Bene'), { target: { value: testo } });

describe('SelettoreBeni', () => {
  beforeEach(() => { vi.clearAllMocks(); });

  it('mostra i risultati dopo la ricerca e sceglie una voce', async () => {
    beniAPI.cerca.mockResolvedValue(pagina([bene(1, 'U-1'), ramo(2, 'Edificio B')]));
    const onChange = vi.fn();
    render(<Prova cosa="tutti" onChange={onChange} />);
    cerca('u-1');
    const voce = await screen.findByRole('button', { name: /U-1 · Via Roma/ });
    expect(beniAPI.cerca).toHaveBeenCalledWith({ q: 'u-1', cosa: 'tutti', tipoBene: undefined, escludiRamo: undefined, offset: 0, limit: 25 });
    expect(screen.getByRole('button', { name: /Edificio B.*Edificio/ })).toBeInTheDocument();
    fireEvent.click(voce);
    expect(screen.getByRole('status')).toHaveTextContent('2 risultati');
    expect(onChange).toHaveBeenCalledWith(bene(1, 'U-1'));
    expect(screen.getByText('Scelto:')).toHaveTextContent('Scelto: U-1 · Via Roma');
    expect(screen.getByRole('button', { name: /U-1 · Via Roma/ })).toHaveAttribute('aria-pressed', 'true');
  });

  it('carica altri risultati in coda', async () => {
    const prima = Array.from({ length: 25 }, (_, i) => bene(i + 1, `P-${i + 1}`));
    beniAPI.cerca.mockResolvedValueOnce(pagina(prima, true)).mockResolvedValueOnce(pagina([bene(99, 'P-99')]));
    render(<Prova cosa="beni" />);
    cerca('p-');
    fireEvent.click(await screen.findByRole('button', { name: 'Altri risultati' }));
    const nuova = await screen.findByRole('button', { name: /P-99/ });
    await waitFor(() => expect(nuova).toHaveFocus());
    expect(beniAPI.cerca).toHaveBeenLastCalledWith(expect.objectContaining({ q: 'p-', offset: 25 }));
    expect(screen.getByRole('button', { name: /P-1 · Via Roma/ })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Altri risultati' })).not.toBeInTheDocument();
  });

  it('voceVuota sceglie null', async () => {
    beniAPI.cerca.mockResolvedValue(pagina([ramo(2, 'Edificio B')]));
    const onChange = vi.fn();
    render(<Prova cosa="rami" voceVuota="Nessun raggruppamento" onChange={onChange} />);
    fireEvent.click(await screen.findByRole('button', { name: /Edificio B/ }));
    fireEvent.click(screen.getByRole('button', { name: 'Nessun raggruppamento' }));
    expect(onChange).toHaveBeenLastCalledWith(null);
    expect(screen.getByRole('button', { name: 'Nessun raggruppamento' })).toHaveAttribute('aria-pressed', 'true');
  });

  it('con cosa=rami carica la prima pagina senza testo', async () => {
    beniAPI.cerca.mockResolvedValue(pagina([ramo(2, 'Edificio B', 'Complesso › Edificio B')]));
    render(<Prova cosa="rami" escludiRamo={7} />);
    expect(await screen.findByRole('button', { name: /Complesso › Edificio B/ })).toBeInTheDocument();
    expect(beniAPI.cerca).toHaveBeenCalledWith({ q: '', cosa: 'rami', tipoBene: undefined, escludiRamo: 7, offset: 0, limit: 25 });
  });

  it('mostra i suggeriti a ricerca vuota', async () => {
    render(<Prova cosa="beni" suggeriti={[bene(4, 'SUG-1')]} />);
    expect(screen.getByRole('button', { name: /SUG-1/ })).toBeInTheDocument();
    expect(beniAPI.cerca).not.toHaveBeenCalled();
  });

  it('escludiBeneId toglie il bene dai risultati', async () => {
    beniAPI.cerca.mockResolvedValue(pagina([bene(5, 'SE-STESSO'), bene(6, 'ALTRO')]));
    render(<Prova cosa="beni" escludiBeneId={5} />);
    cerca('x');
    expect(await screen.findByRole('button', { name: /ALTRO/ })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /SE-STESSO/ })).not.toBeInTheDocument();
  });

  it('nessun risultato ed errore', async () => {
    beniAPI.cerca.mockResolvedValueOnce(pagina([])).mockRejectedValueOnce({ response: { data: { detail: 'Permessi insufficienti' } } });
    render(<Prova cosa="beni" />);
    cerca('zzz');
    expect(screen.getByRole('status')).toHaveTextContent('Ricerca in corso…');
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('Nessun risultato'));
    cerca('yyy');
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('Permessi insufficienti'));
  });

  it('una pagina arrivata dopo un cambio di ricerca non si accoda', async () => {
    const prima = Array.from({ length: 25 }, (_, i) => bene(i + 1, `P-${i + 1}`));
    let rispondi;
    beniAPI.cerca
      .mockResolvedValueOnce(pagina(prima, true))
      .mockReturnValueOnce(new Promise((r) => { rispondi = r; }))
      .mockResolvedValueOnce(pagina([bene(50, 'NUOVA')]));
    render(<Prova cosa="beni" />);
    cerca('p-');
    fireEvent.click(await screen.findByRole('button', { name: 'Altri risultati' }));
    cerca('nuova');
    expect(await screen.findByRole('button', { name: /NUOVA/ })).toBeInTheDocument();
    rispondi(pagina([bene(99, 'VECCHIA-99')]));
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.queryByRole('button', { name: /VECCHIA-99/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });
});
