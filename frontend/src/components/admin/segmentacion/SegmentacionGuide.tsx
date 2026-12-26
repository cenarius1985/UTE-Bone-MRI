'use client';

import { useUiText } from 'components/Language';
/**
 * SegmentacionGuide
 * =================
 * Tarjeta colapsable con la documentación del módulo de segmentación ósea con
 * algoritmos metaheurísticos. Mismo patrón visual que /admin/mapas-t2 y
 * /admin/analisis-t2 (menú de documentación arriba del flujo).
 */

import { useState } from 'react';
import { MdExpandLess, MdExpandMore, MdMenuBook } from 'react-icons/md';

import Card from 'components/card';

interface Step {
  paso: string;
  titulo: string;
  desc: string;
}

const STEPS: Step[] = [
  {
    paso: '1',
    titulo: 'Fuente de imagen (Reconstrucción UTE o DICOM)',
    desc:
      'Dos fuentes: (a) RECONSTRUCCIÓN UTE — la primera imagen de la serie radial, buena ' +
      'para cuantificar pero de menor contraste estructural; (b) IMAGEN DICOM cargada en ' +
      'registro-paciente (categoría «Imágenes»): un localizer 2D (se usa directo) o una ' +
      'secuencia T1 3D (se elige eje axial/coronal/sagital y el corte). El DICOM es T1 de ' +
      'alta calidad estructural y su PixelSpacing sale del header → área y grosor en mm ' +
      'sin ingresar FOV/Nx (puede ser anisótropo en coronal/sagital). La imagen 16-bit se ' +
      'normaliza internamente a 8-bit sólo para la umbralización — el original no se modifica.',
  },
  {
    paso: '2',
    titulo: 'Región de interés (ROI) + segmentación metaheurística',
    desc:
      'Dibuja un polígono para que el algoritmo segmente SÓLO esa región (clave en ' +
      'imágenes radiales ruidosas). Los límites del espacio de búsqueda se auto-ajustan ' +
      'al rango real de intensidades del ROI usando un percentil robusto que EXCLUYE ' +
      'píxeles aislados (spikes/artefactos). Algoritmos: TSO, HBA, BES, GWO, HHO, CSA, ' +
      'WOA, SCSO. Funciones objetivo: Kapur, Otsu, Tsallis. La dimensión = nº de umbrales ' +
      '(clases = dimensión + 1).',
  },
  {
    paso: '3',
    titulo: 'Selección del nivel del hueso',
    desc:
      'La segmentación produce dim+1 niveles (clases de intensidad). Haz click en la ' +
      'imagen del nivel que corresponde al hueso cortical. Puedes combinar varios niveles.',
  },
  {
    paso: '4',
    titulo: 'Refinar: rellenar huecos + suavizar bordes',
    desc:
      'Ajusta los parámetros y previsualiza el efecto antes de confirmar. RELLENO ' +
      '(connectedComponents): tapa píxeles aislados dentro de la banda ósea, preservando ' +
      'la cavidad medular. SUAVIZADO (apertura + mediana + approxPolyDP): aliza bordes ' +
      'difusos. Kernels más altos recortan más — usa valores bajos para no truncar una ' +
      'buena segmentación. Puedes aplicar uno, ambos o ninguno, y deshacer.',
  },
  {
    paso: '5',
    titulo: 'Medición de grosor con la cruz',
    desc:
      'Centra una cruz en la cavidad medular. En los 4 brazos se mide la distancia entre ' +
      'el borde interno y el externo del hueso cortical. El grosor en mm se obtiene con ' +
      'pixel_spacing = FOV / Nx (que ingresas tú, igual que en mapas-t2). Se exporta a Excel.',
  },
  {
    paso: '5b',
    titulo: 'Medición de grosor con perfiles perpendiculares al borde (Ct.Th)',
    desc:
      'Tercer modo del paso 5, que NO usa la máscara: mide la intensidad de la imagen original. ' +
      '(1) Dibujas un rectángulo de trabajo que abarque el tramo de borde cortical y parte del lado ' +
      'claro; en rojo ves los píxeles por debajo del umbral, con su histograma, para elegirlo. ' +
      '(2) Marcas un punto claro pegado al borde: el borde se rastrea en ambos sentidos (regla de ' +
      'continuidad de test.m) y en cada línea se traza un perfil perpendicular al borde. ' +
      '(3) El grosor es la distancia entre los dos cruces del umbral a lo largo del perfil ' +
      '(interpolación sub-píxel, en mm). (4) Si quieres, recortas el tramo con las líneas amarillas. ' +
      'La vista previa se recalcula sola con cada cambio y nada se guarda hasta que apretes ' +
      '"Guardar medición". Resultado: media de todos los válidos, media de los N menores (la ' +
      'estadística de test.m) o mediana, más un valor comparable con test.m y tres gráficos ' +
      '(grosor a lo largo del borde, distribución, perfil de intensidad). El tamaño de píxel es el ' +
      'del .dcm; las imágenes que no lo traen (UTE) lo piden a mano (FOV ÷ matriz). Todos los ' +
      'parámetros están a la vista con sus límites y quedan registrados en la medición, junto con ' +
      'su overlay, su figura y su Excel.',
  },
  {
    paso: 'M',
    titulo: 'Modo manual (alternativa a la metaheurística)',
    desc:
      'Tras elegir la reconstrucción puedes activar el modo MANUAL: dibujas dos polígonos ' +
      'sobre la primera imagen — el contorno EXTERNO del hueso y el INTERNO (frontera con ' +
      'la médula), igual que en mapas-t2. El sistema rasteriza con cv2.fillPoly y crea ' +
      'directamente una máscara confirmada (cortical = externo − interno; médula = interno), ' +
      'saltándose algoritmos y refinado. Desde ahí, el área y el grosor se miden igual que ' +
      'en el modo metaheurístico (los dos modos convergen en las mismas mediciones).',
  },
  {
    paso: 'A',
    titulo: 'Cálculo de área (cortical + médula)',
    desc:
      'En el panel de Mediciones ingresas FOV (mm) y Nx (puntos por rayo) UNA sola vez — el ' +
      'mismo valor alimenta el área y el grosor. El área del hueso cortical (la máscara) y ' +
      'de la médula ósea (la cavidad interior) se calcula como px × (FOV/Nx)², mostrándose ' +
      'en px, mm² y cm² con preview reactivo. El botón "Calcular y guardar" persiste el área ' +
      'y la incorpora al Excel y al historial.',
  },
];

export default function SegmentacionGuide() {
  const uiText = useUiText();
  const [open, setOpen] = useState(false);
  return (
    <Card extra="p-4 mb-3">
      <button
        onClick={() => setOpen((o) => !o)}
        className="flex w-full items-center justify-between text-left"
      >
        <span className="flex items-center gap-2 font-semibold text-navy-700 dark:text-white">
          <MdMenuBook className="h-5 w-5 text-brand-500" />
          {uiText("Documentación · Segmentación ósea (metaheurística y manual)")}
        </span>
        {open ? <MdExpandLess className="h-5 w-5" /> : <MdExpandMore className="h-5 w-5" />}
      </button>

      {open && (
        <div className="mt-3 space-y-3">
          {STEPS.map((s) => (
            <div key={s.paso} className="rounded-md border border-gray-200 p-3 dark:border-navy-600">
              <div className="mb-1 flex items-center gap-2">
                <span className="flex h-6 w-6 items-center justify-center rounded-full bg-brand-500 text-xs font-bold text-white">
                  {s.paso}
                </span>
                <span className="font-medium text-navy-700 dark:text-white">{uiText(s.titulo)}</span>
              </div>
              <p className="text-sm leading-relaxed text-gray-600 dark:text-gray-300">{uiText(s.desc)}</p>
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}
