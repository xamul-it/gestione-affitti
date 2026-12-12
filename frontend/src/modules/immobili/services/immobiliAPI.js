import axios from 'axios';

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api/v1';

const api = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
});

// Add request interceptor to automatically include Authorization header
api.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem('access_token');
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => {
    return Promise.reject(error);
  }
);

// Import unità immobiliari da visura catastale ("Carica da documento")
export const visuraImportAPI = {
  preview: (file, tipoDocumento = 'VISURA_CATASTALE') => {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('tipo_documento', tipoDocumento);
    return api.post('/unita-immobiliari/import-visura/preview', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
  },
  apply: (uploadToken, proposta) => api.post('/unita-immobiliari/import-visura/apply', {
    upload_token: uploadToken,
    proposta,
  }),
};

// Caricamento unico dei documenti degli immobili (/immobili/documenti)
const CARICAMENTO = '/unita-immobiliari/caricamento-documenti';
export const caricamentoDocumentiAPI = {
  analizza: (file) => {
    const formData = new FormData();
    formData.append('file', file);
    return api.post(`${CARICAMENTO}/analizza`, formData, { headers: { 'Content-Type': 'multipart/form-data' } });
  },
  stato: (uploadToken) => api.get(`${CARICAMENTO}/analizza/${uploadToken}`),
  rianalizza: (body) => api.post(`${CARICAMENTO}/rianalizza`, body),
  conferma: (body) => api.post(`${CARICAMENTO}/conferma`, body),
};

// Unita Immobiliari API
export const unitaImmobiliariAPI = {
  getAll: () => api.get('/unita-immobiliari/'),
  getById: (id) => api.get(`/unita-immobiliari/${id}`),
  create: (data) => api.post('/unita-immobiliari/', data),
  update: (id, data) => api.put(`/unita-immobiliari/${id}`, data),
  delete: (id) => api.delete(`/unita-immobiliari/${id}`),
};

// Beni API: units and land parcels together (listing, detail, cadastral changes)
export const beniAPI = {
  getAll: (params = {}) => api.get('/beni/', { params }),
  // Shared picker: beni and/or raggruppamenti, paginated. Returns { voci, totale, altri }.
  cerca: ({ q, cosa, tipoBene, escludiRamo, offset = 0, limit = 25 } = {}) => api.get('/beni/cerca', {
    params: { q: q || undefined, cosa, tipo_bene: tipoBene, escludi_ramo: escludiRamo, offset, limit },
  }),
  getById: (id) => api.get(`/beni/${id}`),
  // Catastal changes log (from visure and manual edits), newest first.
  getVariazioni: (id) => api.get(`/beni/${id}/variazioni-catastali`),
  // Links to other beni, both directions (pertinenze, building on a parcel, farm parcels).
  getCollegamenti: (id, storico = false) => api.get(`/beni/${id}/collegamenti`, { params: { storico } }),
  creaCollegamento: (id, dati) => api.post(`/beni/${id}/collegamenti`, dati),
  aggiornaCollegamento: (id, cid, dati) => api.put(`/beni/${id}/collegamenti/${cid}`, dati),
  eliminaCollegamento: (id, cid) => api.delete(`/beni/${id}/collegamenti/${cid}`),
  // Who pays what at a date (YYYY-MM-DD, default today): who, never how much.
  getRiepilogo: (id, data) => api.get(`/beni/${id}/riepilogo`, { params: data ? { data } : {} }),
  // Subjects tied to the bene, by family: { diritti_reali, godimento, incarichi }.
  getRelazioni: (id, { soloCorrenti = true } = {}) => api.get(`/beni/${id}/relazioni`, { params: { solo_correnti: soloCorrenti } }),
  // Returns { relazione, avvisi }.
  createRelazione: (id, data) => api.post(`/beni/${id}/relazioni`, data),
  // Moves the bene into a raggruppamento (null = out of any); returns the bene with its percorso.
  spostaInRamo: (id, raggruppamentoId) => api.patch(`/beni/${id}/raggruppamento`, { raggruppamento_id: raggruppamentoId }),
};

// Raggruppamenti (rami) of beni: complex, building, farm…
export const raggruppamentiAPI = {
  // params: { vista: 'albero' | 'piatta', tipo, includi_archiviati }
  getAll: (params = {}) => api.get('/raggruppamenti/', { params }),
  getById: (id) => api.get(`/raggruppamenti/${id}`),
  create: (data) => api.post('/raggruppamenti/', data),
  // data: { tipo, nome, descrizione, note, attivo } (attivo: false = archive)
  update: (id, data) => api.put(`/raggruppamenti/${id}`, data),
  sposta: (id, padreId) => api.post(`/raggruppamenti/${id}/sposta`, { padre_id: padreId }),
  delete: (id) => api.delete(`/raggruppamenti/${id}`),
  getRelazioni: (id, { soloCorrenti = true } = {}) => api.get(`/raggruppamenti/${id}/relazioni`, { params: { solo_correnti: soloCorrenti } }),
  createRelazione: (id, data) => api.post(`/raggruppamenti/${id}/relazioni`, data),
  // The same real right on every bene below: preview ({ esiti }) then apply with beni_attesi
  // ({ creati, saltati, avvisi }; 409 if the preview no longer holds).
  anteprimaApplica: (id, dati) => api.post(`/raggruppamenti/${id}/applica-diritto/anteprima`, dati),
  applica: (id, dati) => api.post(`/raggruppamenti/${id}/applica-diritto`, dati),
};

// Condomini API
export const condominAPI = {
  getAll: (attiviSolo = false) => api.get('/condomini/', { params: { attivi_solo: attiviSolo } }),
  getById: (id) => api.get(`/condomini/${id}`),
  create: (data) => api.post('/condomini/', data),
  update: (id, data) => api.put(`/condomini/${id}`, data),
  delete: (id) => api.delete(`/condomini/${id}`),
};

// Tabelle Millesimali API
export const tabelleMillesimaliAPI = {
  getAll: (condominioId = null, attiveSolo = false) => api.get('/tabelle-millesimali/', {
    params: { condominio_id: condominioId, attive_solo: attiveSolo }
  }),
  getById: (id) => api.get(`/tabelle-millesimali/${id}`),
  getByCondominio: (condominioId) => api.get(`/tabelle-millesimali/condominio/${condominioId}`),
  create: (data) => api.post('/tabelle-millesimali/', data),
  update: (id, data) => api.put(`/tabelle-millesimali/${id}`, data),
  delete: (id) => api.delete(`/tabelle-millesimali/${id}`),
};

// Millesimi Immobile API
export const millesimiImmobileAPI = {
  getAll: (immobileId = null, tabellaId = null) => api.get('/millesimi-immobile/', {
    params: { immobile_id: immobileId, tabella_id: tabellaId }
  }),
  getById: (id) => api.get(`/millesimi-immobile/${id}`),
  getByImmobile: (immobileId) => api.get(`/millesimi-immobile/immobile/${immobileId}`),
  getByTabella: (tabellaId) => api.get(`/millesimi-immobile/tabella/${tabellaId}`),
  create: (data) => api.post('/millesimi-immobile/', data),
  update: (id, data) => api.put(`/millesimi-immobile/${id}`, data),
  delete: (id) => api.delete(`/millesimi-immobile/${id}`),
};

// Certificati Energetici API
export const certificatiEnergeticiAPI = {
  getAll: (validiSolo = false) => api.get('/certificati-energetici/', { params: { validi_solo: validiSolo } }),
  getById: (id) => api.get(`/certificati-energetici/${id}`),
  getByImmobile: (immobileId) => api.get(`/certificati-energetici/immobile/${immobileId}`),
  getValidoByImmobile: (immobileId) => api.get(`/certificati-energetici/immobile/${immobileId}/valido`),
  create: (data) => api.post('/certificati-energetici/', data),
  update: (id, data) => api.put(`/certificati-energetici/${id}`, data),
  delete: (id) => api.delete(`/certificati-energetici/${id}`),
};

// Categorie Catastali API
export const categorieCatastaliAPI = {
  getAll: (attiveSolo = false) => api.get('/categorie-catastali/', { params: { attive_solo: attiveSolo } }),
  getById: (id) => api.get(`/categorie-catastali/${id}`),
  create: (data) => api.post('/categorie-catastali/', data),
  update: (id, data) => api.put(`/categorie-catastali/${id}`, data),
  delete: (id) => api.delete(`/categorie-catastali/${id}`),
};

// Tipologie Terreno API
export const tipologieTerrenoAPI = {
  getAll: (attiveSolo = false) => api.get('/tipologie-terreno/', { params: { attive_solo: attiveSolo } }),
  getById: (id) => api.get(`/tipologie-terreno/${id}`),
  create: (data) => api.post('/tipologie-terreno/', data),
  update: (id, data) => api.put(`/tipologie-terreno/${id}`),
  delete: (id) => api.delete(`/tipologie-terreno/${id}`),
};

// Terreni API
export const terreniAPI = {
  getAll: (attiviSolo = false, tipologia = null, comune = null, provincia = null) =>
    api.get('/terreni/', {
      params: {
        attivi_solo: attiviSolo,
        tipologia: tipologia,
        comune: comune,
        provincia: provincia
      }
    }),
  getById: (id) => api.get(`/terreni/${id}`),
  getByCodice: (codice) => api.get(`/terreni/codice/${codice}`),
  create: (data) => api.post('/terreni/', data),
  update: (id, data) => api.put(`/terreni/${id}`, data),
  delete: (id) => api.delete(`/terreni/${id}`),
  restore: (id) => api.post(`/terreni/${id}/restore`),
};

// Spese Ricorrenti API (IMU, TARI, utenze)
export const speseRicorrentiAPI = {
  getAll: (beneId = null, condominioId = null, pagato = null) => api.get('/spese-ricorrenti/', {
    params: { bene_id: beneId, condominio_id: condominioId, pagato }
  }),
  getById: (id) => api.get(`/spese-ricorrenti/${id}`),
  create: (data) => api.post('/spese-ricorrenti/', data),
  update: (id, data) => api.put(`/spese-ricorrenti/${id}`, data),
  segnaPagato: (id, data) => api.post(`/spese-ricorrenti/${id}/segna-pagato`, data),
  duplica: (id, data) => api.post(`/spese-ricorrenti/${id}/duplica`, data),
  delete: (id) => api.delete(`/spese-ricorrenti/${id}`),
};

export default {
  beniAPI,
  unitaImmobiliariAPI,
  visuraImportAPI,
  condominAPI,
  tabelleMillesimaliAPI,
  millesimiImmobileAPI,
  certificatiEnergeticiAPI,
  categorieCatastaliAPI,
  terreniAPI,
  tipologieTerrenoAPI,
  speseRicorrentiAPI,
};
