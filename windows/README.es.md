[English](README.md) · [Español](README.es.md)

> Solo para investigación. No utilizar para diagnóstico.

[Windows x64 · Beta 4](https://github.com/cenarius1985/UTE-Bone-MRI/releases/download/windows-v0.1.0-beta.4/MRI-US-Docker.exe) · [SHA-256](https://github.com/cenarius1985/UTE-Bone-MRI/releases/download/windows-v0.1.0-beta.4/MRI-US-Docker.exe.sha256)

# MRI-US · Servidor Docker en WSL2

[Descargar los paquetes para Windows x64](https://github.com/cenarius1985/UTE-Bone-MRI/releases/tag/windows-v0.1.0-beta.4)

Versión preliminar para Windows 11 x64 con WSL2 actualizado, virtualización habilitada, almacenamiento NTFS local y acceso a Internet. El instalador utiliza una distribución propia de Ubuntu 24.04 llamada **MRI-US**. Instala Docker Engine y Compose v2 dentro de Linux. No requiere Docker Desktop, Kiri, Git ni Python en el equipo de destino.

## Instalación

1. Verifica que `wsl --version` responde. Si falta WSL, ejecuta `wsl --install --no-distribution` como administrador y reinicia Windows cuando lo solicite.
2. Descarga el ejecutable y el archivo de suma de la misma versión. Compara `Get-FileHash .\MRI-US-Docker.exe -Algorithm SHA256` con la suma publicada. El binario carece de firma Authenticode.
3. Ejecuta el archivo y elige una carpeta de programa vacía y otra independiente para los datos de tu usuario en NTFS, fuera de carpetas compartidas o sincronizadas. Reserva espacio para Ubuntu, las imágenes científicas, las cachés de Julia y tus adquisiciones. Deja libre el puerto 5770.
4. El asistente valida Ubuntu por SHA-256, importa la distribución, instala el motor, construye las imágenes e inicia el panel. Con una GPU NVIDIA accesible en WSL2 instala NVIDIA Container Toolkit y aplica el perfil CUDA. Instala el controlador compatible en Windows. Puedes comprobar el acceso con `wsl -d MRI-US -u root -- /usr/lib/wsl/lib/nvidia-smi -L`.
5. Abre [MRI-US](http://localhost:5770/). En una instalación nueva encontrarás las credenciales iniciales en `DEFAULT_ADMIN_USER` y `DEFAULT_ADMIN_PASS` de `.env.local`. Mantén ese archivo privado y cambia la contraseña al entrar.

## Uso y actualizaciones

- Para iniciar, ejecuta la copia de `MRI-US-Docker.exe` de la carpeta instalada y mantén abierta la consola. Para detener los contenedores usa `.\MRI-US-Docker.exe --stop` desde esa carpeta. Los datos persisten.
- Tras un fallo de construcción vuelve a abrir el lanzador instalado. Para actualizar, ejecuta la descarga nueva desde otra carpeta y selecciona la instalación existente. Conserva copias de `.env.local`, `resultados` y la base de datos antes de actualizar.
- La distribución contiene los volúmenes Docker, incluido MongoDB. No borres `SistemaWSL` ni desregistres la distribución para solucionar problemas. Se admite una instalación activa por usuario. Una instalación de otro motor se administra por separado.
- El panel es para uso en un equipo de confianza. Revisa el firewall y los permisos de acceso antes de compartir servicios en la red.

## IA externa opcional

Inicia tu propio servidor, carga el modelo y abre [Modelo de IA](http://localhost:5770/admin/settings/llm). Los accesos rápidos rellenan una única conexión personalizada por usuario.

| Servidor en Windows | URL sugerida desde el contenedor |
| --- | --- |
| Ollama | `http://host.docker.internal:11434/v1` |
| LM Studio | `http://host.docker.internal:1234/v1` |

En WSL2 con NAT se usa la puerta de enlace de Windows. Si tu red es diferente indica una dirección accesible desde el contenedor. Un servidor que solo escucha en el bucle local de Windows puede rechazar solicitudes desde WSL. Limita el acceso al origen necesario. Introduce la clave solo si corresponde, guarda, prueba y activa el modelo. Antes de cambiar de servidor borra la credencial antigua o introduce una nueva.

La aplicación puede funcionar sin IA. No se incluyen modelos, ni se ejecutan descargas de pesos, ni se inicia un servidor de inferencia. Revisa qué información contiene el texto antes de enviarlo al proveedor elegido.

## Compilación y pruebas de desarrollo

Desde la raíz del repositorio en Windows con Git, Python 3 y el compilador de .NET Framework 4.x ejecuta `python windows/build.py` y `python windows/test_package.py`. Los archivos de distribución quedan en `dist/`.

El modo `--verify` extrae el paquete en una carpeta nueva sin registrar distribuciones ni instalar herramientas. Las pruebas de paquete y de rutas simuladas no sustituyen una instalación en Windows limpio. Antes de declarar una versión estable, valida la primera instalación, reinicio, persistencia, CUDA en un contenedor real y ambos servidores de IA.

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

## Idioma del navegador

En el primer inicio, el instalador abre el panel en el idioma elegido. Si el navegador ya tiene una preferencia, se conserva. Puedes cambiarla con EN / ES al iniciar sesión o desde la barra superior. El ejecutable contiene ambos catálogos. La traducción no requiere servidores externos ni descargar modelos.
