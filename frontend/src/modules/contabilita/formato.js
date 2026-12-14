// Amounts and dates of contabilita. Dates are local calendar days ('YYYY-MM-DD'): never through UTC.

export function euro(valore) {
  const n = Number(valore);
  return Number.isFinite(n) ? n.toLocaleString('it-IT', { style: 'currency', currency: 'EUR' }) : '';
}

export function data(valore) {
  if (!valore) return '—';
  const [a, m, g] = String(valore).slice(0, 10).split('-');
  return a && m && g ? `${g}/${m}/${a}` : String(valore);
}

export function oggi() {
  const d = new Date();
  const due = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${due(d.getMonth() + 1)}-${due(d.getDate())}`;
}

export function anno(partita) {
  const d = partita.competenza_dal || partita.data_scadenza;
  return d ? String(d).slice(0, 4) : 'Senza data';
}

export function centesimi(valore) {
  const n = Number(String(valore ?? '').replace(',', '.'));
  return Number.isFinite(n) ? n.toFixed(2) : '0.00';
}


// Message of an API error (FastAPI detail), or the given default.
export function messaggioErrore(err, predefinito) {
  const detail = err?.response?.data?.detail;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail) && detail[0]?.msg) return detail[0].msg;
  return predefinito;
}
