# Design

## Context

En Unraid, cada entrada *Path* de la plantilla es un montaje *bind* del contenedor y aparece en
`/proc/mounts` con sus opciones (`ro` o `rw`). nas-sort ya lee ese fichero para avisar si `/config`
no está en el pool (D-011). Los symlinks apuntan a la ruta de dentro del contenedor, por lo que la
raíz tiene que ser exactamente el punto de montaje o una carpeta suya.

## Decisions

### D-057: Propuestas de raíces a partir de `/proc/mounts`, sin registro automático
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Decisión:**
  - Se leen los puntos de montaje de `/proc/mounts`, decodificando los escapes octales
    (`\040` es un espacio), y se quedan los que son carpetas.
  - Se omiten:
    - los sistemas de ficheros virtuales (`proc`, `sysfs`, `tmpfs`, `devpts`, `cgroup`,
      `overlay`…);
    - la raíz `/` y lo que está bajo `/proc`, `/sys`, `/dev`, `/etc`, `/run`, `/tmp`, `/usr`,
      `/var`, `/bin`, `/sbin`, `/lib`, `/opt`, `/app` y `/root`;
    - `/config` y lo que tenga dentro;
    - las rutas que ya son raíces montadas.
  - Tipo propuesto: *Originales* si el montaje es `ro`, *Librería ordenada* si es `rw`. El usuario
    puede elegir el otro: un origen `rw` tiene sentido en modo `reorganize` (D-047).
  - Si la propuesta está dentro de una raíz registrada o la contiene, se indica cuál: registrar las
    dos haría escanear esos ficheros dos veces.
  - Nada se registra sin que el usuario lo pida. Al añadir, se aplican las validaciones de siempre
    (que exista y que origen y destino no se solapen).
- **Alternativas:**
  - Registrar todos los montajes al arrancar. Se descarta: no distingue una carpeta padre de su
    hija, y registraría cosas que el usuario no quiere escanear.
  - Una variable de entorno con una lista de rutas (`NASSORT_SOURCES`). Se descarta: obliga a
    escribir cada ruta dos veces, en la plantilla y en la variable.

## Risks / Trade-offs

- Fuera de Docker (desarrollo), `/proc/mounts` incluye los montajes del sistema anfitrión. Los
  filtros quitan los habituales, y el resto solo son propuestas.
