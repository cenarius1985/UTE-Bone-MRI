[English](README.md) · [Español](README.es.md) · [PRD ES/EN](docs/PRD-i18n.md)

> [!WARNING]
> **Solo para investigación.** MRI-US es software de código abierto en fase experimental. No debe utilizarse para diagnóstico, tratamiento ni decisiones clínicas. Los mapas, ajustes y textos de IA requieren validación independiente. No publiques datos de pacientes, credenciales ni archivos de adquisición.
>
> **Research use only.** Not for diagnosis, treatment or clinical decision-making. [MIT License](LICENSE) · [Componentes de terceros](THIRD_PARTY.md)

<div align="center">

<sub>RESONANCIA MAGNÉTICA &nbsp; / &nbsp; ADQUISICIÓN UTE &nbsp; / &nbsp; BAJO CAMPO</sub>

<h1>MRI-US &nbsp;·&nbsp; BDat</h1>

<strong>De la señal compleja al análisis T2<sup>*</sup> del hueso cortical</strong>

<p>Reconstrucción multieco, mapas cuantitativos y análisis reproducibles por región.</p>

<p>
  <img alt="Julia" src="https://img.shields.io/badge/Julia-6B4C9A?style=flat-square&amp;logo=julia&amp;logoColor=white">
  <img alt="CUDA.jl" src="https://img.shields.io/badge/CUDA.jl-48752C?style=flat-square&amp;logo=nvidia&amp;logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-00796B?style=flat-square&amp;logo=fastapi&amp;logoColor=white">
  <img alt="Next.js" src="https://img.shields.io/badge/Next.js-182235?style=flat-square&amp;logo=nextdotjs">
  <img alt="Docker Compose" src="https://img.shields.io/badge/Docker_Compose-115DA8?style=flat-square&amp;logo=docker&amp;logoColor=white">
</p>

<a href="#inicio"><b>Inicio rápido</b></a> &nbsp; · &nbsp;
<a href="#flujo"><b>Flujo de trabajo</b></a> &nbsp; · &nbsp;
<a href="docs/PRD.md"><b>Índice de PRD</b></a> &nbsp; · &nbsp;
<a href="docs/runbooks/"><b>Guías técnicas</b></a> &nbsp; · &nbsp;
<a href="#operacion"><b>Operación</b></a>

</div>

---

<table>
<tr>
<td width="33%" valign="top"><b>01 &nbsp; Reconstruir</b><br><br>Extrae RawData y compara CS, SENSE, RSS, M2 y métodos experimentales. Conserva la fase para el ajuste complejo.</td>
<td width="33%" valign="top"><b>02 &nbsp; Localizar</b><br><br>Alinea los ecos, prepara B₀ y reutiliza las segmentaciones de cortical y médula entre módulos compatibles.</td>
<td width="33%" valign="top"><b>03 &nbsp; Medir</b><br><br>Compara ajustes por ROI, franja o sector. Revisa la incertidumbre de cada componente y la fiabilidad conjunta.</td>
</tr>
</table>

El cálculo científico usa Julia y, en las rutas compatibles, CUDA.jl. FastAPI coordina los servicios y Next.js presenta el panel. Parse Server y MongoDB conservan el historial. Los archivos científicos y la biblioteca SQLite de ROI se guardan en volúmenes locales.

<a id="inicio"></a>

## Inicio rápido

[Windows x64 · Beta 4](https://github.com/cenarius1985/UTE-Bone-MRI/releases/download/windows-v0.1.0-beta.4/MRI-US-Docker.exe) · [SHA-256](https://github.com/cenarius1985/UTE-Bone-MRI/releases/download/windows-v0.1.0-beta.4/MRI-US-Docker.exe.sha256)

**Windows x64** · [Instalador y servidor Docker](windows/README.es.md). [Descargar el ejecutable](https://github.com/cenarius1985/UTE-Bone-MRI/releases/tag/windows-v0.1.0-beta.4). El ejecutable utiliza Docker Engine en WSL2, selecciona el perfil NVIDIA cuando está disponible y genera credenciales propias en una instalación nueva.

**IA opcional** · En [Modelo de IA](http://localhost:5770/admin/settings/llm) selecciona Ollama o LM Studio. Guarda la URL, prueba la conexión y activa un modelo de tu servidor. El proyecto incluye la pasarela HTTP y no instala modelos de lenguaje. Comprueba el destino antes de enviar datos de investigación.

Para la instalación manual usa Docker Engine con Compose v2. Para ejecutar rutas GPU necesitas una GPU NVIDIA y acceso a ella desde Docker. Revisa la [configuración de CPU y GPU](docs/runbooks/actualizacion-gpu-cpu.md) antes de elegir el motor.

```bash
git clone -b test https://github.com/cenarius1985/UTE-Bone-MRI.git
cd UTE-Bone-MRI
```

Para preproducción elige la rama `preprod`. Copia `.env.example` a `.env.local` y sustituye los marcadores con la configuración de tu entorno antes de iniciar los servicios.

<details>
<summary><b>Variables de configuración y entrada de datos</b></summary>

Consulta [docker-compose.yml](docker-compose.yml) para revisar todas las variables y los volúmenes. Este ejemplo muestra las claves principales. Sustituye los marcadores por valores propios.

```dotenv
MONGO_ROOT_USER=<usuario>
MONGO_ROOT_PASSWORD=<contraseña>
MONGO_DB=mri_db
PARSE_APP_ID=<id_aplicacion>
PARSE_MASTER_KEY=<clave_privada>
NEXT_PUBLIC_PARSE_APP_ID=<mismo_id_aplicacion>
NEXT_PUBLIC_PARSE_JS_KEY=<clave_javascript>
NEXT_PUBLIC_PARSE_SERVER_URL=http://localhost:5770/api/parse/
```

Mantén las credenciales privadas fuera de Git y de las variables públicas del navegador. Para la entrada radial por carpeta, agrupa los archivos de una adquisición con su trayectoria compatible.

```text
resultados/reconstruccion_radial/data/
└── estudio_demo/
    ├── meas_MID00001_FID00123_UTE_TE30us.dat
    ├── meas_MID00002_FID00124_UTE_TE60us.dat
    ├── …
    └── ktraj_data.npz
```

</details>

```bash
docker compose --env-file .env.local config --quiet
docker compose --env-file .env.local up -d --build
docker compose --env-file .env.local ps
```

Abre el [panel local](http://localhost:5770/) cuando los servicios estén disponibles. La primera ejecución de Julia puede tardar más por la compilación.

<a id="flujo"></a>

## Idioma de la interfaz

El lanzador de Windows sugiere español o inglés al abrir por primera vez. Usa **EN / ES** en la barra superior o al iniciar sesión. El navegador recordará tu elección. El cambio se aplica al registro, las reconstrucciones, la segmentación, los mapas T2, el análisis por ROI, el simulador, el banco de pruebas, los informes web y los ajustes. Cambiar el idioma no ejecuta una reconstrucción.

Los catálogos se incluyen en la aplicación. La terminología científica sigue en revisión. Las notas, los resultados de IA, los archivos existentes, algunos mensajes de servicios y las exportaciones generadas en el servidor pueden conservar el idioma original. Consulta la [cobertura y las pruebas](docs/qa/i18n-review.md).

**Integración continua.** Los tres trabajos de backend usan Julia 1.11.9 en CPU y Python 3.11. El flujo carga el entorno Julia de cada servicio antes de ejecutar las pruebas. Mapas T2 conserva su carácter informativo.

## Flujo de trabajo

| Etapa | Panel local | Qué comprobar |
| --- | --- | --- |
| 01 | [Secuencias UTE](http://localhost:5770/admin/secuencias-ute) · [KomaMRI](http://localhost:5770/admin/koma-simulador) | Tiempos de eco, trayectoria y geometría de adquisición. |
| 02 | [Radial](http://localhost:5770/admin/reconstruccion-radial) · [Otras reconstrucciones](http://localhost:5770/admin/otras-reconstrucciones) | Carpeta, algoritmo, parámetros y corrección de fase. MRIReco.jl está disponible en las rutas que lo ofrecen como motor. |
| 03 | [Mapas T2*](http://localhost:5770/admin/mapas-t2) · [Segmentación](http://localhost:5770/admin/segmentacion) | Alineación, máscaras, cobertura del hueso y separación agua–grasa con hmrGC. |
| 04 | [Análisis T2*](http://localhost:5770/admin/analisis-t2) | ROI manuales, sectores 0–7 o barrido por franjas. Revisa médula y ruido antes de enviar el lote. |
| 05 | [Banco de pruebas](http://localhost:5770/admin/banco-modelo-t2) · [Reportes](http://localhost:5770/admin/reporte-t2) | Contrasta simulaciones y datos reales. Revisa convergencia, perfiles e incertidumbre. |

### Lectura Siemens VD/VE

[MRITwixTools.jl](core/api_reconstruccion_radial/TWIX.md) lee las señales radiales y cartesianas en orden de adquisición. Python sigue leyendo los metadatos.

### EPI Blipped

Después de exportar, selecciona **Ver historial**. Busca en todas las páginas por archivo, ID, fecha (AAAA-MM-DD) o protocolo (por ejemplo, `EPI 6/8`). Elige 10, 25 o 50 registros por página y despliega una fila para descargar sus archivos.

1. Abre **EPI Blipped** en Secuencias o en el simulador KomaMRI. Elige la prueba de 32 × 32 o el protocolo de 128 × 392 y ajusta cortes, repeticiones, geometría y tiempos. La exportación usa los parámetros visibles. El servicio de secuencias guarda `.seq`, `_ktraj.npz` (rad/m, segundos) y `metadata.json` en la carpeta habitual del trabajo por fecha. Uso exclusivo para investigación, sin validación en escáner.
2. Usa `pfEighths` igual a 8 para Fourier completo o 5, 6 o 7 para parcial. El tren omite las primeras líneas positivas de ky. TE o TR en cero eligen el mínimo. Los valores superiores agregan esperas redondeadas hacia arriba a la rejilla de 10 µs. TI 0 desactiva STIR. El TI positivo se mide entre los centros de inversión y excitación. Valida la supresión de grasa según el T1 y el campo. El indicador avisa desde el 95 % del límite de slew seleccionado (máximo 30 T/m/s).
3. Simula y descarga `epi_signal.h5`. En **Otras reconstrucciones**, súbelo y pulsa Analizar para seleccionar Fourier completo o POCS con restricción de fase. La lectura uniforme en meseta permite reconstruir sin trayectoria externa. Los ejes del HDF5 son repetición, corte, ky adquirido y ADC. Para matrices complejas declara los ejes y Nx/Ny finales, con ky descendente y kx alterno empezando en positivo. Este flujo no decodifica Twix EPI del escáner ni corrige fantasmas de Nyquist.
4. Los resultados siguen el historial habitual con PNG, NumPy, DICOM y metadatos de serie. Para reproducir la prueba sintética, ejecuta `test_epi_phantom.jl` de las pruebas de KomaMRI con un directorio de salida como argumento. Ejecuta después `tests-code/compare_epi.py` en el servicio de reconstrucción con ese directorio y `PYTHONPATH=radial-reconstruction:.`.

Envía `{}` a `POST /api/koma/seq/epi-blipped` para el protocolo completo o `{"params":{"nRepetitions":1}}` para un TR. El ADC solo adquiere en la meseta de Gx. Con los valores predeterminados son 504 muestras en 1,26 ms y 1,90 ms entre ecos. El paso de fase entre líneas es −1/FOV. Ejecuta `julia --project=core/api_koma core/api_koma/tests-code/test_episeq.jl` con las dependencias de KomaMRI instaladas.

### Repetir un análisis con las mismas ROI

1. Selecciona el sujeto, la carpeta de reconstrucción, el algoritmo y el espacio alineado. Comprueba las etiquetas sobre la imagen de referencia.
2. Marca las ROI guardadas. Puedes editar o eliminar dibujos manuales. Los ocho sectores automáticos se seleccionan desde la segmentación.
3. En el perfil cortical activa **Comparar motor complejo de Julia** para usar la señal compleja. Si marcas **Corregir B₀**, el panel verifica el mapa y lo solicita cuando falta. Revisa el estado antes de comparar resultados.
4. Configura las ejecuciones por ROI y guarda el análisis. Para cambiar parámetros conservando la geometría enviada, usa **Variar parámetros con las mismas ROI** cuando esté disponible en el historial.

> [!IMPORTANT]
> Reutilizar una ROI conserva su geometría. La señal se extrae de la reconstrucción seleccionada. Comprueba carpeta, algoritmo, fase y alineación antes de comparar. Varias inicializaciones sobre los mismos píxeles permiten estudiar la estabilidad del ajuste y cuentan como una sola observación del sujeto.

<details>
<summary><b>Cómo interpretar los resultados del modelo complejo</b></summary>

El motor comparte parámetros entre el análisis cortical y el banco regional. Permite explorar bandas libres, comparar espectros de grasa y estudiar la sensibilidad a B₀. Consulta la fiabilidad del agua ligada, el agua de poro y la grasa por separado, además del criterio conjunto. Una ejecución completada puede producir parámetros con incertidumbre alta.

- [Motor unificado y perfiles de verosimilitud](docs/PRD-motor-t2-unificado.md)
- [Espectro de grasa a 0,55 T](docs/qa/espectro-055T.md)
- [Calibración medular](docs/qa/medula-055T.md) · [B₀ y perfiles](docs/qa/b0-perfiles.md)

</details>

<a id="operacion"></a>

### Selección de ROI por franjas en T2*

En Franjas, elige una sola ROI por barrido. Cada ROI conserva su ángulo, sus dos límites y el número de franjas mientras el panel esté abierto. Solo se envía la ROI activa. Cada zona conectada se ajusta por separado.

### Profundidad cortical normalizada

En Capas corticales, selecciona una reconstrucción alineada y una segmentación cerrada de Mapas T2. Elige de 1 a 20 capas y marca las que quieras analizar. C1 empieza en el periostio. La última termina en el endostio. Cada capa reúne toda la circunferencia a una profundidad relativa similar. Se estima con la distancia al exterior dividida por la suma de las distancias al exterior y a la médula, en píxeles. Una capa fina puede contener pocos píxeles o quedar vacía. Aumentar el número de capas no aumenta la resolución.

## Operación y recuperación

<details>
<summary><b>Rutas de datos y servicios</b></summary>

| Recurso | Ubicación |
| --- | --- |
| Reconstrucciones | `resultados/reconstruccion_radial/resultados/FECHA/CARPETA/ALGORITMO/` |
| Magnitud y fase alineadas | `numpy/complex_alineadas/` y `numpy/complex_fase_alineadas/` dentro del algoritmo |
| Biblioteca de ROI | `resultados/tricomponent_analysis/roi-library.sqlite3` |
| Mapas B₀ de serie | `resultados/tricomponent_analysis/b0_series/` |
| Extracción por análisis | `resultados/tricomponent_analysis/ID_ANALISIS/datos_roi.xlsx` |
| API detrás de Nginx | `/api/rawdata/`, `/api/reconstruct/`, `/api/tricomponent/`, `/api/mapas-t2/`, `/api/segmentacion/` |
| Administración | [Mongo Express](http://localhost:5770/mongo-admin/) · [Parse Server](http://localhost:5770/api/parse/) |

</details>

<details>
<summary><b>Diagnóstico tras una interrupción</b></summary>

```bash
docker compose --env-file .env.local up -d
docker compose --env-file .env.local ps -a
docker compose --env-file .env.local logs --tail 100 reconstruction-api tricomponent-api mapas-t2-api
```

Comprueba el historial y los archivos de cada ROI antes de repetir un lote. En series compatibles, vuelve a verificar B₀. Si hay TE repetidos, identifica cada adquisición por MID antes de seleccionar los ecos. Consulta el [procedimiento de recuperación](docs/PRD-preparacion-B0.md).

Para reiniciar solo el panel o detener el proyecto completo puedes usar, respectivamente, los comandos siguientes.

```bash
docker compose --env-file .env.local restart frontend
docker compose --env-file .env.local down
```

</details>

---

<div align="center">
<strong>Documentación del proyecto</strong><br>
<a href="docs/PRD.md">Requisitos y etapas</a> &nbsp; · &nbsp;
<a href="docs/runbooks/">Procedimientos</a> &nbsp; · &nbsp;
<a href="docs/qa/">Validaciones</a> &nbsp; · &nbsp;
<a href="docker-compose.yml">Servicios Docker</a>
</div>

## Almacenamiento y desinstalación

Elige dos ubicaciones independientes. Por ejemplo, `C:\Apps\UTE` para el programa y `D:\Investigacion\UTE` para los datos. La segunda contiene **resultados** y **.mri-us**, que guarda credenciales y el disco de WSL2 con MongoDB. Coloca las adquisiciones en `resultados/reconstruccion_radial/data/<estudio>`. El lanzador adapta las rutas del host al iniciar y conserva las rutas internas de los contenedores.

1. Termina los procesos. Desde el directorio instalado ejecuta `.\MRI-US-Docker.exe --prepare-uninstall`. Se detienen los servicios y se exporta MongoDB a un archivo fechado dentro de `.mri-us`. Si falla, detente. Verifica el archivo y guarda una copia independiente.
2. Tras el apagado ejecuta `wsl --terminate NOMBRE` con la distribución activa. Elimina únicamente la carpeta del programa. Conserva íntegra la carpeta de datos. Evita `wsl --unregister MRI-US` y `docker compose down -v`, que pueden destruir datos.
3. Para reinstalar en el mismo equipo y usuario selecciona una carpeta de programa nueva y la misma carpeta de datos. No muevas el disco registrado. Para cambiar de equipo hace falta migrar la distribución o restaurar la base.

Si utilizas Compose manualmente, define MRI_RESULTS_ROOT con la ruta absoluta de resultados y MRI_HOST_RESULTS_ROOT con la ruta que debe mostrar la aplicación. Respalda también el volumen independiente de MongoDB.

### Cambiar la carpeta de proyectos

En **Administración → Carpeta de proyectos**, pulsa **Cambiar carpeta**. El selector se abre en el equipo Windows que aloja el servidor. También puedes ejecutar `.\MRI-US-Docker.exe --settings es` desde la carpeta instalada. Finaliza los trabajos, cierra los archivos, crea una copia independiente y elige una carpeta NTFS local vacía fuera del programa y del origen.

El lanzador detiene las escrituras, respalda MongoDB, detiene WSL y copia los resultados, la configuración y el disco virtual. Reserva espacio para una copia completa, incluido el tamaño expandido del disco. Verifica SHA-256, registra el disco copiado y comprueba los servicios, los montajes, MongoDB y el acceso web antes de sustituir la selección. Mantén conectados ambos discos. La carpeta original y la distribución anterior se conservan. No arranques ambas copias simultáneamente.

Si la copia falla, vuelve a abrir el lanzador y comprueba el origen. No utilices destinos marcados con `.migration-incomplete`. Tras el cambio, consulta `.mri-us/distribution` para conocer el nombre activo y reemplaza MRI-US por ese nombre en los comandos de WSL. No muevas el disco virtual manualmente. La migración integral de una instalación WSL2 real sigue pendiente de validación en un equipo de prueba.

## Marcar una perpendicular sobre una máscara confirmada

En Segmentación, abre el mismo corte DICOM, selecciona la máscara confirmada y pulsa **Usar máscara y medir Ct.Th**. Si hay una medición guardada se recupera para revisarla. Selecciona **Marcar perpendicular** y arrastra desde fuera de la cortical hacia la médula. No hace falta dibujar otro rectángulo. El primer cruce del contorno externo fija la zona de búsqueda (hasta tres píxeles). Se calcula la normal al borde en coordenadas físicas y se muestran en celeste los cruces de intensidad de la imagen original. La longitud del gesto no determina el grosor.

Ajusta los límites amarillos y el umbral. **Figura 2 · 10 menores** conserva la ubicación y aplica una normal global con muestreo subpíxel a las diez distancias válidas más pequeñas disponibles entre 1 y 7 mm. **Proponer tramo** es opcional y cambia la ubicación. Verifica el sitio, el espaciado DICOM, los perfiles y el número de distancias antes de **Guardar medición**. Si un trazo falla, la vista anterior no representa el nuevo gesto. La figura se descarga en PNG o PDF sin guardar otra medición.

### Buscar imágenes en Segmentación

En **Fuente de imagen**, busca una reconstrucción UTE por sujeto, fecha, carpeta o algoritmo. En DICOM, filtra primero por código o sitio anatómico y después por nombre, ID o grupo de archivo del sujeto elegido. Puedes combinar términos separados por espacios. Cada búsqueda abarca todas las páginas de la lista y vuelve a la primera. Cambiar de página o filtrar conserva la selección. Elige 6, 12, 24 o 48 elementos por página.
