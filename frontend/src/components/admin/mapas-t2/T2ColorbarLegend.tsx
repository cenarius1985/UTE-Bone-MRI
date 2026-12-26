'use client';

import { useUiText } from 'components/Language';
/**
 * T2ColorbarLegend
 * ================
 * Barra de escala T2 con gradiente del colormap activo + ticks numéricos +
 * **bandas de referencia anatómicas** (Bound water, Pore water, Marrow) marcadas
 * sobre la misma escala. Sirve para que el investigador interprete los colores
 * del overlay en términos de tipo de tejido.
 *
 * Render 100% client-side (HTML + CSS gradient) — no depende del backend.
 *
 * Los números van en HTML, cada uno en su sitio: la misma escala se dibuja
 * ancha (debajo de un mapa) o estrecha (tres mapas en una fila) y las cifras
 * ni se estiran ni se encogen; si no caben, se omiten las de en medio
 * (`escalaT2.elegirTicks`). Los extremos —el rango con que se pintó el mapa—
 * van siempre.
 */

import { useRef } from 'react';

import { buildGradientCss, type Colormap, sampleColormap } from './colormaps';
import {
  elegirTicks, extremosSePisen, fmtUsTick, MAX_MARCAS, type MarcaDeEscala,
} from './escalaT2';
import { useAncho } from './useAncho';


// ── Bandas de referencia para hueso cortical a 0.55 T ─────────────────────────
// Valores típicos derivados de:
//   - documentacion/contexto-mapas-t2-hmrGC.md  (§5 Etapa 5 referencia clínica)
//   - core/api_mapas_t2/src/relajacionTransversalMono.py  (TISSUE_RANGES_US)

export interface ReferenceBand {
  label: string;          // "Bound water (BW)"
  shortLabel: string;     // "BW"
  rangeUs: [number, number];
  description: string;    // texto del tooltip
  color: string;          // color del badge (hex sólido)
}

export const CORTICAL_REFERENCE_BANDS: ReferenceBand[] = [
  {
    label: 'Bound water (BW)',
    shortLabel: 'BW',
    rangeUs: [100, 500],
    description: 'Agua ligada al colágeno cortical. T2* muy corto.',
    color: '#7c3aed',  // violet-600
  },
  {
    label: 'Pore water (PW)',
    shortLabel: 'PW',
    rangeUs: [1_000, 3_000],
    description: 'Agua en poros canaliculares del hueso. T2* intermedio.',
    color: '#0891b2',  // cyan-600
  },
  {
    label: 'Cortical sano (mediana)',
    shortLabel: 'Cortical',
    rangeUs: [200, 700],
    description: 'Rango típico de la mediana T2* en corteza sana.',
    color: '#16a34a',  // green-600
  },
  {
    label: 'Marrow fat',
    shortLabel: 'Marrow',
    rangeUs: [30_000, 120_000],
    description: 'Grasa medular — contaminación si aparece en máscara cortical.',
    color: '#ea580c',  // orange-600
  },
];


// ── Componente ────────────────────────────────────────────────────────────────

interface Props {
  vminUs: number;
  vmaxUs: number;
  colormap: Colormap;
  /** Bandas a superponer. Default: cortical (CORTICAL_REFERENCE_BANDS). Pasar [] para ocultar. */
  bands?: ReferenceBand[];
  /** Mostrar leyenda de bandas debajo de la barra. */
  showLegend?: boolean;
  /** Altura de la barra de color en px. */
  height?: number;
  /** Título sobre la barra. */
  title?: string;
  /** Explicación de los extremos del colormap debajo de la barra (por defecto, sí). */
  mostrarAyuda?: boolean;
  /** Cuántos números caben como mucho sobre la barra, extremos incluidos. */
  maxMarcas?: number;
}

// Alto de la fila de números: raya + cifra.
const ALTO_FILA_NUMEROS = 18;

export default function T2ColorbarLegend({
  vminUs,
  vmaxUs,
  colormap,
  bands = CORTICAL_REFERENCE_BANDS,
  showLegend = true,
  height = 18,
  title,
  mostrarAyuda = true,
  maxMarcas = MAX_MARCAS,
}: Props) {
  const uiText = useUiText();
  const ref = useRef<HTMLDivElement>(null);
  const ancho = useAncho(ref);

  const min = Math.max(0, vminUs);
  const max = Math.max(min + 1, vmaxUs);
  const span = max - min;

  // Posición horizontal [0..1] de un valor en µs dentro de la barra
  const posOf = (us: number) => Math.max(0, Math.min(1, (us - min) / span));

  // Bandas visibles: las que tienen al menos parte dentro del rango activo
  const visibleBands = bands.filter(b => b.rangeUs[1] >= min && b.rangeUs[0] <= max);

  const ticks: MarcaDeEscala[] = elegirTicks(min, max, ancho, maxMarcas);
  // Barra muy estrecha: ni los dos extremos caben uno al lado del otro; el de
  // la derecha baja a una segunda fila.
  const apilado = extremosSePisen(min, max, ancho);

  const gradientCss = buildGradientCss(colormap);

  return (
    <div ref={ref} className="w-full">
      {title && (
        <p className="mb-1 text-xs font-semibold text-gray-600 dark:text-gray-300">
          {uiText(title)}
        </p>
      )}

      {/* Barra de color con bandas superpuestas */}
      <div className="relative w-full overflow-visible">
        {/* Gradiente principal */}
        <div
          className="w-full rounded-sm border border-gray-300 dark:border-navy-600"
          style={{ height: `${height}px`, background: gradientCss }}
          aria-label={uiText("Colorbar {{0}}", colormap)}
          role="img"
        />

        {/* Bandas: rectángulos translúcidos sobre la barra con borde sólido */}
        <div className="pointer-events-none absolute inset-0">
          {visibleBands.map((band) => {
            const left = posOf(band.rangeUs[0]) * 100;
            const right = posOf(band.rangeUs[1]) * 100;
            const width = right - left;
            if (width < 0.5) return null;
            // Tip arriba con label corto
            return (
              <div
                key={band.shortLabel}
                title={`${uiText(band.label)}: ${fmtUsTick(band.rangeUs[0])} – ${fmtUsTick(band.rangeUs[1])}\n${uiText(band.description)}`}
                style={{
                  position: 'absolute',
                  left:   `${left}%`,
                  width:  `${width}%`,
                  height: `${height}px`,
                  top: 0,
                  borderLeft:  `2px solid ${band.color}`,
                  borderRight:  `2px solid ${band.color}`,
                  borderTop:    `2px solid ${band.color}`,
                  borderBottom: `2px solid ${band.color}`,
                  boxSizing: 'border-box',
                  pointerEvents: 'auto',
                  cursor: 'help',
                }}
              >
                {/* Label corto debajo del marcador; más abajo va la fila de números */}
                {width > 4 && (
                  <span
                    className="absolute left-1/2 -translate-x-1/2 whitespace-nowrap text-[9px] font-bold"
                    style={{
                      top: `${height + 1}px`,
                      color: band.color,
                      textShadow: '0 1px 0 rgba(255,255,255,0.8)',
                    }}
                  >
                    {uiText(band.shortLabel)}
                  </span>
                )}
              </div>
            );
          })}
        </div>
      </div>

      {/* Rayas y números: en HTML, para que las cifras se lean igual a cualquier ancho */}
      <div
        className="relative"
        style={{
          height: apilado ? ALTO_FILA_NUMEROS * 2 : ALTO_FILA_NUMEROS,
          marginTop: visibleBands.length ? '14px' : '5px',
        }}
      >
        {ticks.map((t) => {
          const segundaFila = apilado && t.ancla === 'der';
          return (
            <span
              key={`${t.valor}`}
              className="absolute top-0 h-full w-0"
              style={{
                left: `${t.posicion * 100}%`,
                transform: t.ancla === 'izq' ? undefined : t.ancla === 'der' ? 'translateX(-100%)' : 'translateX(-50%)',
              }}
            >
              <span className="absolute left-0 top-0 h-[5px] w-px bg-gray-400 dark:bg-gray-500" />
              <span
                className={`absolute whitespace-nowrap font-mono text-[11px] leading-[13px] text-gray-600 dark:text-gray-300 ${
                  t.ancla === 'izq' ? 'left-0' : t.ancla === 'der' ? 'right-0' : 'left-0 -translate-x-1/2'
                }`}
                style={{ top: segundaFila ? ALTO_FILA_NUMEROS + 5 : 5 }}
              >
                {fmtUsTick(t.valor)}
              </span>
            </span>
          );
        })}
      </div>

      {/* Leyenda de bandas */}
      {showLegend && visibleBands.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-[10px] text-gray-600 dark:text-gray-400">
          {visibleBands.map((b) => (
            <span
              key={b.shortLabel}
              className="inline-flex items-center gap-1"
              title={uiText(b.description)}
            >
              <span
                className="inline-block h-2 w-3 rounded-sm"
                style={{ background: b.color }}
              />
              {uiText(b.label)}{' '}
              <span className="font-mono text-gray-400">
                ({fmtUsTick(b.rangeUs[0])}–{fmtUsTick(b.rangeUs[1])})
              </span>
            </span>
          ))}
        </div>
      )}

      {/* Mini-explicación de los extremos del colormap */}
      {mostrarAyuda && (
        <p className="mt-1.5 text-[10px] text-gray-500 dark:text-gray-400 leading-tight">
          {uiText("Izquierda")} <span className="inline-block h-2 w-3 align-middle rounded-sm"
            style={{ background: `rgb(${sampleColormap(colormap, 0).join(',')})` }} />
          {' '}{uiText("= T2* corto (tejido denso, agua ligada). Derecha")} <span className="inline-block h-2 w-3 align-middle rounded-sm"
            style={{ background: `rgb(${sampleColormap(colormap, 1).join(',')})` }} />
          {' '}{uiText("= T2* largo (agua libre, grasa).")}
        </p>
      )}
    </div>
  );
}
