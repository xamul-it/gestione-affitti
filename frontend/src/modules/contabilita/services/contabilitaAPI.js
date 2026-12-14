import axios from 'axios';

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api/v1';

const api = axios.create({ baseURL: API_BASE_URL, headers: { 'Content-Type': 'application/json' } });

api.interceptors.request.use((config) => {
  const token = localStorage.getItem('access_token');
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

export const vociAPI = {
  list: (params) => api.get('/contabilita/voci', { params }),
};

export const contiAPI = {
  list: (params) => api.get('/contabilita/conti', { params }),
  get: (id) => api.get(`/contabilita/conti/${id}`),
  create: (data) => api.post('/contabilita/conti', data),
  update: (id, data) => api.put(`/contabilita/conti/${id}`, data),
  delete: (id) => api.delete(`/contabilita/conti/${id}`),
  movimenti: (id, params) => api.get(`/contabilita/conti/${id}/movimenti`, { params }),
};

export const partiteAPI = {
  // Filters: stato (comma separated), in_ritardo, direzione, bene_id, soggetto_id, voce, anno, origine,
  // quote_da_completare, offset, limit.
  list: (params) => api.get('/contabilita/partite', { params }),
  get: (id) => api.get(`/contabilita/partite/${id}`),
  create: (data) => api.post('/contabilita/partite', data),
  update: (id, data) => api.put(`/contabilita/partite/${id}`, data),
  annulla: (id, nota) => api.post(`/contabilita/partite/${id}/annulla`, { nota }),
  accettaDifferenza: (id) => api.post(`/contabilita/partite/${id}/accetta-differenza`),
  riallinea: () => api.post('/contabilita/riallinea'),
};

export const movimentiAPI = {
  registra: (data) => api.post('/contabilita/movimenti', data),
  delete: (id) => api.delete(`/contabilita/movimenti/${id}`),
  abbina: (id, data) => api.post(`/contabilita/movimenti/${id}/abbinamenti`, data),
  rimuoviAbbinamento: (id) => api.delete(`/contabilita/abbinamenti/${id}`),
};
