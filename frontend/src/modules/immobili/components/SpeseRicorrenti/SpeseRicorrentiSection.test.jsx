import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import SpeseRicorrentiSection from './SpeseRicorrentiSection';
import { speseRicorrentiAPI } from '../../services/immobiliAPI';

vi.mock('../../services/immobiliAPI', () => ({
  speseRicorrentiAPI: { getAll: vi.fn(), segnaPagato: vi.fn(), delete: vi.fn() },
}));

const SPESA = {
  id: 1, tipo_spesa: 'IMU', periodo: '2026', rata: 'ACCONTO', responsabile: 'PROPRIETARIO',
  importo: '450.00', data_scadenza: '2026-06-16', pagato: false, data_pagamento: null,
};

describe('SpeseRicorrentiSection', () => {
  it('spesa ricorrente con pagamento gestito non mostra Segna pagato', async () => {
    speseRicorrentiAPI.getAll.mockResolvedValue({ data: [{ ...SPESA, pagamento_gestito_da: 'contabilita' }] });
    render(<SpeseRicorrentiSection unitaImmobiliareId={7} />);
    expect(await screen.findByText('Pagamento registrato in Contabilità')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /pagato/i })).not.toBeInTheDocument();
  });

  it('senza contabilità si segna pagato dal modulo', async () => {
    speseRicorrentiAPI.getAll.mockResolvedValue({ data: [{ ...SPESA, pagamento_gestito_da: null }] });
    render(<SpeseRicorrentiSection unitaImmobiliareId={7} />);
    expect(await screen.findByRole('button', { name: /pagato/i })).toBeInTheDocument();
    expect(screen.queryByText('Pagamento registrato in Contabilità')).not.toBeInTheDocument();
  });
});
