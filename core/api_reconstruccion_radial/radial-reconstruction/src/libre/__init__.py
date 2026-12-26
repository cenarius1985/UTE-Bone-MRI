"""
Módulo «libre» — reconstrucción de k-spaces INYECTABLES con configuración
declarada desde el frontend o propuesta por el asistente LLM.

(PRD 09, vault MRI-US-DATACEF). Piezas:
  cargar_kspace.py  — npy/h5/mat + mapeo de ejes (roles) + orden C/F + dtype
  trayectorias.py   — generadores (cartesiana/radial-GA/espiral) + detector
  fingerprint.py    — huella determinista del dato (para el asistente y la UI)
  asistente.py      — cliente llm-api → propuesta JSON validada (sin LangChain)
  coordinador_libre.py — dispatch: cartesiano→fft/sense (módulo cartesiano);
                      no-cartesiano→núcleo radial (adjoint+Pipe+Walsh, CS, SENSE)

Canon interno: array con ejes NOMBRADOS en orden fijo
[kx, ky, kz, bobina, slice, frame] (los ausentes quedan en 1). Sobre el canon
cada motor toma lo que necesita:
  cartesiano → matriz [ky, bobina, kx, slice·kz, frame]
  no-cart.  → [bobina, muestra, frame] + trayectoria (muestras, 2) en [-π, π]
"""
