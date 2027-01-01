# API REST

La interfaz web usa esta API, y cualquier script puede usarla también. FastAPI publica el esquema
en `/openapi.json` y una consola interactiva en `/docs`.

- Todo es JSON. Los errores llevan `{"detail": ...}`; un preflight que falla responde `409` con
  `{"detail": {"error", "checks"}}`.
- Lo que tarda devuelve `202` con `{"job_id"}`. El progreso llega por `GET /api/events` (SSE) o
  consultando `GET /api/jobs/{id}`.
- Las listas largas se paginan por clave: `cursor`, `after_seq` o `after_id`, nunca por página.
- La API no tiene autenticación propia: está pensada para la red local o Tailscale. No la expongas
  a Internet.

## Estado y trabajos

| Método y ruta | Uso |
| --- | --- |
| `GET /health` | Healthcheck del contenedor |
| `GET /api/status` | Versión, modo, raíces, avisos, `can_apply`, `can_reorganize` |
| `GET /api/diagnostics` | Métricas de las bases de datos |
| `GET /api/jobs` · `GET /api/jobs/{id}` | Trabajos |
| `DELETE /api/jobs/{id}` | Pedir que un trabajo pare |
| `GET /api/events` | Server-Sent Events con el progreso de los trabajos |

## Fuentes

| Método y ruta | Uso |
| --- | --- |
| `GET /api/roots` · `POST /api/roots` | Listar y añadir raíces (`path`, `kind`: `source`/`dest`) |
| `GET /api/roots/suggestions` | Carpetas montadas que aún no son raíces (`path`, `read_only`, `kind` propuesto, `overlaps`). No registra nada (D-057) |
| `GET /api/roots/{id}/tree` | Explorador (carpeta a carpeta, paginado) |
| `GET /api/roots/{id}/scans` | Escaneos de una raíz |
| `POST /api/scans` | Escanear una raíz → trabajo |
| `POST /api/inventory` | Subir un `inventario.tsv` (cuerpo en bruto) → trabajo |
| `GET /api/settings` · `PUT /api/settings` | Ajustes (los secretos salen como `{"set": true}`) |

## Series e identificación

| Método y ruta | Uso |
| --- | --- |
| `GET /api/groups` | Grupos, con filtros y `cursor` |
| `GET /api/groups/{id}` · `PATCH /api/groups/{id}` | Detalle; renombrar, estado, unir o separar |
| `GET /api/files/unassigned` | Vídeos sin grupo |
| `POST /api/analyze` | Reagrupar una raíz → trabajo |
| `GET /api/metadata/search` | Buscar en TMDB o TheTVDB |
| `GET /api/metadata/orderings` | Órdenes de episodios disponibles para una obra |
| `PUT /api/groups/{id}/identification` · `DELETE …` | Fijar o quitar la identificación |
| `GET /api/groups/{id}/matrix` | Matriz episodios × variantes |
| `POST /api/identify` | Identificar → trabajo |
| `PUT /api/mappings/{file_id}` · `DELETE …` | Mapeo manual |
| `GET /api/proposals` | Propuestas |
| `POST /api/proposals/{id}/accept` · `…/reject` | Decidir una propuesta |
| `GET /api/jellyfin` | Estado de las pistas de Jellyfin |
| `POST /api/jellyfin/import` · `POST /api/jellyfin/sync` | Importar `jellyfin-items.json` o sincronizar → trabajo |

## Calidad y planes

| Método y ruta | Uso |
| --- | --- |
| `GET /api/libraries` · `PUT /api/libraries` | Reglas de bibliotecas de destino y país de la calificación (`{rules, rating_country}`), con sus avisos (D-058, D-061) |
| `POST /api/libraries/preview` | Reparto de los grupos por biblioteca con las reglas dadas (`{rules}`) o las guardadas, sin guardar nada |
| `GET /api/groups/{id}/library` | Biblioteca de un grupo, su resolución y los datos de clasificación de su obra |
| `POST /api/classify` | Rellenar géneros, idioma original y calificaciones de las obras ya identificadas (`force`) → trabajo |
| `POST /api/quality/probe` | `ffprobe` de una serie o raíz → trabajo |
| `GET /api/groups/{id}/versions` | Calidad por episodio y variante |
| `POST /api/plans` | Generar un plan (`layout`, grupos o raíz) → trabajo |
| `GET /api/plans` · `GET /api/plans/{id}` | Planes |
| `GET /api/plans/{id}/ops` | Operaciones (`prefix`, `conflicts_only`, `after_seq`) |
| `GET /api/plans/{id}/folders` | Resumen por carpeta |
| `GET /api/plans/{id}/export?fmt=csv\|json\|sh` | Exportar |

## Aplicar, ejecuciones y enlaces

| Método y ruta | Uso |
| --- | --- |
| `POST /api/plans/{id}/preflight` | Comprobaciones previas; da `ops` |
| `POST /api/plans/{id}/execute` | Aplicar con `{"confirm": ops}` → trabajo |
| `GET /api/runs` · `GET /api/runs/{id}` | Ejecuciones |
| `GET /api/runs/{id}/ops` | Operaciones de una ejecución (`state`, `after_seq`) |
| `POST /api/runs/{id}/undo/preview` | Vista previa de deshacer (`prefix` opcional) |
| `POST /api/runs/{id}/undo` | Deshacer con `{"confirm": remove, "prefix"?}` → trabajo |
| `POST /api/links/check` | Comprobar enlaces → trabajo |
| `GET /api/links` | Resultado de la última comprobación |
| `POST /api/links/repair` | Reparar `{"items": [{run_id, seq, path?}]}` → trabajo |
| `GET /api/links/schedule` | Programación: `enabled`, `cron`, `timezone`, `next_run`, `last_auto`, `last_skipped` |
| `PUT /api/links/schedule` | Cambiar `{"enabled"?, "cron"?}`. Una expresión no válida → 422 con el campo que falla |
| `GET /api/links/schedule/preview?cron=` | Próximas cinco horas de una expresión, sin guardarla |

## Reorganizar originales

| Método y ruta | Uso |
| --- | --- |
| `GET /api/reorganize/plans` | Planes de reorganización |
| `POST /api/reorganize/plans` | Calcular uno: `root_id`, `subdir` (por defecto `Organizado`), `prefix`, `remove_empty` |
| `GET /api/reorganize/plans/{id}` | Resumen |
| `GET /api/reorganize/plans/{id}/ops` | Operaciones (`op`, `conflicts_only`, `after_seq`) |
| `POST /api/reorganize/plans/{id}/preflight` | Comprobaciones previas; da `renames` |
| `POST /api/reorganize/plans/{id}/execute` | Mover con `{"confirm": renames}` → trabajo |

Se deshace por `POST /api/runs/{id}/undo`, sin `prefix`.

## MCP

`POST /mcp`: ver [servidor MCP](mcp.md).

## Ejemplo

```bash
BASE=http://nas:8737
curl -s $BASE/api/status
job=$(curl -s -X POST $BASE/api/scans -H 'Content-Type: application/json' \
  -d '{"root_id": 1}' | jq .job_id)
curl -s $BASE/api/jobs/$job
curl -s "$BASE/api/groups?status=review"
```
