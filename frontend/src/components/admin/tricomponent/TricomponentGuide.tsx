'use client';

import { useUiText } from 'components/Language';
/**
 * TricomponentGuide
 * =================
 * Tarjeta colapsable con la documentación completa del pipeline de análisis
 * tricomponente T2* ROI-based:
 *  - Modelo de señal (Rician + 3-componente cortical)
 *  - 4 modelos de ajuste (LS Mono / MLE Mono / LSQ 3-Comp+CS / MLE 3-Comp+CS)
 *  - Pipeline ROI con 3 regiones (TEJIDO + MÉDULA + RUIDO)
 *  - Incertidumbre paramétrica (Hessiana → bootstrap fallback)
 *  - Interpretación clínica
 *  - Repositorios y referencias
 *
 * Mismo patrón visual que /admin/secuencias-ute y /admin/mapas-t2.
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
  {paso:'A',titulo:'Elegir ROI y conservar los píxeles',
    desc:'Selecciona el sujeto y la reconstrucción. En Mis ROI elige las etiquetas de tejido, médula y ruido o guarda los dibujos nuevos. Revisa si la ROI es exclusiva de la reconstrucción o compartida. Para cambiar parámetros sin modificar el dibujo usa Variar parámetros con las mismas ROI. En el historial puedes reabrir un lote completo de una reconstrucción si conserva las coordenadas originales.'},
  {paso:'B',titulo:'Franjas continuas dentro de una ROI clásica',
    desc:'En Franjas, elige una sola ROI por barrido. Cada ROI conserva su ángulo, sus dos límites y el número de franjas mientras el panel esté abierto. Solo se envía la ROI activa. Cada zona conectada se ajusta por separado. En Capas corticales, selecciona una reconstrucción alineada y una segmentación cerrada de Mapas T2. Elige de 1 a 20 capas y marca las que quieras analizar. C1 empieza en el periostio. La última termina en el endostio. Cada capa reúne toda la circunferencia a una profundidad relativa similar. Se estima con la distancia al exterior dividida por la suma de las distancias al exterior y a la médula, en píxeles. Una capa fina puede contener pocos píxeles o quedar vacía. Aumentar el número de capas no aumenta la resolución.'},
  {paso:'C',titulo:'Reloj cortical y segmentación compartida',
    desc:'Activa las imágenes alineadas de una reconstrucción y elige Sectores S0–S7. Usa una segmentación de Mapas T2 o dibuja los contornos externo e interno aquí. Al confirmar se guardan la cortical y la médula para ambos módulos. Marca uno o varios sectores. Cada sector conserva su número. La médula superpuesta orienta el dibujo. Para el ajuste se usan las ROI de referencia elegidas en el análisis.'},
  {paso:'D',titulo:'Motor complejo en Julia y ejecuciones por ROI',
    desc:'Activa Comparar motor complejo de Julia. Se requiere cortical, banda libre, señal compleja, médula y al menos ocho TE distintos. Comprueba los límites en µs y el campo en teslas. Si activas B₀ por píxel se necesita un mapa hmrGC compatible. El espectro de seis picos depende del campo. La frecuencia simple de grasa corresponde al modo de un pico.'},
  {paso:'E',titulo:'Repetir y comparar',
    desc:'Escribe de 1 a 50 en Ejecuciones por ROI. Con 20 ejecuciones y 4 arranques, cada ROI usa 80 arranques. El máximo es 256. Se repite el ajuste complejo con distintos inicios y los mismos ecos, fase y píxeles. La primera ejecución es la referencia. Abre Repeticiones para ver resultados individuales y cuartiles de las ejecuciones convergentes. La dispersión entre ejecuciones describe al optimizador. Para incertidumbre de parámetros revisa también el perfil y la sensibilidad.'},
  {paso:'F',titulo:'Fiabilidad por componente y conjunta',
    desc:'Abre cada celda de ligada, poro o grasa para ver qué controles incumple. Se comprueban el perfil por ambos lados, el intervalo local, la dispersión entre arranques, la amplitud y la sensibilidad de ese tiempo a frecuencia y ecos. Convergencia y campo son controles comunes. El criterio complejo conjunto original se mantiene sin cambios y puede discrepar con los individuales. En el reloj espacial el tiempo de grasa se comparte y se exige amplitud local y medular. Las celdas sin evaluación de registros antiguos quedan vacías en Excel.'},
  {paso:'G',titulo:'Cómo interpretar la fiabilidad a 0,55 T',
    desc:'El criterio complejo evalúa las dos aguas, perfiles por ambos lados, amplitudes, separación, campo, consenso, variación de frecuencia y retirada de cada eco. El umbral predeterminado de cambio del 20 % es configurable. Un intervalo local estrecho puede coexistir con un perfil abierto. La fiabilidad combinada también exige el criterio de magnitud. Estos indicadores son controles experimentales. No se han validado aquí umbrales clínicos de hueso a 0,55 T.'},
  {paso:'H',titulo:'Comparar uno y seis picos de grasa',
    desc:'Activa el motor complejo y Comparar uno y seis picos. Comprueba el campo y la frecuencia de un pico. El modelo de seis picos fija las posiciones relativas y los pesos. En el banco puedes elegir por separado el espectro generado. La predicción de cada eco se ajusta desde cero con los demás ecos. Compara cortical y médula por separado y revisa los tiempos, los intervalos, los perfiles y los controles de ambas aguas. El mejor error predictivo no demuestra por sí solo que cada pico sea identificable.'},
  {paso:'I',titulo:'Calibrar los pesos de grasa con la médula',
    desc:'En Espectro de grasa elige Seis picos · pesos individuales desde médula. La posición de cada línea se mantiene fija. Los pesos se estiman en la médula de esa reconstrucción y se comparten entre sectores. La DE previa regula cuánto pueden cambiar respecto al espectro fijo. Usa Comparar para ver la predicción de ecos y las dos aguas con ambos modelos. La incertidumbre local incluye los pesos. Reajustar los seis pesos permite variar el espectro en cada punto del perfil y en el óptimo de referencia. Si se desactiva, quedan fijos. Al terminar una reconstrucción con al menos ocho ecos complejos se prepara B₀ después de la alineación. Marcar la corrección verifica la serie y recupera el mapa si falta. Puedes seguir el estado junto al selector. Cuando la cobertura es insuficiente, el análisis calcula B₀ sobre la unión de ROI del lote y lo reutiliza con los mismos ecos y coordenadas. Con hmrGC se corrigen diferencias dentro de cada región y se usa su mediana como ancla de campo. Una DE de 0 desactiva el ancla y mantiene la corrección por píxel. El simulador interactivo utiliza el campo conocido. Revisa los avisos de B₀ y tiempos en el límite antes de interpretar la asignación.'},
  {paso:'J',titulo:'Identificar el ancla medular',
    desc:'En el bicomponente de magnitud se comparan las dos asignaciones de agua y grasa contra la fase medular cuando está disponible. La grasa puede decaer antes que el agua. Una fase ambigua excluye el bicomponente del ancla. Sin fase, el T2* largo es una convención histórica y la identidad de la grasa queda indeterminada. En el motor complejo se estima el T2* de grasa compartido con la cortical. Comprueba por separado los valores de calibración y del ajuste conjunto.'},
  // ── 1. ¿Qué es el análisis tricomponente T2*? ──────────────────────────────
  {
    paso: '1',
    titulo: '¿Qué es el análisis tricomponente T2*?',
    desc:
      'El análisis resume la señal de los píxeles de cada ROI. La selección espacial y la reconstrucción afectan al resultado. El motor complejo usa la fase y compara sus resultados con los ajustes de magnitud. ' +
      'Se obtienen 4 ajustes simultáneos por estudio:\n' +
      '• LS Mono           — referencia baseline (mono-exp Rician sqrt-noise).\n' +
      '• MLE Mono          — Marrow Prior (mono-exp Rician con T2 médula fijado).\n' +
      '• LSQ 3-Comp+CS     — 3 componentes least-squares con chemical shift de grasa.\n' +
      '• MLE 3-Comp+CS     — 3 componentes con likelihood Rician completo (más robusto en alta σ).\n\n' +
      'Aplicable a 4 tipos de tejido: cortical, médula, tejido blando, grasa.',
    code:
      'Salida principal por modelo:\n' +
      '  T2*           ± std        (µs)   ← valor del ajuste con barra de error\n' +
      '  S0            ± std               ← amplitud inicial\n' +
      '  sigma         ± std               ← ruido Rician ajustado\n' +
      '  R²                                ← bondad de ajuste\n' +
      '  RMSE                              ← error cuadrático medio\n' +
      '  fracciones    (sólo 3-comp)       ← f_bw + f_pw + f_bm = 1',
  },

  // ── 2. Modelo Rician — fórmula exacta ─────────────────────────────────────
  {
    paso: '2',
    titulo: 'Modelo físico: media Rician (no Gaussian)',
    desc:
      'En imágenes de magnitud MRI el ruido gaussiano complejo (canales real/imaginario) se transforma ' +
      'en ruido Rician al calcular |S|. Esto introduce un sesgo positivo crítico para hueso cortical, ' +
      'donde la señal decae rápidamente al piso de ruido σ·√(π/2).\n\n' +
      'La media Rician se calcula con funciones de Bessel escaladas (i0e/i1e) para evitar overflow:\n\n' +
      'Referencias: Gudbjartsson & Patz, MRM 1995; Henkelman, Med Phys 1985.',
    code:
      '──── Media Rician ────────────────────────────────────────\n' +
      'E[M] = σ·√(π/2) · exp(-x) · [(1+2x)·I₀(x) + 2x·I₁(x)]\n' +
      '\n' +
      '  donde:\n' +
      '    M     = magnitud observada\n' +
      '    ν     = señal determinista (sin ruido)\n' +
      '    σ     = ruido por canal\n' +
      '    x     = ν² / (4σ²)\n' +
      '    I₀,I₁ = Bessel modificadas de orden 0 y 1\n' +
      '\n' +
      '──── Implementación numérica (utils_relajacion.py) ───────\n' +
      'x = signal² / (4·σ²)\n' +
      'two_x = signal² / (2·σ²)\n' +
      'E[M] = σ·√(π/2) · [(1 + two_x)·i0e(x) + two_x·i1e(x)]',
  },

  // ── 3. Modelo de 3 componentes en hueso cortical ─────────────────────────
  {
    paso: '3',
    titulo: 'Modelo 3-componente con Chemical Shift (3-Comp+CS)',
    desc:
      'El modelo representa dos componentes acuosas y una de grasa. La asignación ligada/poro depende de la separación estimada y debe contrastarse con la incertidumbre. La expresión simplificada de un pico se muestra abajo. El motor complejo también permite seis picos, fase y campo B₀.',
    code:
      '──── Modelo de señal compleja con CS ─────────────────────\n' +
      'S(TE) = S0 · [ f_bw · exp(-TE/T2_bw)\n' +
      '             + f_pw · exp(-TE/T2_pw)\n' +
      '             + f_bm · exp(-TE/T2_bm) · exp(-j·2π·Δf·TE) ]\n' +
      '\n' +
      'donde:\n' +
      '  T2_bw  Agua corta, interpretada como ligada según el modelo\n' +
      '  T2_pw  Agua larga, interpretada como agua de poro\n' +
      '  T2_bm  Componente con desplazamiento químico\n' +
      '  Δf     Frecuencia relativa grasa-agua en el modo de un pico\n' +
      '  f_bw + f_pw + f_bm = 1\n' +
      '\n' +
      'La magnitud observada es |S(TE)| con bias Rician aplicado.',
  },

  // ── 4. Ajuste LS / MLE — diferencia de funciones de costo ────────────────
  {
    paso: '4',
    titulo: 'LS vs MLE: dos funciones de costo',
    desc:
      'Ambos métodos minimizan algo distinto:\n\n' +
      '• Least-Squares (LS / LSQ): minimiza la suma de cuadrados de residuos en el espacio de magnitud, ' +
      'corregido por el bias Rician (compara contra E[M] = rician_mean(pred, σ), NO contra pred crudo).\n' +
      'Es rápido y robusto pero asume implícitamente ruido Gaussiano.\n\n' +
      '• Maximum Likelihood Estimation (MLE): maximiza el log-likelihood Rician completo. Más correcto ' +
      'estadísticamente cuando σ es grande comparado con la señal (bajo SNR). Usa la PDF Rician exacta:',
    code:
      '──── LSQ con corrección Rician ─────────────────────────────\n' +
      'min_θ  Σᵢ (Mᵢ − E[M | θ, TEᵢ])²\n' +
      '\n' +
      '──── MLE Rician (log-likelihood) ───────────────────────────\n' +
      'min_θ  −Σᵢ log p(Mᵢ | θ, TEᵢ)\n' +
      '\n' +
      'con la PDF Rician:\n' +
      '  p(M|ν,σ) = (M/σ²) · exp(-(M²+ν²)/(2σ²)) · I₀(M·ν/σ²)\n' +
      '\n' +
      '──── Implementación ───────────────────────────────────────\n' +
      'LSQ → scipy.optimize.curve_fit (Levenberg-Marquardt)\n' +
      'MLE → scipy.optimize.minimize (BFGS / L-BFGS-B)',
  },

  // ── 5. Incertidumbre paramétrica (Hessiana → bootstrap) ──────────────────
  {
    paso: '5',
    titulo: 'Incertidumbre paramétrica: Hessiana → bootstrap fallback',
    desc:
      'Para cada parámetro ajustado (T2*, S0, σ, fracciones) se reporta una desviación estándar ' +
      'con la estrategia robusta `_hessian_nll` + bootstrap:\n\n' +
      '1. **Vía Hessiana** (primer intento): la matriz de covarianza asintótica = inverso de la Hessiana ' +
      'del log-likelihood en el óptimo. Aproximada por diferencias finitas con steps relativos.\n\n' +
      '2. **Bootstrap fallback** (cuando la Hessiana falla — N=30 réplicas): genera datos sintéticos ' +
      'añadiendo ruido Rician al modelo ajustado y re-ajusta. La std muestral de los 30 ajustes da el error.\n\n' +
      'Esta estrategia se aplica a los 4 modelos (LS Mono / MLE Mono / LSQ 3-Comp+CS / MLE 3-Comp+CS).',
    code:
      '──── Vía Hessiana ──────────────────────────────────────────\n' +
      'H_ij = ∂²(−log L)/∂θᵢ∂θⱼ   (calculada con scipy.optimize.approx_fprime)\n' +
      'Σ    = H⁻¹                  (cov asintótica)\n' +
      'std  = √diag(Σ)\n' +
      '\n' +
      '──── Bootstrap (N=30) ─────────────────────────────────────\n' +
      'for k in range(30):\n' +
      '    M_bootstrap = rician_sample(rician_mean(pred, σ), σ)\n' +
      '    θ_k         = fit(TE, M_bootstrap)\n' +
      '    samples.append(θ_k)\n' +
      'std = np.std(samples, axis=0)',
  },

  // ── 6. Pipeline: selección → ROI → análisis ──────────────────────────────
  {
    paso: '6',
    titulo: 'Comprobar la serie antes de ajustar',
    desc: 'Comprueba el algoritmo, la corrección de fase en M2 y el estado de alineación. Revisa los TE y la posición de las máscaras. Al comparar reconstrucciones comprueba que coincidan las coordenadas, la referencia medular y los ecos.',
  },
  {
    paso: '7',
    titulo: 'Tejido, médula y ruido',
    desc: 'El tejido contiene la señal de interés. La ROI de médula aporta una referencia independiente. La ROI de ruido permite estimar el ruido de magnitud. Revisa las tres sobre la misma reconstrucción. El motor complejo exige que cortical y médula sean disjuntas. Si la ROI se guardó en otro espacio, comprueba la alineación antes de reutilizarla.',
  },
  {
    paso: '8',
    titulo: 'Referencia medular y bandas libres',
    desc: 'En el ajuste de magnitud puedes usar un ancla medular medida o fija según la configuración. En el ajuste complejo se estiman conjuntamente las señales cortical y medular. Comprueba los límites que trae el perfil guardado. Un resultado repetido exactamente en el techo o el suelo indica que el límite puede estar condicionando el ajuste. No lo interpretes como un tiempo fisiológico observado.',
  },

  // ── 9. Visualización + plot_data persistido ──────────────────────────────
  {
    paso: '9',
    titulo: 'Visualización: 4 curvas + barras de error + persistencia Plotly',
    desc:
      'El gráfico Plotly muestra:\n' +
      '• Puntos experimentales con barras de error (STD del tejido por TE).\n' +
      '• 4 curvas de ajuste superpuestas (una por modelo), cada una con su propio T2* ± std en la leyenda.\n' +
      '• La fracción de cada componente (sólo 3-comp) en las cards laterales.\n' +
      '• Estadísticas: R², Pearson, Spearman, RMSE, NLL por modelo.\n\n' +
      'TODA la información necesaria para renderizar el gráfico se serializa en `plot_data_json` y se ' +
      'persiste en el doc Parse — al reabrir un análisis histórico, el gráfico se re-renderiza sin ' +
      'recalcular el ajuste (modelo Pydantic T2StarPlotData).',
    code:
      '──── Estructura de plot_data_json ─────────────────────────\n' +
      '{\n' +
      '  "te_us":      [...],          # vector experimental\n' +
      '  "te_fit_us":  [...],          # vector denso para las curvas suaves\n' +
      '  "signal":     [...],\n' +
      '  "signal_std": [...],\n' +
      '  "fits": [\n' +
      '    {"name": "Mono",            "y": [...], "color": "#..."},\n' +
      '    {"name": "MLE-Mono",        "y": [...]},\n' +
      '    {"name": "3-Comp-CS",       "y": [...]},\n' +
      '    {"name": "MLE-3-Comp-CS",   "y": [...]}\n' +
      '  ],\n' +
      '  "metrics": [\n' +
      '    {"name": "Mono",  "T2_us": 412.3, "T2_std_us": 18.7, "R2": 0.998, ...},\n' +
      '    ...\n' +
      '  ]\n' +
      '}',
  },

  // ── 10. Interpretación + repositorios ────────────────────────────────────
  {
    paso: '10',
    titulo: 'Límites de la interpretación y referencias',
    desc: 'Compara LSQ y MLE en el mismo conjunto de ecos. Revisa residuos, ruido, ajuste en los límites y posible volumen parcial. Una fracción de señal aislada no permite diagnosticar pérdida de matriz ni inferir porosidad sin validación independiente en el campo y secuencia usados.',
    links: [
      {
        label: 'Gudbjartsson & Patz — "The Rician distribution of noisy MRI data" (MRM 1995)',
        url: 'https://doi.org/10.1002/mrm.1910340618',
      },
      {
        label: 'Du et al. — UTE imaging of cortical bone water (NMR Biomed 2008)',
        url: 'https://doi.org/10.1002/nbm.1283',
      },
      {
        label: 'Horch et al. — T2 distributions of cortical bone water (MRM 2012)',
        url: 'https://doi.org/10.1002/mrm.23131',
      },
      {
        label: 'scipy.optimize.curve_fit (Levenberg-Marquardt)',
        url: 'https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.curve_fit.html',
      },
      {
        label: 'PyPulseq — generación de secuencias UTE',
        url: 'https://github.com/imr-framework/pypulseq',
      },
      {
        label: 'Repositorio del proyecto (claude-flow)',
        url: 'https://github.com/ruvnet/claude-flow',
      },
    ],
  },

  // ── 11. Pre-análisis con IA opcional ──────────────────────────────────────
  {
    paso: '11',
    titulo: 'Preanálisis con IA',
    desc: 'Si el servicio de IA está disponible, úsalo para resumir los datos del análisis. Comprueba sus afirmaciones frente a la señal, las ROI, los parámetros del modelo y los resultados numéricos. Los avisos de rangos históricos son orientativos. No constituyen referencias fisiológicas validadas para 0,55 T ni sustituyen la revisión del investigador.',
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
        label: 'documentacion/context-llm-analisis-t2.md — integración tricomponente + edición',
        url: '#',
      },
    ],
  },

  // ── 12. Modo alternativo: TEJIDO por decaimiento rápido (Mapa T2) ─────────
  {
    paso: '12',
    titulo: 'Modo "Mapa T2" — TEJIDO por decaimiento rápido (sólo cortical)',
    desc:
      'En una sola reconstrucción alineada, la opción manual permite reutilizar los contornos compartidos o guardar otros nuevos. Seleccionar los píxeles de decaimiento más rápido modifica la población analizada. Compara con la máscara completa y registra el percentil elegido. Un decaimiento rápido por sí solo no identifica el tipo de agua.\n\n' +
      'Se elige con el toggle "ROI clásica / ⚡ Mapa T2" en el paso 3. Sub-flujo del modo Mapa T2:\n\n' +
      '1. **Segmentar el cortical** sobre la imagen ALINEADA, con dos métodos:\n' +
      '   • Manual — 2 polígonos (externo + interno = anillo cortical).\n' +
      '   • Metaheurístico — segmentación automática con TODAS las opciones del módulo de segmentación ' +
      '(HBA/GWO/…, Kapur/Otsu/Tsallis, dimensión, ROI opcional, recorte robusto), elegir nivel del hueso ' +
      'y refinar (rellenar / suavizar).\n' +
      '2. **T2 por píxel** sobre la máscara (mono-Rician, reutiliza el motor de /admin/mapas-t2).\n' +
      '3. **Slider de %** (default 20%, editable): ordena los píxeles por T2 y toma el P% más rápido, ' +
      'con un overlay que muestra dónde caen. 100% = todos (baseline).\n' +
      '4. **Dibujar MÉDULA + RUIDO** y lanzar el MISMO análisis tri-componente.\n\n' +
      'IMPORTANTE (correctitud): todo corre en el espacio de la imagen ALINEADA (magnitude_alineadas), ' +
      'porque ahí se calcula el T2 por píxel; el análisis fuerza usar_alineadas=true en este modo.\n\n' +
      'CAVEAT (sesgo): seleccionar por T2 corto reduce la grasa POR CONSTRUCCIÓN → la fracción de grasa ' +
      'depende de P (no es intrínseca). Para comparar entre sujetos, fija P; el Excel registra ' +
      'percentil / umbral_T2 / n_píxeles y exporta también la fila baseline (P=100%).',
    code:
      '──── Flujo de datos (modo Mapa T2) ────────────────────────\n' +
      'segmentar cortical (manual polígonos | metaheurístico)\n' +
      '   │  (metaheurístico → api_segmentacion)\n' +
      '   ▼\n' +
      'GET  /api/segmentacion/.../mask/{id}/coords   → coords de la máscara\n' +
      '   ▼\n' +
      'POST /api/mapas-t2/.../pixel-analysis {coords|polygons}\n' +
      '   ▼  (ajuste T2 por píxel, 1 vez, cacheado)\n' +
      'GET  /api/mapas-t2/.../pixel-analysis/{id}/select?percentile=20\n' +
      '   ▼  → píxeles del P% más rápido + overlay\n' +
      'POST /api/tricomponent/.../analysis\n' +
      '     rois: [ {tipo:"pixeles", nombre:"TEJIDO", pixels:[[x,y]...]},\n' +
      '             {tipo:"circulo", nombre:"MEDULA", ...},\n' +
      '             {tipo:"circulo", nombre:"RUIDO",  ...} ]\n' +
      '   ▼\n' +
      'mismo ajuste 3-Comp-CS → resultados + Excel\n' +
      '\n' +
      '──── Excel de post-proceso (columnas nuevas) ─────────────\n' +
      '  fraccion_agua (bw+pw) · fraccion_grasa (bm)\n' +
      '  modo_tejido · seleccion_percentil · seleccion_umbral_t2_us\n' +
      '  seleccion_n_pixeles · seleccion_source_id\n' +
      '  (export por paciente = 1 fila por corrida → fast-decay vs baseline)\n' +
      '\n' +
      '──── Vista previa como carrusel de la serie ──────────────\n' +
      'El selector de reconstrucción muestra la serie completa (todos los TEs)\n' +
      'como carrusel (flechas / teclado ← →, miniaturas) para inspeccionar si el\n' +
      'paciente se movió entre ecos y decidir si activar la alineación ECC.',
  },
];


export default function TricomponentGuide() {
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
            {uiText("— ROI guardadas · franjas · S0–S7 · Julia y fase · repeticiones · fiabilidad a 0,55 T · Rician, MLE/LSQ e IA")}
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
