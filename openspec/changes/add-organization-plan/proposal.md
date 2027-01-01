# Proposal

## Why

Con las series identificadas y los episodios mapeados, hay que decidir qué librería se va a crear
antes de escribir nada: carpetas, nombres, symlinks, subtítulos, carátulas y NFO. El plan se revisa
y se exporta; aplicarlo llega en la fase 5. Ver PLAN §7.7.

## What Changes

- Planificador determinista con layout `split` (una carpeta por variante) para series y una
  carpeta por película con versiones por variante.
- Nombres que Jellyfin reconoce: `Título (año) [tmdbid-N]`, `Season NN`, `Título SxxEyy`.
- Subtítulos emparejados con su vídeo y copiados con el mismo nombre base; carátulas con nombre
  conocido (`folder`, `poster`, `cover`, `fanart`); `tvshow.nfo` / `movie.nfo` generados.
- Saneado de nombres y límites (255 bytes por nombre, 4096 por ruta).
- Colisiones y problemas marcados en las operaciones; un plan con colisiones queda `blocked`.
- Hash del plan: mismos datos → mismo plan y mismo hash.
- Vista previa paginada y exportación a CSV, JSON y `sh`.
- Página Plan en la interfaz.

Fuera de alcance: escribir en el destino (fase 5).

Decisiones nuevas: D-034, D-035, D-036.

## Capabilities

### New Capabilities
- `organization-plan`: generación, revisión y exportación del plan.

### Modified Capabilities

Ninguna.

## Impact

- Código: `services/planner.py` (puro), `services/plans.py`, `api/plans.py`, migración 5, página
  Plan.
- Disco: ninguna escritura fuera de `/config`; no usa el FS Guard.
