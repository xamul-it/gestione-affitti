import { lazy } from 'react';

// "Entrate e uscite" on the scheda of a bene: loaded only when the scheda shows it.
const SezioneBene = lazy(() => import('./components/SezioneBene'));

export const manifest = {
  id: 'contabilita',
  displayName: 'Contabilità',
  version: '2026121402',
  description: 'Conti, partite da incassare e pagare, incassi e pagamenti',
  author: 'Modstack',
  category: 'Economia',
  icon: 'receipt',
  dependencies: ['anagrafica_italiana', 'immobili'],
  routes: [
    { path: '/contabilita/partite', component: 'PartitePage', label: 'Partite', icon: 'receipt' },
    { path: '/contabilita/conti', component: 'ContiPage', label: 'Conti', icon: 'building-columns' },
    { path: '/contabilita/conti/:id', component: 'ContoScheda', label: 'Conto' },
  ],
  menuItems: [
    { id: 'contabilita.partite', label: 'Partite', path: '/contabilita/partite', icon: 'receipt', orderIndex: 70,
      requiredPermission: 'contabilita.view' },
    { id: 'contabilita.conti', label: 'Conti', path: '/contabilita/conti', icon: 'building-columns', orderIndex: 71,
      requiredPermission: 'contabilita.view' },
  ],
  extensionPoints: [
    { point: 'immobile.detail.sections', component: SezioneBene, order: 50 },
  ],
  permissions: ['contabilita.view', 'contabilita.create', 'contabilita.edit', 'contabilita.delete'],
};

export default manifest;
