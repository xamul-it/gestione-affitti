import { describe, it, expect } from 'vitest';
import { datiCatastali } from './datiCatastali';

describe('datiCatastali', () => {
  it('shows foglio, particella, subalterno and category', () => {
    expect(datiCatastali({ foglio: '7', particella: '154', subalterno: '3', categoria_catastale: { codice: 'D/10' } }))
      .toBe('Fg. 7 · Part. 154 · Sub. 3 · D/10');
  });

  it('skips the missing data', () => {
    expect(datiCatastali({ foglio: '7', particella: '154', subalterno: null, categoria_catastale: null }))
      .toBe('Fg. 7 · Part. 154');
    expect(datiCatastali({ categoria_catastale: { codice: 'A/2' } })).toBe('A/2');
  });

  it('gives a dash when nothing is known', () => {
    expect(datiCatastali({})).toBe('-');
    expect(datiCatastali({ foglio: ' ', subalterno: '' })).toBe('-');
  });
});
