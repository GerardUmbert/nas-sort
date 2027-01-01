# Servidor MCP

`backend/nassort/mcp/` implementa un servidor [MCP](https://modelcontextprotocol.io) propio, sin
SDK (D-043, D-044, D-046). Cómo conectarlo y qué permisos dar: [guía](../guia/mcp.md).

## Transporte

*Streamable HTTP* sin sesiones ni SSE (`api/mcp.py`):

| Petición | Respuesta |
| --- | --- |
| `POST /mcp` con un mensaje JSON-RPC 2.0 | `200` con la respuesta, o `202` si era una notificación |
| `POST /mcp` con un lote (array) | `400`: no se admiten lotes |
| JSON no válido | `400`, error `-32700` |
| Cuerpo de más de 1 MB | `413` |
| `GET /mcp`, `DELETE /mcp` | `405` |

Autenticación y origen, en este orden:

1. Sin token en *Ajustes*, el MCP está **apagado**: `403`.
2. `Authorization: Bearer <token>`, comparado en tiempo constante (`hmac.compare_digest`). Si
   falta o no coincide, `401` con `WWW-Authenticate: Bearer`.
3. Si llega una cabecera `Origin` de otro host, `403` (protección contra *DNS rebinding* desde un
   navegador).

Cada llamada se atiende en el *threadpool* para no bloquear el bucle de eventos.

## Protocolo

`mcp/server.py` atiende `initialize` (versiones `2025-06-18`, `2025-03-26` y `2024-11-05`; si el
cliente pide otra, se responde con la más nueva), `ping`, `tools/list` y `tools/call`. Los demás
métodos responden `-32601`. `initialize` devuelve unas instrucciones con el flujo recomendado
(escanear → analizar → identificar → proponer o decidir → planificar → comprobar → aplicar).

- Un error de la herramienta (entrada no válida, no encontrado, preflight que falla) se devuelve
  como resultado con `isError: true` y un texto en español. Si viene de un preflight, el texto es
  el JSON `{"error", "checks"}`.
- Una herramienta desactivada responde con `isError` y el nombre del ajuste que hay que activar.
- Una herramienta que no existe es `-32602`.
- `tools/list` solo enseña las herramientas activas. Cada una lleva `readOnlyHint` (nivel de
  lectura) y `destructiveHint` (niveles `apply` y `reorganize`).

## Niveles

| Nivel | Ajuste | Herramientas |
| --- | --- | --- |
| `read` | Ninguno | Lectura |
| `propose` | Ninguno | Crean propuestas o planes en la BD, con autor `ai`; nunca tocan el disco |
| `jobs` | `mcp_allow_jobs` | Lanzan trabajos de lectura y deciden propuestas |
| `apply` | `mcp_allow_apply` | Escriben en `/dest` a través de los mismos servicios que la interfaz |
| `reorganize` | `mcp_allow_reorganize` | Mueven originales (modo `reorganize`) |

Ninguna herramienta cambia ajustes, el modo ni el token, y ninguna devuelve claves. Los nombres
nunca contienen `setting`, `mode`, `delete`, `rename`, `move`, `token` ni `write`: lo comprueba un
test.

## Herramientas

### Lectura

| Herramienta | Qué devuelve |
| --- | --- |
| `get_status` | Modo, raíces y avisos |
| `list_roots` | Raíces de origen y destino |
| `list_series` | Grupos, paginados con `cursor`, filtrables por estado, tipo y texto |
| `get_series` | Detalle de un grupo con ficheros, identificación y biblioteca de destino |
| `get_libraries` | Reglas de bibliotecas, país de la calificación y reparto de las obras. Ninguna herramienta cambia las reglas |
| `get_episode_matrix` | Matriz episodios × variantes |
| `get_versions` | Calidad por episodio y variante |
| `list_unassigned_files` | Vídeos que no están en ningún grupo |
| `search_metadata` | Búsqueda en TMDB o TheTVDB |
| `list_proposals` | Propuestas y su estado |
| `list_plans`, `get_plan`, `get_plan_ops` | Planes, su resumen y sus operaciones |
| `list_runs`, `get_run_ops` | Ejecuciones del journal y sus operaciones |
| `get_link_health` | Última comprobación de enlaces y su programación (`schedule`). Ninguna herramienta cambia la programación |
| `get_job`, `list_jobs` | Trabajos y su progreso |
| `preflight_plan` | Comprobaciones previas; da `ops`, la confirmación de `apply_plan` |
| `undo_preview` | Qué quitaría deshacer; da `remove`, la confirmación de `undo_run` |
| `list_reorganizations`, `get_reorganization`, `get_reorganization_ops` | Planes de reorganización |
| `reorganization_preflight` | Comprobaciones previas; da `renames`, la confirmación de `apply_reorganization` |

### Proponer

| Herramienta | Qué hace |
| --- | --- |
| `propose_identification` | Propone identificar unos grupos con una obra (proveedor, id, orden, motivo) |
| `propose_mapping` | Propone asignar un vídeo a un episodio |
| `propose_group_change` | Propone renombrar, cambiar variante o estado, unir o separar |
| `draft_plan` | Genera un plan (solo en la BD) |
| `draft_reorganization` | Calcula un plan de reorganización (solo en la BD) |

### Trabajos (`mcp_allow_jobs`)

`scan_root`, `analyze_root`, `identify_series`, `probe_quality`, `check_links` (devuelven
`job_id`), `accept_proposal`, `reject_proposal` y `cancel_job`.

### Aplicar (`mcp_allow_apply`)

| Herramienta | Confirmación |
| --- | --- |
| `apply_plan(plan_id, confirm)` | `confirm` = `ops` de `preflight_plan` |
| `undo_run(run_id, prefix?, confirm)` | `confirm` = `remove` de `undo_preview`. Si la ejecución es una reorganización, pide también `mcp_allow_reorganize` |
| `repair_links(items)` | Cada elemento `{run_id, seq, path?}`; sin `path`, el candidato |

### Reorganizar (`mcp_allow_reorganize`)

| Herramienta | Confirmación |
| --- | --- |
| `apply_reorganization(plan_id, confirm)` | `confirm` = `renames` de `reorganization_preflight`; necesita el modo `reorganize` |

## Añadir una herramienta

1. Escribe el *handler* en `mcp/tools.py` llamando solo a servicios (el test de capas prohíbe
   importar `db`, `fsguard`, `os`, `pathlib`, `subprocess`…).
2. Dale un nivel. Si escribe algo, como mínimo `jobs`; si escribe en disco, `apply` o `reorganize`.
3. Todo lo que cambie estado lleva `author=Author.AI`.
4. Añádela a los conjuntos de `tests/test_mcp.py` y prueba el caso con y sin permiso.
5. Si hace falta un nivel nuevo, es una decisión nueva (`D-NNN`) y una regla nueva en `AGENTS.md`.
