import {describe, expect, it, vi} from 'vitest';
import en from '../src/i18n/en.json';
import es from '../src/i18n/es.json';
import {currentText, initializeLocale, translate} from '../src/components/Language';

describe('Bilingual settings', () => {
  it.each([
    ['Main Dashboard', 'Dashboard', 'Panel principal'],
    ['Modelo de IA', 'AI model', 'Modelo de IA'],
    ['Carpeta de proyectos', 'Project storage', 'Carpeta de proyectos'],
    ['Almacenamiento remoto', 'Remote storage', 'Almacenamiento remoto'],
    ['Sin servidor seleccionado', 'No server selected', 'Sin servidor seleccionado'],
    ['Datos de médula', 'Marrow Data', 'Datos de médula'],
    ['Cargando gráfico…', 'Loading chart…', 'Cargando gráfico…'],
    ['Restablecer a 0°', 'Reset 0°', 'Restablecer a 0°'],
    ['LM Studio', 'LM Studio', 'LM Studio'],
    ['constructor', 'constructor', 'constructor'],
  ])('switches both ways for %s', (key, en, es) => {
    expect(translate(key, 'es')).toBe(es);
    expect(translate(key, 'en')).toBe(en);
    expect(translate(key, 'es')).toBe(es);
  });
});

describe('Catalog integrity', () => {
  it('preserves variables, numbers, T2* and HTML tags', () => {
    for (const catalog of [en, es]) {
      for (const [key, translation] of Object.entries(catalog)) {
        const tokens = (text: string) => text.match(/\{\{\d+\}\}|\d+|T2\*|<\/?(?:b|br|small|span)\b[^>]*>/g) || [];
        expect(tokens(translation), key).toEqual(tokens(key));
      }
    }
  });
  it('substitutes once and treats ROI labels as opaque values', () => {
    expect(currentText('¿Eliminar la ROI #{{0}}?', 17)).toBe('Delete ROI #17?');
    expect(currentText('la reconstrucción {{0}}', 'Agua $& {{0}}')).toBe('reconstruction Agua $& {{0}}');
  });
  it('keeps a saved preference when opening from the launcher', () => {
    const storage = new Map<string,string>();
    vi.stubGlobal('localStorage', {getItem: (k:string) => storage.get(k) ?? null, setItem: (k:string,v:string) => storage.set(k,v)});
    vi.stubGlobal('window', {location: {search: '?lang=es'}});
    try {
      initializeLocale();
      expect(currentText('Pore Water (PW)')).toBe('Agua de poro (PW)');
      window.location.search = '?lang=en';
      initializeLocale();
      expect(storage.get('ute-bone-locale')).toBe('es');
    } finally { vi.unstubAllGlobals(); }
  });
});
