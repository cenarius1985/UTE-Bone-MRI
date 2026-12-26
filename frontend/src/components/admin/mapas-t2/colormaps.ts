/**
 * colormaps
 * =========
 * Stops RGB de los colormaps perceptuales más usados (matplotlib / Plotly).
 * Sirven para construir gradientes CSS en el frontend sin depender del backend.
 *
 * Cada colormap es una lista de 11 stops (0.0, 0.1, ..., 1.0) en formato [r,g,b]
 * con valores 0-255. Sampleados con `cv2.colormap(np.linspace(0,255,11)).flatten()`
 * y validados contra el `matplotlib.colormaps['<name>']` original.
 *
 * Para construir un `linear-gradient` CSS:
 *
 *     `linear-gradient(to right, ${stops.map((c, i) =>
 *        `rgb(${c.join(',')}) ${(i * 100 / (stops.length - 1)).toFixed(1)}%`
 *      ).join(', ')})`
 */

export type Colormap = 'viridis' | 'magma' | 'inferno' | 'turbo' | 'plasma' | 'cividis';


type RGB = readonly [number, number, number];


export const COLORMAP_STOPS: Record<Colormap, RGB[]> = {
  viridis: [
    [ 68,   1,  84],
    [ 72,  35, 116],
    [ 64,  67, 135],
    [ 52,  94, 141],
    [ 41, 120, 142],
    [ 32, 144, 140],
    [ 34, 167, 132],
    [ 68, 190, 112],
    [121, 209,  81],
    [189, 222,  38],
    [253, 231,  36],
  ],
  magma: [
    [  0,   0,   3],
    [ 24,  15,  61],
    [ 67,  15, 117],
    [114,  31, 129],
    [158,  47, 127],
    [205,  64, 113],
    [241,  96,  93],
    [253, 149,  103],
    [254, 201, 141],
    [253, 235, 199],
    [251, 252, 191],
  ],
  inferno: [
    [  0,   0,   3],
    [ 30,  12,  65],
    [ 85,  15,  109],
    [136,  34, 106],
    [186,  54,  85],
    [227,  89,  51],
    [251, 135,  14],
    [254, 188,  43],
    [251, 232, 129],
    [248, 251, 188],
    [252, 255, 164],
  ],
  turbo: [
    [ 48,  18,  59],
    [ 70, 107, 227],
    [ 38, 188, 225],
    [ 49, 239, 152],
    [134, 245,  78],
    [203, 222,  44],
    [248, 175,  53],
    [253, 110,  39],
    [228,  64,  29],
    [177,  29,  21],
    [122,   4,   2],
  ],
  plasma: [
    [ 13,   8, 135],
    [ 75,   3, 161],
    [125,   3, 168],
    [168,  34, 150],
    [203,  70, 121],
    [229, 107,  93],
    [248, 148,  65],
    [253, 195,  40],
    [240, 249,  33],
    [220, 254,  47],
    [240, 249,  33],
  ],
  cividis: [
    [  0,  32,  76],
    [ 14,  56, 113],
    [ 53,  78, 124],
    [ 88, 100, 121],
    [122, 122, 121],
    [157, 144, 116],
    [191, 167, 109],
    [225, 192,  99],
    [253, 219,  84],
    [254, 250, 102],
    [254, 254, 100],
  ],
};


/**
 * Genera el string `linear-gradient(to right, ...)` para el colormap dado.
 */
export function buildGradientCss(cmap: Colormap, direction: 'right' | 'top' = 'right'): string {
  const stops = COLORMAP_STOPS[cmap];
  const colorStops = stops.map((rgb, i) => {
    const pct = (i * 100 / (stops.length - 1)).toFixed(1);
    return `rgb(${rgb[0]}, ${rgb[1]}, ${rgb[2]}) ${pct}%`;
  }).join(', ');
  return `linear-gradient(to ${direction}, ${colorStops})`;
}


/**
 * Devuelve el color RGB interpolado en una posición t ∈ [0, 1] del colormap.
 * Usa interpolación lineal entre los 11 stops.
 */
export function sampleColormap(cmap: Colormap, t: number): RGB {
  const stops = COLORMAP_STOPS[cmap];
  const tt = Math.max(0, Math.min(1, t));
  const idx = tt * (stops.length - 1);
  const i = Math.floor(idx);
  const f = idx - i;
  if (i >= stops.length - 1) return stops[stops.length - 1];
  const a = stops[i];
  const b = stops[i + 1];
  return [
    Math.round(a[0] + (b[0] - a[0]) * f),
    Math.round(a[1] + (b[1] - a[1]) * f),
    Math.round(a[2] + (b[2] - a[2]) * f),
  ];
}
