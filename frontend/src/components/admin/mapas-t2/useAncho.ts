/**
 * El ancho real de un elemento al dibujarse, y cada vez que cambia.
 *
 * Lo necesitan las piezas que dibujan con medidas exactas —la escala de color
 * (para saber cuántos números caben) y las gráficas SVG (para que el texto no
 * se estire al hacer la ventana más ancha o estrecha).
 *
 * `ancho` vale 0 hasta el primer dibujo. Sin `ResizeObserver` (pruebas sin
 * navegador) se mide una sola vez.
 */

import { useLayoutEffect, useState, type RefObject } from 'react';

export function useAncho(ref: RefObject<HTMLElement | null>): number {
  const [ancho, setAncho] = useState(0);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const medir = () => {
      const w = el.getBoundingClientRect().width;
      if (w > 0) setAncho(w);
    };
    medir();
    if (typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(medir);
    ro.observe(el);
    return () => ro.disconnect();
  }, [ref]);
  return ancho;
}
