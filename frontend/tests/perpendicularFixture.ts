/**
 * Resultado sintético del método perpendicular para los tests.
 *
 * No termina en «.test.ts» a propósito: vitest sólo corre los archivos de test.
 * Mismo criterio que los demás tests: lógica pura, sin DOM ni Plotly.
 *
 * El resultado modela un borde horizontal rastreado fila a fila (marco de
 * filas) sobre una imagen de 200×160 px con píxel isotrópico de 0,3125 mm:
 * cuatro perfiles, uno por estado, con intensidades sólo en el representativo.
 */

import { PERP_PARAMS_DEFAULT } from 'components/admin/segmentacion/perpendicularData';
import type {
  PerpendicularParams,
  PerpendicularProfile,
  PerpendicularResponse,
  PerpendicularResult,
  PerpendicularStats,
} from 'types/segmentacion.types';

export const SPACING: [number, number] = [0.3125, 0.3125];

/** Margen de arranque del perfil, en px, tal como lo define el backend por defecto. */
export const MARGEN_PX = 3;

/** Eje de los perfiles tal como lo envía el backend: origen en el BORDE (x = 0) y
 *  arranca `MARGEN_PX` antes, en negativo (lado claro). */
export const EJE_rep: number[] = Array.from({ length: 21 }, (_, i) => (i - MARGEN_PX) * 0.3125);

/** Intensidades crudas del perfil 0 sobre ese eje: claro (300) en el margen y el
 *  borde → oscuro (20) desde x = 0,3125 hasta x = 5 → claro (280). */
export const INTENSIDADES_rep = [300, 310, 305, 300, ...Array<number>(16).fill(20), 280];

export const PERFIL_BASE: PerpendicularProfile = {
  index: 0,
  edge_x: 100,
  edge_y: 100,
  dist_mm: 0,
  status: 'valid',
  reason: null,
  thickness_px: 16,
  thickness_mm: 5,
  start: [100, 100 - MARGEN_PX],      // 3 px antes del borde, del lado claro
  end: [100, 117],
  entry: [100, 101],
  exit: [100, 117],
  in_statistic: true,
  intensity: null,
};

function perfil(over: Partial<PerpendicularProfile>): PerpendicularProfile {
  return { ...PERFIL_BASE, start: [...PERFIL_BASE.start], end: [...PERFIL_BASE.end], ...over };
}

function stats(v: number, n: number): PerpendicularStats {
  return { value_mm: v, std_mm: n > 1 ? 0.2 : null, min_mm: v - 0.2, max_mm: v + 0.2, mean_px: v / 0.3125, n, members: [] };
}

export function resultadoSintetico(over: Partial<PerpendicularResult> = {}): PerpendicularResult {
  return {
    roi: { x0: 60, y0: 90, x1: 140, y1: 130 },
    seed: { x: 100, y: 100 },
    frame: 'rows',
    limit_a: 100,
    limit_b: 103,
    traced_from: 98,
    traced_to: 106,
    stop_before: null,
    stop_after: null,
    edge: [[100, 100], [100, 101], [100, 102], [100, 103]],
    edge_all: [[100, 98], [100, 99], [100, 100], [100, 101], [100, 102], [100, 103], [100, 104]],
    fit_line: [[100, 98], [100, 103]],
    angle_deg: 0,
    profile_x_mm: EJE_rep,
    profiles: [
      perfil({ index: 0, edge_y: 100, dist_mm: 0, status: 'valid', thickness_mm: 5, in_statistic: true, intensity: INTENSIDADES_rep }),
      perfil({ index: 1, edge_y: 101, dist_mm: 0.3125, status: 'valid', thickness_mm: 5.4, thickness_px: 17.28,
        entry: [100, 102], exit: [100, 119.28], in_statistic: true }),
      perfil({ index: 2, edge_y: 102, dist_mm: 0.625, status: 'out_of_range', reason: 'grosor 8.00 mm fuera del rango',
        thickness_mm: 8, thickness_px: 25.6, entry: [100, 103], exit: [100, 128.6], in_statistic: false }),
      perfil({ index: 3, edge_y: 103, dist_mm: 0.9375, status: 'invalid', reason: 'sin cruce de salida dentro del largo del perfil',
        thickness_mm: null, thickness_px: null, entry: null, exit: null, in_statistic: false }),
    ],
    stats: { mean_all: stats(5.2, 2), n_smallest: stats(5, 1), median: stats(5.2, 2) },
    headline: { statistic: 'n_smallest', value_mm: 5, std_mm: null, n: 1 },
    replica: { available: true, reason: null, n_total: 4, n_valid: 2, stats: stats(4.9, 2), step_mm: 0.442 },
    representative_index: 0,
    warnings: ['1 perfil(es) con grosor fuera de [1, 7] mm quedan fuera de la estadística.'],
    ...over,
  };
}

/** Parámetros con los que se midió (los del panel, con lo que se quiera cambiar). */
export function paramsCon(over: Partial<PerpendicularParams> = {}): PerpendicularParams {
  return { ...PERP_PARAMS_DEFAULT, ...over };
}

/** Respuesta guardada completa: resultado + lo que agrega el backend al medir. */
export function respuestaSintetica(
  over: Partial<PerpendicularResponse> = {},
  resultado: Partial<PerpendicularResult> = {},
): PerpendicularResponse {
  const params = paramsCon();
  return {
    ...resultadoSintetico(resultado),
    thk_id: 'thk_test',
    mask_ref: 'mask_test',
    image_width: 200,
    image_height: 160,
    pixel_spacing_mm: SPACING,
    pixel_spacing_source: 'dicom_header',
    params,
    overlay_url: '/segmentacion-files/thk_test/ctth_overlay.png',
    excel_url: null,
    figure_url: '/segmentacion-files/thk_test/ctth_figure.png',
    analysis_id: null,
    sujeto_id: null,
    parse_id: null,
    created_at: '2026-12-10T12:00:00',
    ...over,
  };
}
