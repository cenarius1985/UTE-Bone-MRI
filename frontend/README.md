# MRI-US BDat — Frontend (Next.js)

Panel de administración web para el sistema de reconstrucción de imágenes MRI. Construido con **Next.js 14** (App Router) utilizando el template **Horizon UI Tailwind React** e integrado con **Parse Server** para autenticación y base de datos.

> Este directorio es el servicio `frontend` dentro del stack Docker. No se ejecuta de forma independiente en producción — usa `docker-compose` desde la raíz del proyecto.

---

## Stack tecnológico

- **Next.js 14** — App Router, React Server Components
- **TypeScript** — tipado estricto en servicios y componentes
- **Tailwind CSS** — estilos utilitarios
- **Horizon UI Tailwind React** — UI Kit base
- **Parse Server** — autenticación, base de datos y gestión de sesiones (vía `parse/node`)
- **Nginx** — sirve este frontend como reverse proxy en producción (puerto 80)

---

## Módulos del sistema

| Ruta | Módulo |
|------|--------|
| `/auth/sign-in` | Login con Parse Server |
| `/admin/default` | Dashboard principal |
| `/admin/reconstruccion-radial` | Lanzador y visor de reconstrucción MRI |
| `/admin/user-management` | Administración de usuarios |
| `/admin/profile` | Perfil del usuario |

### Reconstrucción MRI (`/admin/reconstruccion-radial`)

Página principal del sistema. Permite:

1. Seleccionar una carpeta de entrada desde `./data/` (listado automático vía API)
2. Nombrar el job de reconstrucción
3. Elegir algoritmos: **CS**, **SENSE**, **RSS**
4. Monitorear el progreso en tiempo real (polling cada 3s)
5. Explorar resultados con visor de imágenes integrado (slices PNG por algoritmo)

---

## Estructura del proyecto

```
frontend/
├── src/
│   ├── app/
│   │   ├── admin/
│   │   │   ├── reconstruccion-radial/   # Página principal de reconstrucción MRI
│   │   │   ├── default/                 # Dashboard
│   │   │   ├── user-management/         # Gestión de usuarios
│   │   │   └── profile/                 # Perfil de usuario
│   │   └── auth/
│   │       └── sign-in/                 # Login
│   ├── components/                      # Componentes UI reutilizables
│   ├── services/
│   │   ├── reconstruccion-radial.service.ts  # API de reconstrucción (FastAPI)
│   │   └── auth.service.ts                   # Autenticación Parse Server
│   ├── types/
│   │   └── reconstruction.types.ts           # Tipos TypeScript para la API
│   └── routes.tsx                            # Definición del menú lateral
├── default.conf                         # Configuración Nginx (usada por el contenedor nginx)
├── Dockerfile
└── next.config.js
```

---

## Variables de entorno (build-time)

Estas variables se inyectan en el build de Docker vía `args` en `docker-compose.yml`. No se necesita un archivo `.env` local si usas Docker.

| Variable | Descripción |
|----------|-------------|
| `NEXT_PUBLIC_PARSE_APP_ID` | Application ID de Parse Server |
| `NEXT_PUBLIC_PARSE_JS_KEY` | JavaScript Key de Parse Server |
| `NEXT_PUBLIC_PARSE_SERVER_URL` | URL pública del API Parse (`http://localhost/api/parse/`) |

Se definen en `.env.local` en la raíz del proyecto y son pasadas al build automáticamente.

---

## Desarrollo local (sin Docker)

Solo si necesitas trabajar en el frontend de forma aislada:

### 1. Instalar dependencias

```bash
cd frontend
npm install
```

### 2. Crear `.env.local` dentro de `frontend/`

```env
NEXT_PUBLIC_PARSE_APP_ID=mri-app-id
NEXT_PUBLIC_PARSE_JS_KEY=tu_js_key
NEXT_PUBLIC_PARSE_SERVER_URL=http://localhost/api/parse/
```

### 3. Ejecutar servidor de desarrollo

```bash
npm run dev
```

Accede a `http://localhost:3000`.

> En desarrollo local el frontend apunta directamente a `http://localhost/api/parse/`. Necesitas tener el stack Docker corriendo para que el backend esté disponible.

---

## Producción (Docker)

En producción el frontend se construye como imagen Docker y nginx hace de reverse proxy:

```bash
# Desde la raíz del proyecto
docker-compose --env-file .env.local up --build -d
```

El frontend queda disponible en `http://localhost/` (puerto 80 vía nginx).

---

## Comandos útiles

```bash
# Build de producción (local)
npm run build

# Lint
npm run lint

# Type check
npx tsc --noEmit
```
