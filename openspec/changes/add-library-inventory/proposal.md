# Proposal

## Why

Antes de parsear o identificar nada hay que saber qué ficheros existen, dónde y con qué tamaño,
sin abrirlos ni cambiarlos. Además, el dueño del NAS quiere poder trabajar con su estructura real
sin montar nada, a partir de un inventario de texto (D-013). Ver PLAN §7.1 y §7.2.

## What Changes

- Registro de raíces de origen y destino en `library.db` (`GET/POST /api/roots`), con validación de
  solapamiento, estado `ro`/`rw` y tipo de origen (`mount` o `inventory`).
- Escaneo de una raíz montada como trabajo de fondo: recorrido iterativo con `os.scandir`, sin
  abrir ficheros, sin seguir enlaces de carpeta, por lotes al escritor, incremental y cancelable.
- Importación de un `inventario.tsv` como raíz de tipo `inventory`, con el mismo modelo de datos.
- Resumen por carpetas (`dirs`) y explorador de origen paginado (`GET /api/roots/{id}/tree`).
- Página "Fuentes" en la interfaz: raíces, escanear, subir inventario y explorar.

Fuera de alcance: parseo de nombres, agrupación e identificación (fases 2–3).

Decisiones nuevas: D-023, D-024, D-025.

## Capabilities

### New Capabilities
- `library-inventory`: raíces, escaneo, importación de inventario y explorador de origen.

### Modified Capabilities

Ninguna.

## Impact

- Código: `services/roots.py`, `services/scan.py`, `services/inventory.py`, `services/explorer.py`,
  rutas nuevas en `api/`, migración 2 de `library.db`, página Fuentes en `frontend/`.
- Disco: el escaneo solo **lee metadatos** (`scandir`/`lstat`) de las raíces de origen; nunca abre
  ni modifica ficheros. Solo se escribe en `/config`. No usa el FS Guard.
- Aviso en la UI: escanear el array puede despertar discos dormidos.
