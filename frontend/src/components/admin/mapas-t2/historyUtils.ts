/**
 * Compartido entre el LISTADO (/admin/mapas-t2) y el DETALLE
 * (/admin/mapas-t2/detalle/[jobId]) del historial de mapas T2.
 *
 * Tipos del backend (GET /history), badges por kind, etiquetas de pestaña,
 * construcción de URLs públicas de archivos y listas de descargas.
 */

export interface HistoryItem {
  kind: 'segmentation' | 't2_map' | 'wf';
  object_id: string;
  job_id: string;
  paciente_id: string;
  /** Id del sujeto de prueba == `Paciente.codigo_estudio` (la carpeta de
   *  reconstrucción sin el prefijo horario `HHMMSS_`). Es la clave para cruzar
   *  los análisis de un mismo sujeto; la carpeta completa no sirve porque un
   *  sujeto tiene una carpeta por adquisición. */
  id_sujeto?: string | null;
  fecha_reconstruccion?: string | null;
  carpeta_reconstruccion?: string | null;
  algoritmo?: string | null;
  created_at?: string | null;
  modo?: string | null;
  serie?: string | null;
  modelo?: string | null;
  n_pixels_fit?: number | null;
  elapsed_s?: number | null;
  n_echoes?: number | null;
  area_cortical_px?: number | null;
  area_marrow_px?: number | null;
  wf_separation_ref?: string | null;
  segmentation_ref?: string | null;
  /** Sólo separaciones: qué entró a hmrGC ('complejo' | 'magnitud') y si la
   *  fase se conservó. Ausentes en las anteriores al registro del dato. */
  entrada_hmrgc?: string | null;
  fase_preservada?: boolean | null;
  /** URL pública del directorio del job (layout real en disco). */
  base_url?: string | null;
}

export const KIND_META: Record<string, { label: string; cls: string; chip: string }> = {
  segmentation: {
    label: 'Segmentación',
    cls: 'bg-amber-100 text-amber-700 dark:bg-amber-900/30 dark:text-amber-300',
    chip: 'border-amber-300 bg-amber-50 text-amber-800 hover:bg-amber-100 dark:bg-amber-900/30 dark:text-amber-300 dark:border-amber-700',
  },
  t2_map: {
    label: 'Mapa T2',
    cls: 'bg-sky-100 text-sky-700 dark:bg-sky-900/30 dark:text-sky-300',
    chip: 'border-sky-300 bg-sky-50 text-sky-800 hover:bg-sky-100 dark:bg-sky-900/30 dark:text-sky-300 dark:border-sky-700',
  },
  wf: {
    label: 'Sep. A/G',
    cls: 'bg-violet-100 text-violet-700 dark:bg-violet-900/30 dark:text-violet-300',
    chip: 'border-violet-300 bg-violet-50 text-violet-800 hover:bg-violet-100 dark:bg-violet-900/30 dark:text-violet-300 dark:border-violet-700',
  },
};

/**
 * Id del sujeto de prueba de un item: el que manda el backend y, si no viene
 * (servidor anterior al campo), la carpeta sin el prefijo horario. Espejo de
 * `id_sujeto_de` en core/api_mapas_t2/app/core/identidad.py.
 */
export function idSujetoDe(
  it: Pick<HistoryItem, 'id_sujeto' | 'carpeta_reconstruccion'>,
): string {
  if (it.id_sujeto) return it.id_sujeto;
  const carpeta = it.carpeta_reconstruccion ?? '';
  const idx = carpeta.indexOf('_Paciente-');
  if (idx !== -1) return carpeta.slice(idx + '_Paciente-'.length);
  return carpeta.replace(/^\d{6}_/, '');
}

/** Etiqueta corta de pestaña/chip según el tipo y serie del job. */
export function tabLabelFor(it: HistoryItem): string {
  if (it.kind === 'segmentation') return 'Segmentación';
  if (it.kind === 'wf') return 'Sep A/G';
  const s = it.serie ?? (it.modo === 'water' || it.modo === 'fat' ? it.modo : null);
  if (s === 'water') return 'T2 Water';
  if (s === 'fat') return 'T2 Fat';
  return 'T2 Total';
}

/** Orden fijo de pestañas dentro de una sesión. */
export function tabOrder(it: HistoryItem): number {
  const order: Record<string, number> = {
    'T2 Total': 0, 'T2 Water': 1, 'T2 Fat': 2, 'Sep A/G': 3, 'Segmentación': 4,
  };
  return order[tabLabelFor(it)] ?? 9;
}

export function fmtDate(iso?: string | null): string {
  if (!iso) return '—';
  try {
    return new Date(iso).toLocaleString('es-CL', { dateStyle: 'short', timeStyle: 'short' });
  } catch {
    return iso;
  }
}

/** Hora corta de la fecha de creación de un análisis, en el mismo formato de
 *  hora (`timeStyle: 'short'`) que el resto del listado. */
export function horaCorta(iso?: string | null): string {
  if (!iso) return '';
  try {
    return new Date(iso).toLocaleTimeString('es-CL', { timeStyle: 'short' });
  } catch {
    return '';
  }
}

/**
 * Etiquetas que se repiten dentro de un grupo (una misma sesión): al reprocesar
 * con la misma máscara quedan dos análisis «T2 Water» en la misma sesión, y con
 * la etiqueta sola no se distinguen.
 */
export function etiquetasRepetidas(items: HistoryItem[]): Set<string> {
  const cuenta = new Map<string, number>();
  for (const it of items) {
    const etiqueta = tabLabelFor(it);
    cuenta.set(etiqueta, (cuenta.get(etiqueta) ?? 0) + 1);
  }
  return new Set([...cuenta.entries()].filter(([, n]) => n > 1).map(([etiqueta]) => etiqueta));
}

/** Etiqueta del chip o de la pestaña: la de siempre, con la hora si se repite. */
export function etiquetaConHora(it: HistoryItem, repetidas: Set<string>): string {
  const base = tabLabelFor(it);
  if (!repetidas.has(base)) return base;
  const hora = horaCorta(it.created_at);
  return hora ? `${base} · ${hora}` : base;
}

/**
 * Aviso cuando una misma máscara tiene más de una separación agua/grasa: los
 * mapas Water/Fat de cada una no se mezclan entre sí (misma regla que el Excel).
 * Cadena vacía si no aplica.
 */
export function avisoSeparaciones(items: HistoryItem[]): string {
  const n = items.filter((it) => it.kind === 'wf').length;
  if (n < 2) return '';
  return `${n} separaciones agua/grasa en esta misma máscara: cada mapa Water/Fat va con la separación de su misma hora`;
}

/** Qué entró a hmrGC en una separación agua/grasa, según lo que ella registró. */
export type EntradaHmrgc = 'complejo' | 'magnitud' | 'sin_registro';

/**
 * Qué entró a hmrGC en una separación: los ecos complejos de la reconstrucción
 * con su fase, o sólo la magnitud (fase = 0). Las separaciones anteriores al
 * registro del dato entraron por magnitud, pero se marcan «sin registro» para
 * no atribuirles un dato que no dejaron.
 */
export function entradaHmrgcDe(
  it: Pick<HistoryItem, 'entrada_hmrgc' | 'fase_preservada'>,
): EntradaHmrgc {
  if (it.fase_preservada == null) {
    return it.entrada_hmrgc === 'complejo' ? 'complejo' : 'sin_registro';
  }
  return it.fase_preservada ? 'complejo' : 'magnitud';
}

const ETIQUETA_ENTRADA_HMRGC: Record<EntradaHmrgc, string> = {
  complejo: 'ecos complejos con fase',
  magnitud: 'sólo magnitud (sin fase)',
  sin_registro: 'sólo magnitud (sin fase); anterior al registro del dato',
};

/** Ids de las separaciones agua/grasa de esta sesión a las que entraron los
 *  ecos complejos con su fase. */
export function separacionesConFase(items: HistoryItem[]): Set<string> {
  return new Set(
    items.filter((it) => it.kind === 'wf' && entradaHmrgcDe(it) === 'complejo').map((it) => it.job_id),
  );
}

/** Si un análisis nació de una separación con ecos complejos: la separación
 *  misma, o un mapa Water/Fat calculado sobre ella. */
export function naceDeSeparacionConFase(it: HistoryItem, conFase: Set<string>): boolean {
  if (it.kind === 'wf') return conFase.has(it.job_id);
  return it.wf_separation_ref != null && conFase.has(it.wf_separation_ref);
}

/** Marca (φ = fase) de los análisis cuya separación entró a hmrGC con los ecos
 *  complejos. Sin ella, dos «Sep A/G» de una misma sesión sólo se distinguen
 *  por la hora, y lo mismo dos «T2 Water». */
export const MARCA_FASE_HMRGC = {
  texto: 'φ',
  title: 'hmrGC con los ecos complejos de la reconstrucción (.npy, con su fase)',
  className:
    'rounded-full bg-emerald-100 px-1.5 text-[10px] font-bold text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300',
};

/** Texto emergente de un análisis: etiqueta, id, fecha, separación de origen y,
 *  en una separación, qué entró a hmrGC. */
export function tituloDeAnalisis(it: HistoryItem): string {
  const partes = [tabLabelFor(it), it.job_id];
  if (it.created_at) partes.push(fmtDate(it.created_at));
  if (it.wf_separation_ref) partes.push(`separación ${it.wf_separation_ref}`);
  if (it.kind === 'wf') partes.push(`hmrGC: ${ETIQUETA_ENTRADA_HMRGC[entradaHmrgcDe(it)]}`);
  return partes.join(' · ');
}

/**
 * URL pública de un archivo del job.
 * 1. `base_url` del backend (ruta REAL en disco) · 2. layout jerárquico · 3. plano.
 */
export function publicUrl(it: HistoryItem, filename: string): string {
  if (it.base_url) return `${it.base_url}/${filename}`;
  if (it.fecha_reconstruccion && it.carpeta_reconstruccion) {
    return `/mapas-t2-files/${it.fecha_reconstruccion}/${it.carpeta_reconstruccion}/${it.job_id}/${filename}`;
  }
  return `/mapas-t2-files/${it.job_id}/${filename}`;
}

/** Archivos descargables según el kind del job. */
export function downloadableFiles(it: HistoryItem): Array<{ filename: string; label: string }> {
  if (it.kind === 'segmentation') {
    return [
      { filename: 'mask_cortical.npy', label: 'mask_cortical.npy' },
      { filename: 'mask_marrow.npy',   label: 'mask_marrow.npy' },
      { filename: 'preview.png',       label: 'preview.png' },
      { filename: 'metadata.json',     label: 'metadata.json' },
    ];
  }
  if (it.kind === 'wf') {
    return [
      { filename: 'water_complex.npy', label: 'water_complex.npy' },
      { filename: 'fat_complex.npy',   label: 'fat_complex.npy' },
      { filename: 'df_hz.npy',         label: 'df_hz.npy' },
      { filename: 'R2s_s_inv.npy',     label: 'R2s_s_inv.npy' },
      { filename: 'PDFF_percent.npy',  label: 'PDFF_percent.npy' },
      { filename: 'PDFF_percent.png',  label: 'PDFF_percent.png' },
      { filename: 'collage_wf.png',    label: 'collage_wf.png' },
      { filename: 'collage_wf_resumen.txt', label: 'collage_wf_resumen.txt' },
      { filename: 'metadata.json',     label: 'metadata.json' },
    ];
  }
  return [
    { filename: 'T2_map.npy',        label: 'T2_map.npy' },
    { filename: 'T2_std_map.npy',    label: 'T2_std_map.npy' },
    { filename: 'R2_map.npy',        label: 'R2_map.npy' },
    { filename: 'valid_mask.npy',    label: 'valid_mask.npy' },
    { filename: 'converged_map.npy', label: 'converged_map.npy' },
    { filename: 'T2_map.png',        label: 'T2_map.png (preview)' },
    { filename: 'T2_overlay.png',    label: 'T2_overlay.png (sobre anatomía)' },
    { filename: 'T2_colorbar.png',   label: 'T2_colorbar.png' },
    { filename: 'metadata.json',     label: 'metadata.json' },
  ];
}

/** Imagen principal del job según su kind. */
export function mainImageInfo(it: HistoryItem): { url: string; alt: string } | null {
  if (it.kind === 'segmentation') {
    return { url: publicUrl(it, 'preview.png'), alt: 'Segmentación cortical' };
  }
  if (it.kind === 'wf') {
    return { url: publicUrl(it, 'collage_wf.png'), alt: 'Collage hmrGC 2×3' };
  }
  return { url: publicUrl(it, 'T2_overlay.png'), alt: 'Overlay T2 sobre anatomía' };
}
