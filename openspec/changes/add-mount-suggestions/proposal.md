# Proposal

## Why

Los originales no siempre están en una sola carpeta. Hay quien tiene `/mnt/user/movies`,
`/mnt/user/anime` y `/mnt/user/downloads/completed_and_sharing`, cada una como una entrada *Path*
de la plantilla de Unraid. Solo `NASSORT_SOURCE` se registra al arrancar. Las demás hay que
escribirlas a mano en *Fuentes*, con la ruta exacta de dentro del contenedor, aunque el contenedor
ya sabe qué tiene montado.

## What Changes

- *Fuentes* muestra las carpetas montadas en el contenedor que aún no son raíces, leídas de
  `/proc/mounts`, cada una con su acceso (`ro` o `rw`) y un botón para añadirla.
- Las de solo lectura se proponen como *Originales*. Las de escritura, como *Librería ordenada*.
  El usuario puede elegir la otra.
- Se omiten los montajes del sistema (`/proc`, `/sys`, `/dev`, `/etc`…), `/config` y las que ya
  están registradas. Se avisa si una propuesta está dentro de una raíz registrada o la contiene.
- Nunca se registra nada solo: añadir sigue siendo una acción del usuario, con las mismas
  validaciones de siempre.
- API: `GET /api/roots/suggestions`.

Decisión nueva: D-057.

## Capabilities

### Modified Capabilities
- `library-inventory`: propuestas de raíces a partir de los montajes del contenedor.

## Impact

- Código: `nassort/roots.py` (lectura de `/proc/mounts`), `services/roots.py`, `api/library.py` y
  la página *Fuentes*.
- Solo lee `/proc/mounts` y comprueba que cada punto de montaje es una carpeta. No recorre nada ni
  despierta discos.
