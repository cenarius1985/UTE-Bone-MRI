# MRITwixTools.jl

### Siemens VD/VE reconstruction

For fresh VD/VE reads, MRITwixTools.jl 0.1.1 decodes the complex samples in acquisition order.
Radial scans use the last measurement. Cartesian scans use the image measurement selected
by the metadata reader. Python twixtools still reads the protocol and slice positions.
The Julia worker verifies the selected scan offsets and physical coil order.
Previously extracted arrays bypass the reader. For compatibility, set
`DIIA_TWIX_READER=native` in the reconstruction service environment and recreate it.
The existing non-joint radial fallback to Python is recorded in `rawdata_source`.

Run `docker compose exec reconstruction-api python tests-code/test_twix_reader.py`
to check synthetic signal values, orientation, repeated lines and coil IDs.
The reader test works on CPU. GPU reconstruction still requires CUDA.

### Reconstrucción Siemens VD/VE

Al leer archivos VD/VE nuevos, MRITwixTools.jl 0.1.1 decodifica las muestras complejas en orden de adquisición.
Las radiales usan la última medición. En cartesianas se usa la medición de imagen elegida
por el lector de metadatos. Python twixtools sigue leyendo el protocolo y la posición de los cortes.
Julia verifica las posiciones de los perfiles seleccionados y el orden físico de las bobinas.
Los datos ya extraídos omiten el lector. Para usar el lector anterior, configura
`DIIA_TWIX_READER=native` en el entorno del servicio de reconstrucción y vuelve a crearlo.
En radiales sin reconstrucción conjunta, el uso del lector alternativo de Python queda registrado en `rawdata_source`.

Ejecuta `docker compose exec reconstruction-api python tests-code/test_twix_reader.py`
para verificar la señal sintética, la orientación, las líneas repetidas y los identificadores de bobina.
La prueba del lector funciona en CPU. La reconstrucción en GPU requiere CUDA.
