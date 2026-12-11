// Main catastal data of a unit in one line: "Fg. 7 · Part. 154 · Sub. 3 · D/10".
export function datiCatastali(unita) {
  const parti = [
    ['Fg.', unita.foglio],
    ['Part.', unita.particella],
    ['Sub.', unita.subalterno],
  ]
    .filter(([, v]) => v != null && String(v).trim())
    .map(([etichetta, v]) => `${etichetta} ${String(v).trim()}`);
  if (unita.categoria_catastale?.codice) parti.push(unita.categoria_catastale.codice);
  return parti.join(' · ') || '-';
}
