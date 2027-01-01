# Design

## Context

El plan es la frontera entre pensar y escribir: todo lo que la fase 5 haga en disco tiene que estar
en un plan revisado, con hash. Debe poder generarse sin montar nada (modo inventario, D-013): la ruta
de destino puede no existir todavía.

## Decisions

### D-034: Nombres al estilo Jellyfin con el ID del proveedor en la carpeta
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Contexto:** Jellyfin identifica mejor con `[tmdbid-N]`/`[tvdbid-N]` en la carpeta y así no
  depende de que acierte con el título en catalán.
- **Decisión:** series en `Series/Título (año) [tmdbid-N] - Variante/Season NN/Título SxxEyy.ext`;
  el sufijo ` - Variante` solo si la serie tiene más de una variante en el plan. Especiales en
  `Season 00`. Multiepisodio `SxxEyy-Ezz`. Películas en
  `Movies/Título (año) [tmdbid-N]/Título (año) - Variante.ext` (versiones de Jellyfin). El título es
  el del catálogo en el primer idioma configurado.
- **Consecuencias:** `tvshow.nfo` lleva el título con la variante (`Dragon Ball Z [HD]`) y el
  `uniqueid` del proveedor.

### D-035: Saneado y límites por bytes
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Decisión:** se quitan `< > : " / \ | ? *` y los caracteres de control, se colapsan espacios y
  se quitan puntos y espacios finales. Un nombre de más de 255 bytes UTF-8 se acorta por el título
  conservando `SxxEyy`, la variante y la extensión, y la operación lleva un aviso. Una ruta de más
  de 4096 bytes es un conflicto.

### D-036: Plan determinista con hash y colisiones que bloquean
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Contexto:** PLAN §7.7: mismos mapeos → mismo plan; colisiones bloquean.
- **Decisión:** las operaciones se ordenan por ruta de destino (las carpetas antes que su
  contenido). El hash es SHA-256 del JSON canónico de las operaciones, incluidos tamaño y `mtime` de
  cada origen. Dos orígenes con el mismo destino marcan ambas operaciones con `conflict` y el plan
  queda `blocked`; la fase 5 se niega a aplicar un plan `blocked`. Los mapeos con confianza < 0,8,
  los grupos sin identificar o ignorados y los ficheros sin mapear no entran y se cuentan en las
  estadísticas.
- **Consecuencias:** el alcance del plan se elige (todo o unas series) para poder hacer el piloto
  con una sola serie.

## Operaciones

| op | origen | destino | payload |
|---|---|---|---|
| `mkdir` | — | carpeta | — |
| `symlink` | vídeo | enlace | `target` absoluto, `size`, `mtime_ns` |
| `copy_small_file` | subtítulo o imagen | copia | `source` absoluto, `size`, `mtime_ns` |
| `write_nfo` | — | `.nfo` | `content`, `sha256` |

## Esquema (migración 5)

- `plans`: columnas `dest_root_id`, `scope_json`, `warnings_json`.
- `plan_ops`: columna `warning`; índice `(plan_id, conflict, seq)`.
