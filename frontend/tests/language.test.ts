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
    ['Sin inversión', 'No inversion', 'Sin inversión'],
    ['Supresión de grasa por corte', 'Slice-selective fat suppression', 'Supresión de grasa por corte'],
    ['TI experimental. STIR también atenúa tejidos con T1 similar al de la grasa.', 'Experimental TI. STIR also attenuates tissues with T1 similar to fat.', 'TI experimental. STIR también atenúa tejidos con T1 similar al de la grasa.'],
    ['Simular 32 × 32, un corte', 'Simulate 32 × 32, one slice', 'Simular 32 × 32, un corte'],
    ['Exportar 128 × 392, 10 cortes, 4 repeticiones', 'Export 128 × 392, 10 slices, 4 repetitions', 'Exportar 128 × 392, 10 cortes, 4 repeticiones'],
    ['Generando EPI…', 'Generating EPI…', 'Generando EPI…'],
    ['No se pudo generar la secuencia EPI.', 'Could not generate the EPI sequence.', 'No se pudo generar la secuencia EPI.'],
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
