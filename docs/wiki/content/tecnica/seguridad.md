# Seguridad y FS Guard

El requisito más importante de nas-sort es no estropear los ficheros del usuario. Hay varias
capas, y **cada una por sí sola** ya evita tocar los originales.

```mermaid
flowchart LR
  A[1. Montaje ro<br/>D-018] --> B[2. Modo<br/>readonly · write · reorganize] --> C[3. FS Guard<br/>lista cerrada de operaciones] --> D[4. Plan congelado<br/>hash y stat] --> E[5. Journal<br/>intención antes de actuar]
```

1. **Montaje de Docker.** Los originales se montan en `ro`. El núcleo rechaza cualquier escritura
   en ellos: aunque nas-sort tuviera un fallo, no podría modificarlos. En modo `write`, aplicar se
   niega si un origen se puede escribir.
2. **Modo de la aplicación.** `readonly` por defecto: no se escribe nada fuera de `/config`.
3. **FS Guard** (`backend/nassort/fsguard/`): el único módulo que llama a funciones de escritura del
   sistema de ficheros. Un test de lint falla si cualquier otro módulo usa `os.symlink`,
   `os.remove`, `os.rename`, `shutil`, `open(..., "w")`…
4. **Plan congelado.** Una ejecución aplica un plan concreto, con su hash. Si un original ha
   cambiado (tamaño o fecha) desde el escaneo, esa operación se bloquea.
5. **Journal.** Antes de cada operación se escribe su intención, y después su resultado. Ver
   [journal](journal.md).

## Modos

| | `readonly` | `write` | `reorganize` |
| --- | --- | --- | --- |
| Escribir en `/config` | Sí | Sí | Sí |
| Aplicar, deshacer y reparar en `/dest` | No | Sí | Sí |
| Originales montados con escritura | Aviso | Bloquea aplicar | Necesario |
| Operaciones en los originales | No | No | Solo las de reorganización |

`Mode.writes` es cierto en `write` y `reorganize`. El FS Guard se **arma** (`arm()`) antes de una
ejecución, comprobando el modo y los orígenes (`check_ready()`); sin armar, cualquier operación
falla con `NotArmedError`.

## Operaciones del FS Guard

Lista cerrada (`ALLOWED_OPERATIONS`). No hay `move`, ni copia entre discos, ni borrado genérico, y
cualquier operación nueva necesita una decisión nueva.

### En el destino

| Operación | Qué hace | Garantías |
| --- | --- | --- |
| `mkdir` | Crea una carpeta y sus padres | Si algo existe y no es carpeta, conflicto |
| `symlink` | Crea un enlace a un original | Objetivo absoluto, fichero regular existente dentro de un origen. Si ya existe el mismo enlace, *sin cambios*; si hay otra cosa, conflicto |
| `copy_small_file` | Copia un subtítulo o una imagen | Solo extensiones permitidas y hasta 20 MB. El original se abre solo para lectura (`O_NOATIME` si se puede); el destino se crea con `O_EXCL` y de forma atómica |
| `write_nfo` | Escribe un `.nfo` generado | Solo extensión `.nfo`, atómico, nunca sobrescribe |
| `remove_own_symlink` | Quita un enlace propio | Solo si sigue siendo un enlace al objetivo registrado |
| `remove_own_file` | Quita una copia o un NFO propio | Solo si su SHA-256 es el que se escribió |
| `rmdir_own_empty` | Quita una carpeta propia | Solo si está vacía |
| `relink_own_symlink` | Cambia el objetivo de un enlace propio | Solo si apunta al objetivo antiguo; se crea un enlace temporal y se sustituye con `os.replace` |

### En los originales (solo modo `reorganize`, D-047)

| Operación | Qué hace | Garantías |
| --- | --- | --- |
| `mkdir_source` | Crea una carpeta dentro de un origen | Nunca la raíz, nunca dentro de un destino |
| `rename_source` | Mueve un original a otra ruta **de la misma raíz** | Nunca sobrescribe; `EXDEV` nunca se convierte en copia; verifica inode y tamaño después; si ya se movió (mismo inode en el destino y nada en el origen), *sin cambios* |
| `rmdir_empty_source` | Quita una carpeta del origen | Solo si está vacía; nunca la raíz |

### Validación de rutas

Cada ruta pasa por:

- ser absoluta y no contener `..`;
- estar dentro de una raíz del tipo que corresponde (destino u origen), y nunca ser la raíz misma;
- un destino no puede estar dentro de un origen, ni al revés;
- ningún componente del camino puede ser un enlace simbólico ni algo que no sea una carpeta;
- la ruta real del padre (`realpath`) tiene que seguir dentro de su raíz.

Las raíces de origen y de destino no pueden solaparse. Nunca se sigue un enlace al borrar.

## Cómo se prueba

- **Tests de propiedades** (`hypothesis`, `tests/test_fsguard_props.py`): para rutas arbitrarias,
  el FS Guard nunca acepta un destino fuera de su raíz ni opera sobre un origen.
- **Integración** (`tests/test_integration_originals.py`): aplicar, verificar y deshacer deja el
  árbol de origen idéntico (listado, `stat` completo y hash) y el destino vacío.
- **Fallos simulados:** disco lleno, permisos, destino existente, origen escribible, original
  renombrado, `EXDEV`, caída a mitad.
- **Lints** de escritura y de capas.
- **Contenedor:** el CI arranca la imagen con un árbol sintético en `ro` y comprueba que sigue en
  solo lectura y sin cambios.

Todas las pruebas usan árboles sintéticos en `tmp_path`: nunca se prueba contra un NAS ni contra
carpetas multimedia reales (regla 1 de `AGENTS.md`).

## Secretos

Las claves de TMDB, TheTVDB y Jellyfin y el token MCP se guardan en `library.db`. Nunca se
devuelven por la API (solo `{"set": true}`), ni por el MCP, ni salen en los logs ni en las
exportaciones.
