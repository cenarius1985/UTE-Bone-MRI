'use client';

import { useUiText } from 'components/Language';
/**
 * KomaGuide — tarjeta colapsable con la explicación del flujo del Simulador KomaMRI.
 * Patrón visual idéntico a MapasT2Guide / TricomponentGuide.
 */

import { useState } from 'react';
import { MdExpandLess, MdExpandMore, MdMenuBook, MdOpenInNew } from 'react-icons/md';

import Card from 'components/card';

interface GuideStep {
  paso: string;
  titulo: string;
  desc: string;
}

const STEPS: GuideStep[] = [
  {
    paso: '1',
    titulo: 'Scanner',
    desc:
      'Define los parámetros del escáner (campo principal B0, gradiente máximo Gmax, ' +
      'slew rate Smax). Por defecto se usa el Scanner() estándar de KomaMRI.',
  },
  {
    paso: '2',
    titulo: 'Fantoma',
    desc:
      'Elige el objeto a simular (modelo numérico con mapas T1/T2/densidad de protones). ' +
      'Disponibles: cerebro 2D y 3D.',
  },
  {
    paso: '3',
    titulo: 'Secuencia',
    desc:
      'Selecciona una secuencia Pulseq .seq (las que genera el módulo de Secuencias UTE) ' +
      'o usa la secuencia EPI de ejemplo de KomaMRI.',
  },
  {
    paso: '4',
    titulo: 'Simular',
    desc:
      'Ejecuta la simulación de Bloch (CPU o GPU). Con GPU (NVIDIA) es mucho más rápida ' +
      'una vez compilados los kernels. Genera la señal cruda (k-space).',
  },
  {
    paso: '5',
    titulo: 'Resultados',
    desc:
      'Reconstruye la imagen (NUFFT) y explora el resultado. Todas las salidas se guardan ' +
      'por fecha en resultados/koma/ (señal .mat, imagen .mat/.png, metadata y log).',
  },
];

export default function KomaGuide() {
  const uiText = useUiText();
  const [open, setOpen] = useState(false);

  return (
    <Card extra="p-5">
      <button
        onClick={() => setOpen((o) => !o)}
        className="flex w-full items-center justify-between text-left"
      >
        <span className="flex items-center gap-2 text-base font-bold text-navy-700 dark:text-white">
          <MdMenuBook className="h-5 w-5" /> {uiText("¿Cómo funciona el simulador?")}
        </span>
        {open ? <MdExpandLess className="h-5 w-5" /> : <MdExpandMore className="h-5 w-5" />}
      </button>

      {open && (
        <div className="mt-4 flex flex-col gap-3">
          {STEPS.map((s) => (
            <div key={s.paso} className="flex gap-3">
              <div className="flex h-7 w-7 flex-shrink-0 items-center justify-center rounded-full bg-brand-500 text-sm font-bold text-white">
                {s.paso}
              </div>
              <div>
                <p className="text-sm font-semibold text-navy-700 dark:text-white">{uiText(s.titulo)}</p>
                <p className="text-sm text-gray-600 dark:text-gray-400">{uiText(s.desc)}</p>
              </div>
            </div>
          ))}

          <a
            href="https://juliahealth.org/KomaMRI.jl/stable/"
            target="_blank"
            rel="noopener noreferrer"
            className="mt-1 inline-flex items-center gap-1.5 text-sm font-medium text-brand-500 hover:underline"
          >
            {uiText("Documentación de KomaMRI")} <MdOpenInNew className="h-4 w-4" />
          </a>
        </div>
      )}
    </Card>
  );
}
