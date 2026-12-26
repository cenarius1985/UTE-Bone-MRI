'use client';

import { useUiText } from 'components/Language';
/**
 * MapasT2Guide
 * ============
 * Tarjeta colapsable con la documentación completa del pipeline de mapas T2:
 * - Qué son los mapas T2*
 * - Modelo físico: mono Rician puro + variante mono+grasa partial-volume (0.55 T)
 * - Pipeline paso a paso (Etapas 2–8)
 * - Separación agua/grasa con hmrGC
 * - Interpretación clínica de los resultados
 * - Repositorios y referencias
 *
 * Nota: el modelo 3-componente fue retirado de este core (api_mapas_t2,
 * sesión 2026-05-19). Vive sólo en api_modelo_tricomponente / /admin/analisis-t2.
 *
 * Patrón visual idéntico a `/admin/secuencias-ute` (lista numerada de pasos
 * con descripción + bloque de código).
 */

import { useState } from 'react';
import { MdExpandLess, MdExpandMore, MdMenuBook, MdOpenInNew } from 'react-icons/md';

import Card from 'components/card';


interface GuideStep {
  paso: string;
  titulo: string;
  desc: string;
  code?: string;
  links?: { label: string; url: string }[];
}


const STEPS: GuideStep[] = [
  // ── 1. ¿Qué son los mapas T2*? ─────────────────────────────────────────────
  {
    paso: '1',
    titulo: '¿Qué es un mapa T2*?',
    desc:
      'Un mapa T2* es una imagen paramétrica donde el valor de cada píxel representa el tiempo ' +
      'de relajación transversal efectivo (T2*) del tejido en ese punto, expresado en microsegundos (µs).\n\n' +
      '• T2 corto (~100–500 µs) → tejido denso, hueso cortical compacto, agua ligada.\n' +
      '• T2 intermedio (~1–10 ms) → médula ósea, hueso trabecular.\n' +
      '• T2 largo (>10 ms) → tejido blando, grasa, líquido.\n\n' +
      'Importancia clínica: T2* es un biomarcador cuantitativo del contenido de agua y la microestructura ' +
      'del hueso. Cambios de pocos cientos de µs indican osteoporosis, microdaño cortical o desmineralización.',
    code: 'Decaimiento de la señal con el tiempo de eco TE:\n  M(TE) = S0 · exp(-TE / T2*)\n\nPara cada píxel se ajusta este modelo a los Ne ecos adquiridos y\nse extrae el T2* — un valor escalar por píxel.',
  },

  // ── 2. Modelo Rician + sqrt-of-mean-squared noise ─────────────────────────
  {
    paso: '2',
    titulo: 'Modelo físico: decaimiento Rician (no Gaussiano)',
    desc:
      'En imágenes de magnitud MRI el ruido NO es Gaussiano sino Rician: surge de la combinación de las ' +
      'partes real e imaginaria del k-space con ruido Gaussiano independiente. La media de la magnitud ' +
      'observada NO es la señal verdadera S(TE) — está sesgada hacia arriba por el ruido σ.\n\n' +
      'Por eso usamos el modelo "sqrt-of-mean-squared noise" que ajusta la MEDIA RICIANA en lugar del ' +
      'decaimiento exponencial puro:',
    code:
      'E[|M|](TE) = σ · sqrt(π/2) · L_½( -S(TE)² / (2σ²) )\n' +
      '           ≈ sqrt( S(TE)² + 2σ² )    (aproximación práctica)\n\n' +
      'donde:\n' +
      '  S(TE)  = S0 · exp(-TE / T2*)   ← decaimiento exponencial verdadero\n' +
      '  σ      = ruido global estimado del fondo de imagen\n' +
      '  L_½    = polinomio de Laguerre de orden 1/2 (función I0 / I1 de Bessel)\n\n' +
      'Implementado en src/relajacionTransversalMono.py.',
  },

  // ── 3. Modelo mono+grasa partial-volume a 0.55 T ─────────────────────────
  {
    paso: '3',
    titulo: 'Modelo mono + grasa partial-volume (0.55 T)',
    desc:
      'Cuando la corteza analizada incluye contaminación parcial de grasa medular, el mono Rician puro ' +
      'sesga el T2* hacia ARRIBA (subestima la velocidad de relajación del agua). A 0.55 T el desfase ' +
      'agua-grasa es Δf ≈ 82 Hz → la magnitud se cancela parcialmente cada ~6.1 ms y vuelve a estar en ' +
      'fase cada ~12.2 ms. Este patrón es modelable explícitamente:\n\n' +
      '• 4 parámetros libres: S0, T2_water, σ, fat_fraction (ff).\n' +
      '• 2 constantes físicas fijas a 0.55 T: T2_fat = 80 ms, Δf = 82 Hz.\n' +
      '• Identificabilidad de ff: requiere que TE_max ≥ 6.1 ms (al menos un cruce out-of-phase).\n\n' +
      'Genera además un mapa fat_fraction_map.npy útil para auditar la calidad de la segmentación cortical.',
    code:
      'S_complex(TE) = S0 · [ (1-ff) · exp(-TE/T2_w)\n' +
      '                     + ff   · exp(-TE/T2_f) · exp(i·2π·Δf·TE) ]\n\n' +
      '|S|² = S0² · [ (1-ff)²·exp(-2TE/T2_w)\n' +
      '             + ff²·exp(-2TE/T2_f)\n' +
      '             + 2(1-ff)·ff·exp(-TE/T2_w − TE/T2_f)·cos(2π·Δf·TE) ]\n\n' +
      'E[M(TE)] = rician_mean( |S|, σ )    ← magnitud Rician modelada\n\n' +
      'Cuando elegir cada modelo:\n' +
      '  • modelo = "mono"      → tejido sin grasa o ya separado (Etapa 7).\n' +
      '  • modelo = "mono-fat"  → magnitud cruda con agua+grasa coexistentes.\n\n' +
      'Nota: el modelo 3-componente (BW + PW + BM) NO existe en este core —\n' +
      'fue retirado en 2026-05-19 y vive sólo en /admin/analisis-t2.',
  },

  // ── 4. Pipeline general ───────────────────────────────────────────────────
  {
    paso: '4',
    titulo: 'Pipeline del flujo de trabajo (6 pasos)',
    desc:
      'En Segmentación cortical elige una máscara existente y pulsa Usar segmentación, o dibuja ambos contornos. La misma segmentación queda disponible en Análisis T2 → Sectores S0–S7 cuando coinciden sujeto, carpeta, alineación y reconstrucción. Nueva segmentación crea otra versión sin sustituir la anterior.',
    code:
      '1) Selección de reconstrucción  ← /api/v1/reconstructions\n' +
      '     Valida: bit-depth ≥ 16 y te_count ≥ 4 TEs distintos.\n' +
      '2) Alineación rígida ECC         ← /api/v1/align (POST)\n' +
      '     Corrige movimiento entre ecos; preserva uint16.\n' +
      '3) Segmentación cortical         ← /api/v1/segmentation/cortical (POST)\n' +
      '     Polígono EXTERNO − INTERNO = anillo cortical.\n' +
      '4) Cálculo T2 pixel-wise         ← /api/v1/t2-map/no-separation (POST)\n' +
      '     Selector de modelo:\n' +
      '       · "mono"      → Rician puro (3 params).\n' +
      '       · "mono-fat"  → Rician + contaminación grasa 0.55 T (4 params).\n' +
      '5) (Opcional) Separación agua/grasa hmrGC + T2 water + T2 fat (Etapa 7)\n' +
      '     SIEMPRE usa modelo "mono" — las series ya separadas tienen ff=0/1\n' +
      '     por construcción; "mono-fat" sería degenerado.\n' +
      '6) Visualización + stats + export Excel',
  },

  // ── 5. Alineación: por qué es obligatoria ─────────────────────────────────
  {
    paso: '5',
    titulo: 'Alineación: por qué ECC rígido',
    desc:
      'En UTE multi-eco el paciente puede moverse entre ecos consecutivos. Si los píxeles no están ' +
      'alineados, el ajuste pixel-wise mide T2* de tejidos distintos en cada eco → garbage.\n\n' +
      'Usamos ENHANCED CORRELATION COEFFICIENT (ECC) con transformación euclidiana (rotación + traslación):\n\n' +
      '• Rígida — no deforma la geometría del hueso.\n' +
      '• Sin interpolación bicúbica → preserva el rango dinámico uint16 (bicúbica introduce overshoot).\n' +
      '• Resultado: copias alineadas en magnitude_alineadas/ — los originales NUNCA se tocan.',
    code:
      'cv2.findTransformECC(\n' +
      '  templateImage = primer_eco,\n' +
      '  inputImage    = eco_i,\n' +
      '  motionType    = cv2.MOTION_EUCLIDEAN,\n' +
      '  criteria      = (COUNT+EPS, 5000, 1e-10),\n' +
      ')\n→ matriz 2×3 de rotación+traslación; se aplica con cv2.warpAffine\n  (INTER_LINEAR, BORDER_REFLECT) — sin pérdida de bit-depth.',
  },

  // ── 6. Segmentación cortical anular ──────────────────────────────────────
  {
    paso: '6',
    titulo: 'Segmentación cortical: anillo entre 2 polígonos',
    desc:
      'El hueso cortical es la pared TUBULAR del hueso. La médula ósea (bone marrow) ocupa el interior. ' +
      'Para aislar SÓLO el hueso cortical se dibujan 2 polígonos independientes:\n\n' +
      '• Polígono EXTERNO: contorno externo del hueso (frontera con tejido blando, periostio).\n' +
      '• Polígono INTERNO: contorno interno del hueso (frontera con la médula, endostio).\n\n' +
      'El backend rasteriza ambos como máscaras booleanas y aplica una resta booleana:',
    code:
      'mask_externo = cv2.fillPoly(zeros, [polygon_external], 1)\n' +
      'mask_interno = cv2.fillPoly(zeros, [polygon_internal], 1)\n\n' +
      'mask_cortical = (mask_externo > 0) ∧ ¬(mask_interno > 0)   ← ANILLO\n' +
      'mask_marrow   =  mask_interno > 0                           ← Médula (interior)\n\n' +
      'Validaciones (shapely):\n' +
      '  · ≥ 3 vértices por polígono\n' +
      '  · Interno estrictamente CONTENIDO en externo\n' +
      '  · Sin auto-intersección\n' +
      '  · Vértices consecutivos distintos (> 1 px)',
  },

  // ── 7. Separación agua/grasa con hmrGC ───────────────────────────────────
  {
    paso: '7',
    titulo: 'Separación agua/grasa con hmrGC (graph-cuts)',
    desc:
      'Cuando se activa "Incluir separación agua/grasa", se usa el método hmrGC ' +
      '(Hierarchical multi-resolution graph-cuts, Stelter et al. 2022). Resuelve el problema de ' +
      'separación química 6-pico de Karampinos con corrección de fieldmap B0 vía graph-cuts ' +
      'multi-resolución — más robusto que IDEAL convencional en hueso cortical (T2* muy corto).\n\n' +
      'Produce 5 mapas + 2 series por eco:',
    code:
      'water_complex.npy     ← imagen de agua (complejo)\n' +
      'fat_complex.npy       ← imagen de grasa (complejo)\n' +
      'df_hz.npy             ← fieldmap B0 (Hz) por píxel\n' +
      'R2s_s_inv.npy         ← R2* (s⁻¹) por píxel\n' +
      'PDFF_percent.npy      ← Proton Density Fat Fraction (%) por píxel\n' +
      'only_water/water_only_TE*.png  ← serie water por eco (normalización GLOBAL)\n' +
      'only_fat/fat_only_TE*.png      ← serie fat por eco (normalización GLOBAL)\n\n' +
      'Modelo de grasa: 6 picos de Karampinos\n' +
      '  freqs_ppm = [-3.80, -3.40, -2.60, -1.94, -0.39, 0.60]\n' +
      '  rel_amps  = [0.087, 0.693, 0.128, 0.004, 0.039, 0.048] (normalizados a Σ=1)',
    links: [
      {
        label: 'Repositorio hmrGC (BMRRgroup/fieldmapping-hmrGC)',
        url: 'https://github.com/BMRRgroup/fieldmapping-hmrGC',
      },
      {
        label: 'Paper: Stelter et al., IEEE TMI 2022, DOI 10.1109/TMI.2022.3180302',
        url: 'https://ieeexplore.ieee.org/document/9788478',
      },
    ],
  },

  // ── 8. Cálculo pixel-wise sobre máscara cortical ─────────────────────────
  {
    paso: '8',
    titulo: 'Cálculo T2 pixel-wise (mono Rician / mono+grasa)',
    desc:
      'Para cada píxel dentro de mask_cortical ∩ valid_mask (SNR-filter):\n\n' +
      '1. Se toma el vector M[Ne] de magnitud a través de los TEs (Ne ecos).\n' +
      '2. Se ajusta el modelo seleccionado (mono Rician o mono+grasa Rician) ' +
      'con scipy.optimize.curve_fit.\n' +
      '3. Se extraen los parámetros y sus errores estándar (diagonal de la covarianza).\n' +
      '4. Se acumulan en mapas (Ny, Nx) float32 — NaN fuera de la máscara.\n\n' +
      'Los píxeles que no convergen quedan como NaN con flag converged_map[y,x]=False.\n' +
      'El modelo "mono-fat" produce además fat_fraction_map.npy con ff ∈ [0, 0.5].',
    code:
      '# Modelo "mono" (3 params)\n' +
      'def rician_mean(TE, S0, T2s, sigma):\n' +
      '    s = S0 * np.exp(-TE / T2s)\n' +
      '    x = s**2 / (4*sigma**2);  two_x = s**2 / (2*sigma**2)\n' +
      '    return sigma * sqrt(π/2) * ((1+two_x)*i0e(x) + two_x*i1e(x))\n\n' +
      '# Modelo "mono-fat" (4 params: agrega fat_fraction)\n' +
      'def modelo_mono_grasa(TE, S0, T2_w, ff, sigma,\n' +
      '                     T2_fat=80_000, Δf=82.0):\n' +
      '    TE_s = TE * 1e-6                          # µs → s\n' +
      '    ew, ef = np.exp(-TE/T2_w), np.exp(-TE/T2_fat)\n' +
      '    mag_sq = ((1-ff)**2)*ew**2 + (ff**2)*ef**2 \\\n' +
      '           + 2*(1-ff)*ff*ew*ef*np.cos(2π*Δf*TE_s)\n' +
      '    return rician_mean(S0 * np.sqrt(mag_sq), sigma)\n\n' +
      'params, cov = curve_fit(model, TE, M, p0=p0, bounds=bounds)\n' +
      'T2_std = sqrt(diag(cov)[1])',
  },

  // ── 9. Visualización: overlay sobre anatomía ─────────────────────────────
  {
    paso: '9',
    titulo: 'Visualización: overlay color sobre la anatomía',
    desc:
      'El mapa T2* (.npy float32 con NaN fuera de la corteza) se superpone sobre la imagen anatómica ' +
      'del PRIMER TE (donde el hueso cortical es más visible). El color del overlay indica la velocidad ' +
      'de relajación:\n\n' +
      '• Violeta/azul oscuro (viridis bajo) → T2* CORTO → píxel decae RÁPIDO → tejido denso.\n' +
      '• Amarillo (viridis alto) → T2* LARGO → píxel decae LENTO → mayor contenido de agua libre.\n\n' +
      'Los píxeles fuera del anillo cortical se muestran en gris (anatomía pura). Los controles del ' +
      'visor permiten ajustar vmin/vmax, alfa y colormap sin recalcular el ajuste — el overlay se ' +
      'regenera in-place vía POST /t2-map/{id}/overlay.',
    code:
      'overlay[mask] = α · viridis( (T2 - vmin) / (vmax - vmin) )\n' +
      '              + (1-α) · anatomia_gris[mask]\n\n' +
      'Default: vmin = percentil 5,  vmax = percentil 95,  alpha = 0.65',
  },

  // ── 10. Interpretación clínica + repositorios ────────────────────────────
  {
    paso: '10',
    titulo: 'Interpretación clínica y repositorios',
    desc:
      'La comparación lado-a-lado de los 3 mapas (Total | Water | Fat) sobre la MISMA máscara cortical ' +
      'permite separar contribuciones a la señal:\n\n' +
      '• T2* Total — refleja la mezcla de todos los compartimentos. Es el biomarcador principal de ' +
      'la microestructura cortical. Valores típicos en cortical sano: 200–700 µs. Con modelo "mono-fat" ' +
      'el T2* reportado es ya el T2 del AGUA (T2_w), descontaminado del sesgo de grasa partial-volume.\n' +
      '• T2* Water — descontamina la influencia de la grasa intratrabecular. Más sensible al ' +
      'contenido real de agua estructural (bound water vs pore water).\n' +
      '• T2* Fat — caracteriza la grasa adyacente o intracortical. T2* largo y homogéneo es esperable; ' +
      'valores anómalos pueden indicar contaminación o artefacto de movimiento residual.\n\n' +
      'Cambios de T2_total entre estudios > 100 µs (o > 15%) son potencialmente significativos. ' +
      'Comparar SIEMPRE histogramas y medianas — la mediana es más robusta que la media ante outliers.\n\n' +
      'Lectura del fat_fraction_map (cuando se eligió modelo "mono-fat"):\n' +
      '• ff < 5%  — corteza limpia, T2_water altamente confiable.\n' +
      '• 5–15% — contaminación moderada esperable, T2_water sigue siendo robusto.\n' +
      '• 15–30% — revisar la segmentación cortical (Etapa 4): el polígono interno puede estar ' +
      'incluyendo médula.\n' +
      '• > 30% — el píxel es predominantemente médula; reducir el ROI o excluir esos píxeles.\n\n' +
      'Códigos y librerías usadas (todos open-source):',
    code:
      '─── Backend ───\n' +
      '• FastAPI + uvicorn         — API REST asíncrona\n' +
      '• OpenCV (cv2)              — alineación ECC + I/O de PNG 16-bit\n' +
      '• NumPy + SciPy             — ajuste curve_fit + álgebra lineal\n' +
      '• shapely                   — validación geométrica de polígonos\n' +
      '• Pillow (PIL)              — escritura de PNG 16-bit modo "I;16"\n' +
      '• openpyxl                  — export Excel multi-hoja\n' +
      '• hmrGC (BMRRgroup)         — separación agua/grasa con graph-cuts\n' +
      '• PyMaxflow                 — solver de min-cut/max-flow (back-end de hmrGC)\n' +
      '• matplotlib (Agg)          — overlay viridis + colorbar\n\n' +
      '─── Módulos científicos en src/ ───\n' +
      '• relajacionTransversalMono.py — Rician mono + extensión mono+grasa 0.55 T\n' +
      '  (4 params: S0, T2_water, σ, ff; Δf=82 Hz, T2_fat=80 ms, cancel. 6.1 ms)\n' +
      '• utils_relajacion.py          — rician_mean, modelo_sqrt_ruido (C-V)\n' +
      '• alineacion_imagenes.py       — ECC + métricas de desplazamiento (C-V)\n' +
      '• roi_utils.py                 — validación de coordenadas (C-V)\n' +
      '  (El modelo 3-componente vive sólo en /admin/analisis-t2)',
    links: [
      {
        label: 'hmrGC — Hierarchical Multi-Resolution Graph-Cuts',
        url: 'https://github.com/BMRRgroup/fieldmapping-hmrGC',
      },
      {
        label: 'Paper hmrGC — Stelter et al. IEEE TMI 2022 (DOI 10.1109/TMI.2022.3180302)',
        url: 'https://ieeexplore.ieee.org/document/9788478',
      },
      {
        label: 'PyPulseq (generación de secuencias UTE)',
        url: 'https://github.com/imr-framework/pypulseq',
      },
      {
        label: 'Modelo Karampinos 6-pico (fat spectrum)',
        url: 'https://doi.org/10.1002/mrm.22099',
      },
      {
        label: 'PyMaxflow (Boykov-Kolmogorov min-cut)',
        url: 'https://github.com/pmneila/PyMaxflow',
      },
    ],
  },

  // ── 11. Colorbar interactiva con bandas anatómicas ──────────────────────
  {
    paso: '11',
    titulo: 'Colorbar interactiva con bandas anatómicas',
    desc:
      'Debajo de cada overlay (Total / Water / Fat) aparece una barra de escala que mapea ' +
      'cada color del colormap a un valor T2* en µs/ms — para que la imagen sea legible sin ' +
      'recurrir a la tabla numérica.\n\n' +
      'Características:\n\n' +
      '• Render 100% client-side con CSS `linear-gradient` + SVG para ticks. No depende del ' +
      'backend → aparece desde el primer momento, sin necesidad de apretar "Aplicar".\n\n' +
      '• Ancho exactamente igual al de la imagen renderizada — un ResizeObserver mide el ' +
      'box del <img> después de aplicar `max-h-[60vh]` y replica ese ancho en la barra. ' +
      'Match pixel-perfect incluso en responsive.\n\n' +
      '• vmin/vmax efectivos = input del usuario > p5/p95 reales del slot (vía ' +
      'GET /t2-map/{id}/stats al mount) > defaults razonables. La escala arranca alineada al ' +
      'histograma real de cada mapa.\n\n' +
      '• Ticks numéricos auto-elegidos en pasos "redondos" (potencias de 10), formato µs si ' +
      '< 1 ms y ms si ≥ 1 ms.\n\n' +
      '• BANDAS ANATÓMICAS superpuestas con borde sólido coloreado — sirven para leer la ' +
      'imagen en términos de tipo de tejido sin saberse los rangos de memoria:\n\n' +
      '    🟪 BW   (Bound water)        100 – 500 µs       agua ligada a colágeno cortical\n' +
      '    🟦 PW   (Pore water)         1000 – 3000 µs     agua en poros canaliculares\n' +
      '    🟩 Cortical (mediana sana)   200 – 700 µs       rango típico T2* cortical\n' +
      '    🟧 Marrow fat                30 – 120 ms        grasa medular (contaminación)\n\n' +
      '• Toggle "Bandas anatómicas" en los controles globales para ocultarlas si distraen.\n\n' +
      '• Tooltip al hover sobre cada banda con descripción completa y rango exacto.\n\n' +
      '• Mini-explicación de los extremos del colormap: swatch del color extremo izquierdo ' +
      '(T2 corto = tejido denso) y derecho (T2 largo = agua libre/grasa).\n\n' +
      '• Cambio de colormap (viridis ↔ magma ↔ turbo…) actualiza la leyenda INSTANTÁNEAMENTE; ' +
      'el overlay subyacente sigue mostrando el colormap viejo hasta apretar "Aplicar" (es ' +
      'render costoso del backend). Esto permite explorar la escala sin re-generar el PNG.',
    code:
      'frontend/src/components/admin/mapas-t2/\n' +
      '  ├── colormaps.ts            ← 6 colormaps × 11 stops RGB + helpers gradient/sample\n' +
      '  ├── T2ColorbarLegend.tsx     ← componente leyenda SVG + bandas anatómicas\n' +
      '  └── T2OverlayViewer.tsx      ← integra leyenda con ancho == imagen renderizada\n' +
      '\n' +
      'CÓMO LEER UN PÍXEL DEL OVERLAY:\n' +
      '\n' +
      '  1. Mirar su color en la imagen.\n' +
      '  2. Encontrar ese color en la barra de abajo.\n' +
      '  3. Ver qué banda anatómica lo cubre.\n' +
      '\n' +
      '  Ejemplo: pixel violeta oscuro en una corteza →\n' +
      '    está cerca del extremo izquierdo de viridis →\n' +
      '    cae en la banda BW (Bound water, 100-500 µs) →\n' +
      '    es agua ligada al colágeno, T2* muy corto → tejido denso.',
    links: [
      {
        label: 'matplotlib colormaps (referencia visual)',
        url: 'https://matplotlib.org/stable/users/explain/colors/colormaps.html',
      },
      {
        label: 'documentacion/context-llm-mapas-t2.md §18 — diseño de la colorbar',
        url: '#',
      },
    ],
  },

  // ── 12. Pre-análisis con IA opcional ──────────────────────────────────────
  {
    paso: '12',
    titulo: 'Pre-análisis con IA opcional',
    desc:
      'Debajo de la tabla comparativa Total/Water/Fat aparece la tarjeta morada ' +
      '"Pre-análisis con IA" que genera una interpretación textual automatizada de las ' +
      'métricas — pensada como complemento rápido para el investigador, no como diagnóstico.\n\n' +
      'Cómo funciona:\n\n' +
      '• El frontend arma un prompt con CONTEXTO (paciente, reconstrucción, segmentation_id, ' +
      'modelos por mapa) + la TABLA COMPLETA en markdown con marcas ⚠ sobre valores absurdos ' +
      '+ un PRE-CHEQUEO DE ANOMALÍAS computado en el cliente. Lo manda al servicio ' +
      '/api/llm/api/v1/analyze/stream.\n\n' +
      '• El proveedor activo recibe el texto del análisis. Configúralo en Modelo de IA. El servidor elegido ' +
      'devuelve el texto streaming token-a-token.\n\n' +
      '• Persistencia transparente: cache_key = "cmp:" + t2_id + ":" + t2w_id + ":" + t2f_id. ' +
      'Volver al mismo trío de mapas restaura el análisis sin re-generar (mediante el ' +
      'endpoint GET /history del api_llm).\n\n' +
      '• Botón "Actualizar análisis": fuerza nueva generación con job_id nuevo. La cache ' +
      'devuelve siempre el más reciente.\n\n' +
      '• Botón "Editar": abre un textarea con el texto actual para corregir alucinaciones o ' +
      'agregar notas. Al guardar (PUT /api/v1/analyze/{job_id}/response) sobreescribe el ' +
      'texto y marca metadata.json con `edited: true, edited_at, edited_by`. Chip verde ' +
      '"Editado por humano" reemplaza al texto crudo.\n\n' +
      'Detección preventiva de anomalías (banderita amarilla ANTES de generar):\n\n' +
      '• t2_mean_us > 1e9 → overflow numérico (T2 → ∞).\n' +
      '• Valor exactamente == 200000 → saturación contra el upper bound del optimizador.\n' +
      '• media >> 5× mediana → outliers extremos degradan el promedio.\n' +
      '• R² < 0.5 → modelo mono no describe la señal — sugerir mono-fat.\n' +
      '• t2_std_us = NaN → distribución degenerada.\n' +
      '• n_fitted/n_cortical < 70% → muchos píxeles no convergieron.\n\n' +
      'Las anomalías se inyectan textualmente en el prompt (sección "PRE-CHEQUEO DE ' +
      'ANOMALÍAS NUMÉRICAS"). El system prompt del backend obliga al modelo a reportarlas ' +
      'como artefactos numéricos, NO como hallazgos fisiológicos.\n\n' +
      'Costo y latencia (GPU 8GB): ~400 tokens input + ~300 output → 5-15 s. Sin GPU ' +
      '(CPU only): 30-90 s. Cache hit (re-cargar análisis previo): instantáneo.',
    code:
      'FLUJO DE 1 GENERACIÓN\n' +
      '\n' +
      '  click [Analizar con IA] (deshabilitado mientras la tabla no cargó)\n' +
      '       │\n' +
      '       ▼\n' +
      '  buildMapasT2Prompt(comparison, meta)\n' +
      '    + buildMapasT2Context(comparison, meta)\n' +
      '       │\n' +
      '       ▼\n' +
      '  POST /api/llm/api/v1/analyze/stream\n' +
      '    Body: { prompt, context, params:{temperature:0.2,max_tokens:800} }\n' +
      '       │\n' +
      '       ▼  (event: token | event: done | event: error)\n' +
      '  tokens en pantalla en vivo\n' +
      '       │\n' +
      '       ▼\n' +
      '  backend → response.txt + metadata.json + context.json + Parse(AnalisisLLM)\n' +
      '       │\n' +
      '       ▼\n' +
      '  state = cached  →  botones: [Editar] [Actualizar análisis]\n' +
      '\n' +
      'LOOKUP EN CARGA INICIAL\n' +
      '\n' +
      '  GET /api/llm/api/v1/history\n' +
      '       ?source=core:mapas-t2\n' +
      '       &consumer_ref=cmp:t2_<id>:t2w_<id>:t2f_<id>\n' +
      '       &limit=1\n' +
      '       │\n' +
      '       ▼\n' +
      '  items.length > 0  →  GET /api/v1/analyze/{job_id}  →  state = cached\n' +
      '  items.length == 0 →  state = idle (botón "Analizar con IA")',
    links: [
      {
        label: 'Configurar Ollama o LM Studio',
        url: '/admin/settings/llm',
      },
      {
        label: 'Ollama — runtime local para LLMs GGUF',
        url: 'https://ollama.com/',
      },
      {
        label: 'documentacion/context-llm-analisis.md — fachada api_llm',
        url: '#',
      },
      {
        label: 'documentacion/context-llm-mapas-t2.md — integración mapas-t2 + edición',
        url: '#',
      },
    ],
  },
];


export default function MapasT2Guide() {
  const uiText = useUiText();
  const [open, setOpen] = useState(false);

  return (
    <Card extra="w-full overflow-hidden">
      <button
        onClick={() => setOpen((v) => !v)}
        className="w-full flex items-center justify-between px-5 py-4 text-left hover:bg-gray-50 dark:hover:bg-navy-700 transition-colors"
      >
        <div className="flex items-center gap-2.5">
          <MdMenuBook className="h-5 w-5 text-brand-500 flex-shrink-0" />
          <span className="text-base font-bold text-navy-700 dark:text-white">
            {uiText("Documentación de uso")}
          </span>
          <span className="text-xs text-gray-400 font-normal hidden sm:inline">
            {uiText("— Modelo físico, pipeline, hmrGC, colorbar interactiva, pre-análisis IA")}
          </span>
        </div>
        <div className="flex items-center gap-1.5 flex-shrink-0 text-brand-500">
          <span className="text-xs font-medium">{open ? uiText("Ocultar") : uiText("Ver guía")}</span>
          {open ? <MdExpandLess className="h-5 w-5" /> : <MdExpandMore className="h-5 w-5" />}
        </div>
      </button>

      {open && (
        <div className="px-5 pb-5 border-t border-gray-100 dark:border-navy-600">
          <ol className="flex flex-col gap-4 mt-4">
            {STEPS.map(({ paso, titulo, desc, code, links }) => (
              <li key={paso} className="flex gap-4">
                <div className="flex-shrink-0 flex h-8 w-8 items-center justify-center rounded-full bg-brand-500 text-white text-sm font-bold">
                  {paso}
                </div>
                <div className="flex flex-col gap-1.5 pt-0.5 min-w-0 flex-1">
                  <p className="font-semibold text-navy-700 dark:text-white text-sm">
                    {uiText(titulo)}
                  </p>
                  <p className="text-sm text-gray-500 leading-relaxed whitespace-pre-line">
                    {uiText(desc)}
                  </p>
                  {code && (
                    <pre className="bg-gray-50 dark:bg-navy-700 rounded-lg px-3 py-2 text-xs font-mono text-gray-600 dark:text-gray-300 whitespace-pre-wrap leading-relaxed overflow-x-auto">
                      {uiText(code)}
                    </pre>
                  )}
                  {links && links.length > 0 && (
                    <ul className="mt-1 flex flex-col gap-1">
                      {links.map((l) => (
                        <li key={l.url}>
                          <a
                            href={l.url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1 text-xs font-medium text-brand-600 hover:underline dark:text-brand-300"
                          >
                            <MdOpenInNew className="h-3.5 w-3.5" />
                            {uiText(l.label)}
                          </a>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </li>
            ))}
          </ol>
        </div>
      )}
    </Card>
  );
}
