import { describe, it, expect } from 'vitest';
import moduleRegistry from './ModuleRegistry';
import { localModuleData, registerModule } from './useModuleLoader';

describe('useModuleLoader', () => {
  it('registra le estensioni dei moduli locali', () => {
    const Sezione = () => null;
    const data = localModuleData({
      id: 'modulo_prova_estensioni',
      name: 'Prova',
      extensionPoints: [{ point: 'prova.detail.sections', component: Sezione, order: 50 }],
    });
    registerModule(data);
    const estensioni = moduleRegistry.getExtensions('prova.detail.sections');
    expect(estensioni).toHaveLength(1);
    expect(estensioni[0].component).toBe(Sezione);
    expect(estensioni[0].order).toBe(50);
  });
});
