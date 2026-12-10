/* Design token condivisi tra deck (ES5, iOS 9) e pagina di gestione.
   Solo dati: niente document/window qui, cosi' lo stesso file serve entrambe le pagine. */
var DECK_TOKENS = {
  color: {
    accent: '#0A84FF',
    state: {
      working: '#0A84FF',
      waiting: '#FF9F0A',
      done: '#30D158',
      interrupted: '#8E8E93',
      error: '#FF453A'
    },
    text1: 'rgba(255,255,255,0.94)',
    text2: 'rgba(255,255,255,0.62)',
    text3: 'rgba(255,255,255,0.42)',
    glassHi: 'rgba(255,255,255,0.30)'
  },
  radius: {
    sm: 10,
    md: 18,
    lg: 24,
    pill: 999
  },
  space: [8, 16, 24, 32, 40],
  type: {
    title: 15,
    subtitle: 12,
    body: 13,
    meta: 11
  },
  glass: {
    bg: 'rgba(255,255,255,0.08)',
    shadow: 'inset 0 1px 0 rgba(255,255,255,0.30), 0 10px 26px rgba(0,0,0,0.45)'
  }
};
