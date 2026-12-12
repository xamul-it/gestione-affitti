// Helpers on the raggruppamenti tree returned by GET /raggruppamenti/?vista=albero.

export const TIPI_RAMO = [
  { codice: 'COMPLESSO', etichetta: 'Complesso' },
  { codice: 'EDIFICIO', etichetta: 'Edificio' },
  { codice: 'FONDO', etichetta: 'Fondo' },
  { codice: 'ALTRO', etichetta: 'Altro' },
];

export const etichettaTipo = (codice) => TIPI_RAMO.find((t) => t.codice === codice)?.etichetta || codice;

export const SEPARATORE = ' › ';
