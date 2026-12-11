import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import ImportVisuraModal from './ImportVisuraModal';
import { visuraImportAPI } from '../../services/immobiliAPI';

vi.mock('../../services/immobiliAPI', () => ({
  visuraImportAPI: { preview: vi.fn(), apply: vi.fn() },
}));

const proposta = {
  upload_token: 'a'.repeat(32),
  formato: 'SINTETICA',
  numero_visura: 'T234664/2025',
  data_visura: '2025-12-16',
  avvisi: [],
  soggetti: [
    {
      key: 's0', azione: 'crea', soggetto_id: null, persona_giuridica: false,
      nominativo: 'ZANDERIGHI Luigi', cognome: 'ZANDERIGHI', nome: 'Luigi',
      codice_fiscale: 'ZNDLMT73E17F205F', campi_da_completare: [], selezionato: true,
    },
  ],
  unita: [
    {
      key: 'u0', azione: 'crea', unita_id: null, foglio: '99', particella: '666', subalterno: '30',
      tipo: null, indirizzo: 'VIA EMILIA PONENTE n. 1', citta: 'Bologna', provincia: 'BO',
      piano: 'T', categoria: 'D/1', rendita_catastale: 100, note_catastali: '', modifiche: [],
      diritti: [{ soggetto_key: 's0', nominativo: 'ZANDERIGHI Luigi', tipo_diritto: 'PROPRIETARIO', quota_numeratore: 1, quota_denominatore: 1, note: "Proprieta' 1/1", azione: 'crea', selezionato: true }],
      avvisi: [], selezionato: true,
    },
    {
      key: 'u1', azione: 'invariato', unita_id: 7, foglio: '99', particella: '666', subalterno: '19',
      tipo: 'Appartamento', indirizzo: 'VIA EMILIA PONENTE n. 354', citta: 'Bologna', provincia: 'BO',
      piano: 'S1', categoria: 'A/3', rendita_catastale: 1316.97, note_catastali: '', modifiche: [],
      diritti: [], avvisi: [], selezionato: true,
    },
  ],
};

async function uploadAndAnalyze() {
  const file = new File(['%PDF'], 'visura.pdf', { type: 'application/pdf' });
  fireEvent.change(screen.getByLabelText(/file pdf/i), { target: { files: [file] } });
  fireEvent.click(screen.getByRole('button', { name: /analizza/i }));
}

describe('ImportVisuraModal', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('renders upload step with Visura catastale option', () => {
    render(<ImportVisuraModal onClose={() => {}} onImported={() => {}} />);
    expect(screen.getByRole('option', { name: 'Visura catastale' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /analizza/i })).toBeDisabled();
  });

  it('shows sections after preview', async () => {
    visuraImportAPI.preview.mockResolvedValue({ data: proposta });
    render(<ImportVisuraModal onClose={() => {}} onImported={() => {}} />);
    await uploadAndAnalyze();
    expect(await screen.findByText('Anagrafiche da aggiungere')).toBeInTheDocument();
    expect(screen.getByText('Immobili da aggiungere')).toBeInTheDocument();
    expect(screen.getByText(/Già presenti/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^importa$/i })).toBeDisabled();
  });

  it('enables import when tipo filled and sends deselections', async () => {
    visuraImportAPI.preview.mockResolvedValue({ data: proposta });
    visuraImportAPI.apply.mockResolvedValue({
      data: { soggetti_creati: 0, soggetti_aggiornati: 0, unita_create: [1], unita_aggiornate: [], diritti_creati: 0, documenti_allegati: 1 },
    });
    render(<ImportVisuraModal onClose={() => {}} onImported={() => {}} />);
    await uploadAndAnalyze();
    fireEvent.change(await screen.findByLabelText(/tipo immobile foglio 99 particella 666 sub 30/i), {
      target: { value: 'Appartamento' },
    });
    fireEvent.click(screen.getByLabelText(/seleziona ZANDERIGHI Luigi/i));
    const importa = screen.getByRole('button', { name: /^importa$/i });
    expect(importa).toBeEnabled();
    fireEvent.click(importa);
    await waitFor(() => expect(visuraImportAPI.apply).toHaveBeenCalled());
    const [token, sent] = visuraImportAPI.apply.mock.calls[0];
    expect(token).toBe('a'.repeat(32));
    expect(sent.unita[0].tipo).toBe('Appartamento');
    expect(sent.soggetti[0].selezionato).toBe(false);
    expect(await screen.findByText(/Import completato/i)).toBeInTheDocument();
  });

  it('shows backend error detail', async () => {
    visuraImportAPI.preview.mockRejectedValue({
      response: { data: { detail: 'Formato non supportato: carica una visura catastale sintetica o analitica' } },
    });
    render(<ImportVisuraModal onClose={() => {}} onImported={() => {}} />);
    await uploadAndAnalyze();
    expect(await screen.findByText(/Formato non supportato/)).toBeInTheDocument();
  });

  it('processes several files as a queue: next preview only after import', async () => {
    visuraImportAPI.preview.mockResolvedValue({ data: proposta });
    visuraImportAPI.apply.mockResolvedValue({
      data: { soggetti_creati: 1, soggetti_aggiornati: 0, unita_create: [1], unita_aggiornate: [], diritti_creati: 1, documenti_allegati: 1 },
    });
    render(<ImportVisuraModal onClose={() => {}} onImported={() => {}} />);
    const a = new File(['%PDF'], 'a.pdf', { type: 'application/pdf' });
    const b = new File(['%PDF-b'], 'b.pdf', { type: 'application/pdf' });
    fireEvent.change(screen.getByLabelText(/file pdf/i), { target: { files: [a, b] } });
    fireEvent.click(screen.getByRole('button', { name: /analizza 2 file/i }));

    expect(await screen.findByText('Visura 1 di 2')).toBeInTheDocument();
    expect(visuraImportAPI.preview).toHaveBeenCalledTimes(1);
    expect(visuraImportAPI.preview.mock.calls[0][0].name).toBe('a.pdf');

    fireEvent.change(screen.getByLabelText(/tipo immobile foglio 99 particella 666 sub 30/i), {
      target: { value: 'Box' },
    });
    fireEvent.click(screen.getByRole('button', { name: /^importa$/i }));

    expect(await screen.findByText('Visura 2 di 2')).toBeInTheDocument();
    expect(visuraImportAPI.preview).toHaveBeenCalledTimes(2);
    expect(visuraImportAPI.preview.mock.calls[1][0].name).toBe('b.pdf');
    expect(visuraImportAPI.apply).toHaveBeenCalledTimes(1);
  });

  it('suggests the types from the proposal, including those already in use', async () => {
    visuraImportAPI.preview.mockResolvedValue({ data: { ...proposta, tipi_suggeriti: ['Appartamento', 'Rudere'] } });
    const { container } = render(<ImportVisuraModal onClose={() => {}} onImported={() => {}} />);
    await uploadAndAnalyze();
    await screen.findByLabelText(/tipo immobile foglio 99 particella 666 sub 30/i);
    const opzioni = [...container.querySelectorAll('#visura-tipi option')].map((o) => o.value);
    expect(opzioni).toEqual(['Appartamento', 'Rudere']);
  });

  it('skips a visura and reports per-file outcome', async () => {
    visuraImportAPI.preview.mockResolvedValue({ data: proposta });
    const onImported = vi.fn();
    render(<ImportVisuraModal onClose={() => {}} onImported={onImported} />);
    await uploadAndAnalyze();
    fireEvent.click(await screen.findByRole('button', { name: /salta/i }));
    expect(await screen.findByText('Nessuna visura importata')).toBeInTheDocument();
    expect(screen.getByText('Saltata')).toBeInTheDocument();
    expect(visuraImportAPI.apply).not.toHaveBeenCalled();
    fireEvent.click(screen.getAllByRole('button', { name: /chiudi/i }).at(-1));
    expect(onImported).not.toHaveBeenCalled();
  });

  it('accepts dropped files and flags non-PDF files without analysing them', async () => {
    visuraImportAPI.preview.mockResolvedValue({ data: proposta });
    render(<ImportVisuraModal onClose={() => {}} onImported={() => {}} />);
    const pdf = new File(['%PDF'], 'visura.pdf', { type: 'application/pdf' });
    const txt = new File(['x'], 'note.txt', { type: 'text/plain' });
    fireEvent.drop(screen.getByText(/trascina qui/i).closest('.visura-dropzone'), {
      dataTransfer: { files: [pdf, txt] },
    });
    expect(screen.getByText('visura.pdf')).toBeInTheDocument();
    expect(screen.getByText('Non è un file PDF')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /^analizza$/i }));
    expect(await screen.findByText('Visura 1 di 2')).toBeInTheDocument();
    expect(visuraImportAPI.preview).toHaveBeenCalledTimes(1);
  });

  it('asks for confirmation before closing mid-review', async () => {
    visuraImportAPI.preview.mockResolvedValue({ data: proposta });
    const onClose = vi.fn();
    render(<ImportVisuraModal onClose={onClose} onImported={() => {}} />);
    await uploadAndAnalyze();
    await screen.findByText('Anagrafiche da aggiungere');
    fireEvent.click(screen.getAllByRole('button', { name: /chiudi/i })[0]);
    expect(screen.getByText("Interrompere l'importazione?")).toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: /interrompi/i }));
    expect(onClose).toHaveBeenCalled();
  });
});

describe('ImportVisuraModal with initial files', () => {
  it('puts the files received from the document upload in the queue', () => {
    const file = new File(['%PDF'], 'stefi.pdf', { type: 'application/pdf' });
    render(<ImportVisuraModal onClose={() => {}} onImported={() => {}} initialFiles={[file]} embedded />);
    expect(screen.getByText('stefi.pdf')).toBeInTheDocument();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });
});

// Invented people: rights closed or superseded by the age of the visura (plan 2026-12-01, 4c-1).
const unitaEsistente = (extra) => ({
  key: 'u0', azione: 'aggiorna', unita_id: 5, foglio: '7', particella: '77', subalterno: '3',
  tipo: 'Appartamento', indirizzo: 'VIA PROVA n. 1', citta: 'Roma', provincia: 'RM', piano: '1',
  categoria: 'A/2', rendita_catastale: 500, note_catastali: '', modifiche: [], diritti: [], chiusure: [],
  data_visura_piu_recente: null, avvisi: [], selezionato: true, ...extra,
});

const propostaDiritti = (unita, soggetti = []) => ({
  upload_token: 'b'.repeat(32), formato: 'ANALITICA', numero_visura: 'T000002/2025',
  data_visura: '2025-03-01', avvisi: [], soggetti, unita: [unita],
});

const chiusura = (extra) => ({
  relazione_id: 1, soggetto_id: 10, nominativo: 'ROSSI Mario', tipo: 'usufrutto', tipo_nome: 'Usufrutto',
  quota_numeratore: 1, quota_denominatore: 1, data_inizio: null, motivo: 'assente', soggetto_key: null,
  tipo_diritto: null, data_fine: '2024-01-15', origine_data: 'Atto del 15/01/2024 Pubblico ufficiale PROVA',
  selezionato: true, ...extra,
});

const nuovoDiritto = {
  soggetto_key: 's1', nominativo: 'BIANCHI Anna', tipo_diritto: 'PROPRIETARIO', quota_numeratore: 1,
  quota_denominatore: 1, note: "Proprieta' per 1/1", azione: 'crea', superato: false, data_fine: null, selezionato: true,
};

const esito = (extra) => ({
  data: {
    soggetti_creati: 0, soggetti_aggiornati: 0, unita_create: [], unita_aggiornate: [5], diritti_creati: 0,
    diritti_chiusi: 0, documenti_allegati: 1, ...extra,
  },
});

describe('ImportVisuraModal: rights to close', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('lists the rights to close with the date from the deed', async () => {
    visuraImportAPI.preview.mockResolvedValue({ data: propostaDiritti(unitaEsistente({ chiusure: [chiusura()] })) });
    render(<ImportVisuraModal onClose={() => {}} onImported={() => {}} />);
    await uploadAndAnalyze();
    expect(await screen.findByText('Diritti da chiudere')).toBeInTheDocument();
    expect(screen.getByLabelText('Chiudi ROSSI Mario: Usufrutto 1/1')).toBeChecked();
    expect(screen.getByLabelText('Data di fine ROSSI Mario: Usufrutto 1/1')).toHaveValue('2024-01-15');
    expect(screen.getByText(/Atto del 15\/01\/2024/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^importa$/i })).toBeEnabled();
  });

  it('needs an end date before importing a selected closure', async () => {
    visuraImportAPI.preview.mockResolvedValue({
      data: propostaDiritti(unitaEsistente({ chiusure: [chiusura({ data_fine: null, origine_data: null, selezionato: false })] })),
    });
    visuraImportAPI.apply.mockResolvedValue(esito({ diritti_chiusi: 1 }));
    render(<ImportVisuraModal onClose={() => {}} onImported={() => {}} />);
    await uploadAndAnalyze();
    fireEvent.click(await screen.findByLabelText('Chiudi ROSSI Mario: Usufrutto 1/1'));
    const importa = screen.getByRole('button', { name: /^importa$/i });
    expect(importa).toBeDisabled();
    expect(screen.getByText('Indica la data di fine dei diritti selezionati')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Data di fine ROSSI Mario: Usufrutto 1/1'), { target: { value: '2024-02-01' } });
    expect(importa).toBeEnabled();
    fireEvent.click(importa);
    await waitFor(() => expect(visuraImportAPI.apply).toHaveBeenCalled());
    const [, sent] = visuraImportAPI.apply.mock.calls[0];
    expect(sent.unita[0].chiusure[0]).toMatchObject({ selezionato: true, data_fine: '2024-02-01' });
    expect(await screen.findByText('Diritti chiusi: 1')).toBeInTheDocument();
  });

  it('a closure tied to a new right follows it', async () => {
    const legata = chiusura({
      nominativo: 'BIANCHI Anna', tipo: 'nuda_proprieta', tipo_nome: 'Nuda proprietà',
      soggetto_key: 's1', tipo_diritto: 'PROPRIETARIO',
    });
    visuraImportAPI.preview.mockResolvedValue({
      data: propostaDiritti(unitaEsistente({ diritti: [nuovoDiritto], chiusure: [legata] })),
    });
    render(<ImportVisuraModal onClose={() => {}} onImported={() => {}} />);
    await uploadAndAnalyze();
    const casella = await screen.findByLabelText('Chiudi BIANCHI Anna: Nuda proprietà 1/1');
    expect(casella).toBeDisabled();
    expect(screen.getByText(/insieme al nuovo diritto/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('checkbox', { name: /BIANCHI Anna: Proprietà 1\/1$/ }));
    expect(casella).not.toBeChecked();
  });

  it('a superseded right is deselected, needs an end date and brings its soggetto', async () => {
    const superato = {
      ...nuovoDiritto, soggetto_key: 's2', nominativo: 'ROSSI Mario', tipo_diritto: 'USUFRUTTUARIO',
      superato: true, selezionato: false,
    };
    const rossi = {
      key: 's2', azione: 'crea', soggetto_id: null, persona_giuridica: false, nominativo: 'ROSSI Mario',
      cognome: 'ROSSI', nome: 'Mario', codice_fiscale: 'RSSMRA50A01H501U', campi_da_completare: [], selezionato: false,
    };
    visuraImportAPI.preview.mockResolvedValue({
      data: propostaDiritti(unitaEsistente({ diritti: [superato], data_visura_piu_recente: '2025-12-16' }), [rossi]),
    });
    visuraImportAPI.apply.mockResolvedValue(esito({ diritti_creati: 1 }));
    render(<ImportVisuraModal onClose={() => {}} onImported={() => {}} />);
    await uploadAndAnalyze();
    expect(await screen.findByText(/Superato dalla visura del 16\/12\/2025/)).toBeInTheDocument();
    const casella = screen.getByRole('checkbox', { name: /ROSSI Mario: Usufrutto 1\/1/ });
    expect(casella).not.toBeChecked();
    fireEvent.click(casella);
    expect(screen.getByLabelText('Seleziona ROSSI Mario')).toBeChecked();
    const importa = screen.getByRole('button', { name: /^importa$/i });
    expect(importa).toBeDisabled();
    const data = screen.getByLabelText('Data di fine ROSSI Mario: Usufrutto 1/1');
    expect(data).toHaveAttribute('min', '2025-03-01');
    expect(data).toHaveAttribute('max', '2025-12-16');
    fireEvent.change(data, { target: { value: '2025-06-30' } });
    fireEvent.click(importa);
    await waitFor(() => expect(visuraImportAPI.apply).toHaveBeenCalled());
    const [, sent] = visuraImportAPI.apply.mock.calls[0];
    expect(sent.unita[0].diritti[0]).toMatchObject({ selezionato: true, data_fine: '2025-06-30' });
    expect(sent.soggetti[0].selezionato).toBe(true);
  });
});

const dirittoTerreno = (key, nominativo, tipo) => ({
  soggetto_key: key, nominativo, tipo_diritto: tipo, quota_numeratore: 1, quota_denominatore: 1,
  note: '', azione: 'crea', selezionato: true,
});

const terreno = (key, particella, gruppo, extra = {}) => ({
  key, azione: 'crea', terreno_id: null, comune: 'Carpi', provincia: 'MO', foglio: '7', particella,
  denominatore: null, subalterno: null, partita: null, gruppo,
  porzioni: [{ porzione: null, qualita: 'SEMINATIVO', classe: '3', superficie_mq: 10463, reddito_dominicale: '64.31', reddito_agrario: '54.04' }],
  superficie_mq: 10463, reddito_dominicale: '64.31', reddito_agrario: '54.04',
  modifiche: [], chiusure: [], avvisi: [], selezionato: true,
  diritti: gruppo === 0
    ? [dirittoTerreno('s0', 'VERDI Carlo', 'USUFRUTTUARIO'), dirittoTerreno('s1', 'VERDI Anna', 'NUDA_PROPRIETA')]
    : [dirittoTerreno('s2', 'SOCIETA ESEMPIO', 'USUFRUTTUARIO')],
  ...extra,
});

const propostaFondo = {
  ...proposta,
  soggetti: [],
  unita: [],
  terreni: [
    terreno('t0', '25', 0),
    terreno('t1', '24', 0),
    terreno('t2', '68', 1),
    terreno('t3', '21', 0, {
      azione: 'aggiorna', terreno_id: 9,
      modifiche: [{
        campo: 'porzioni', selezionato: true,
        attuale: [{ porzione: null, qualita: 'SEMINATIVO', superficie_mq: 9000 }],
        nuovo: [{ porzione: 'AA', qualita: 'BOSCO CEDUO', superficie_mq: 363 }, { porzione: 'AB', qualita: 'PASCOLO', superficie_mq: 63 }],
      }],
      diritti: [],
    }),
  ],
};

describe('ImportVisuraModal — terreni', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('lists new parcels by group of intestati, shown once per group', async () => {
    visuraImportAPI.preview.mockResolvedValue({ data: propostaFondo });
    render(<ImportVisuraModal onClose={() => {}} onImported={() => {}} />);
    await uploadAndAnalyze();
    expect(await screen.findByText('Terreni da aggiungere (3)')).toBeInTheDocument();
    expect(screen.getAllByText('VERDI Carlo: Usufrutto 1/1', { exact: false })).toHaveLength(1);
    expect(screen.getByText(/Carpi · foglio 7 particella 25/)).toBeInTheDocument();
    const riga = screen.getByLabelText('Seleziona terreno Carpi foglio 7 particella 25').closest('label');
    expect(riga).toHaveTextContent('SEMINATIVO 3 · 1 ha 4 a 63 ca · R.D. € 64,31 · R.A. € 54,04');
    expect(screen.getAllByTitle('Reddito dominicale').length).toBeGreaterThan(0);
    expect(screen.getByText('Terreni da aggiornare')).toBeInTheDocument();
    expect(screen.getByRole('group', { name: /Terreni con gli stessi intestatari \(1 di 2\) · Intestatari dei 2 terreni seguenti/ })).toBeInTheDocument();
    expect(screen.getByText(/AA BOSCO CEDUO 3 a 63 ca; AB PASCOLO/)).toBeInTheDocument();
  });

  it('"Seleziona tutti" toggles every new parcel and a group right applies to the group', async () => {
    visuraImportAPI.preview.mockResolvedValue({ data: propostaFondo });
    visuraImportAPI.apply.mockResolvedValue({ data: { unita_create: [], unita_aggiornate: [], terreni_creati: [1, 2], terreni_aggiornati: [3], soggetti_creati: 0, soggetti_aggiornati: 0, diritti_creati: 2, diritti_chiusi: 0, documenti_allegati: 3 } });
    render(<ImportVisuraModal onClose={() => {}} onImported={() => {}} />);
    await uploadAndAnalyze();
    fireEvent.click(await screen.findByRole('button', { name: 'Deseleziona tutti i terreni' }));
    expect(screen.getByLabelText('Seleziona terreno Carpi foglio 7 particella 25')).not.toBeChecked();
    fireEvent.click(screen.getByRole('button', { name: 'Seleziona tutti i terreni' }));
    fireEvent.click(screen.getByLabelText('Seleziona terreno Carpi foglio 7 particella 68'));
    fireEvent.click(screen.getByLabelText(/VERDI Anna: Nuda proprietà/));
    fireEvent.click(screen.getByRole('button', { name: 'Importa' }));
    await waitFor(() => expect(visuraImportAPI.apply).toHaveBeenCalled());
    const inviata = visuraImportAPI.apply.mock.calls[0][1];
    const per = Object.fromEntries(inviata.terreni.map((t) => [t.particella, t]));
    expect(per['68'].selezionato).toBe(false);
    expect(per['25'].diritti.find((d) => d.soggetto_key === 's1').selezionato).toBe(false);
    expect(per['24'].diritti.find((d) => d.soggetto_key === 's1').selezionato).toBe(false);
    expect(per['21'].modifiche[0].selezionato).toBe(true);
    expect(await screen.findByText('Terreni creati: 2')).toBeInTheDocument();
    expect(screen.getByText('Terreni aggiornati: 1')).toBeInTheDocument();
  });
  it('a rurality from the visura can be switched, on a new unit and on one on file', async () => {
    const conRuralita = {
      ...proposta,
      unita: [
        { ...proposta.unita[0], categoria: 'A/3', ruralita: 'ABITATIVA' },
        {
          ...proposta.unita[1], azione: 'aggiorna', ruralita: 'ABITATIVA',
          modifiche: [{ campo: 'ruralita', attuale: 'STRUMENTALE', nuovo: 'ABITATIVA', selezionato: false }],
        },
      ],
    };
    visuraImportAPI.preview.mockResolvedValue({ data: conRuralita });
    visuraImportAPI.apply.mockResolvedValue({
      data: { soggetti_creati: 0, soggetti_aggiornati: 0, unita_create: [1], unita_aggiornate: [7], diritti_creati: 0, documenti_allegati: 1 },
    });
    render(<ImportVisuraModal onClose={() => {}} onImported={() => {}} />);
    await uploadAndAnalyze();
    const nuova = await screen.findByLabelText(/annotazione di ruralità foglio 99 particella 666 sub 30/i);
    expect(nuova).toHaveValue('ABITATIVA');
    fireEvent.change(nuova, { target: { value: 'STRUMENTALE' } });
    expect(screen.getByText('Strumentale', { selector: '.visura-old' })).toBeInTheDocument();
    const esistente = screen.getByLabelText(/annotazione di ruralità foglio 99 particella 666 sub 19/i);
    expect(esistente).toBeDisabled();
    fireEvent.click(screen.getByRole('checkbox', { name: /^annotazione di ruralità:/i }));
    expect(esistente).toBeEnabled();
    fireEvent.change(esistente, { target: { value: 'STRUMENTALE' } });
    fireEvent.change(screen.getByLabelText(/tipo immobile foglio 99 particella 666 sub 30/i), { target: { value: 'Casa' } });
    fireEvent.click(screen.getByRole('button', { name: /^importa$/i }));
    await waitFor(() => expect(visuraImportAPI.apply).toHaveBeenCalled());
    const [, sent] = visuraImportAPI.apply.mock.calls[0];
    expect(sent.unita[0].ruralita).toBe('STRUMENTALE');
    expect(sent.unita[1].ruralita).toBe('STRUMENTALE');
    expect(sent.unita[1].modifiche[0]).toMatchObject({ nuovo: 'STRUMENTALE', selezionato: true });
  });
  it('a building on a parcel follows its unit and its new parcel', async () => {
    const conCollegamento = {
      ...propostaFondo,
      unita: [{ ...proposta.unita[0], foglio: '7', particella: '154', subalterno: null, categoria: 'D/10', tipo: 'Fabbricato rurale', diritti: [] }],
      collegamenti: [{ key: 'c0', unita_key: 'u0', terreno_id: null, terreno_key: 't0', foglio: '7', particella: '25', selezionato: true }],
    };
    visuraImportAPI.preview.mockResolvedValue({ data: conCollegamento });
    visuraImportAPI.apply.mockResolvedValue({ data: { unita_create: [1], unita_aggiornate: [], terreni_creati: [2], terreni_aggiornati: [], soggetti_creati: 0, soggetti_aggiornati: 0, diritti_creati: 0, diritti_chiusi: 0, collegamenti_creati: 1, documenti_allegati: 2 } });
    render(<ImportVisuraModal onClose={() => {}} onImported={() => {}} />);
    await uploadAndAnalyze();
    expect(await screen.findByText('Fabbricati sulle particelle')).toBeInTheDocument();
    const collega = screen.getByRole('checkbox', { name: /collega «foglio 7 particella 154 sub -» alla particella 7\/25/i });
    expect(collega).toBeChecked();
    fireEvent.click(screen.getByLabelText('Seleziona terreno Carpi foglio 7 particella 25'));
    expect(collega).not.toBeChecked();
    expect(collega).toBeDisabled();
    fireEvent.click(screen.getByLabelText('Seleziona terreno Carpi foglio 7 particella 25'));
    expect(collega).toBeChecked();
    fireEvent.click(screen.getByRole('button', { name: /^importa$/i }));
    await waitFor(() => expect(visuraImportAPI.apply).toHaveBeenCalled());
    expect(visuraImportAPI.apply.mock.calls[0][1].collegamenti[0].selezionato).toBe(true);
    expect(await screen.findByText('Fabbricati collegati alle particelle: 1')).toBeInTheDocument();
  });
});
