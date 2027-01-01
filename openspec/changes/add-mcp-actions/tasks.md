# Tasks

> Tests con árboles sintéticos, red falsa y un origen simulado en solo lectura.

## 1. Permisos

- [x] 1.1 Ajustes `mcp_allow_jobs` y `mcp_allow_apply` (sí/no, apagados por defecto)
- [x] 1.2 Niveles en las herramientas; `tools/list` filtra y las desactivadas se rechazan; tests

## 2. Herramientas

- [x] 2.1 Lectura: `get_job`, `list_jobs`, `preflight_plan` y `undo_preview`
- [x] 2.2 Trabajos: escanear, agrupar, identificar, `ffprobe`, enlaces, decidir propuestas y
  cancelar; tests
- [x] 2.3 Aplicar, deshacer y reparar con preflight y confirmación; tests en modo escritura y en
  solo lectura

## 3. Autoría

- [x] 3.1 Migración 8: `decided_by` admite `ai`; aceptar o rechazar con autor
- [x] 3.2 Las asignaciones manuales `ai` no se pisan al recalcular; test

## 4. Cierre

- [x] 4.1 Ajustes en la interfaz, README y CHANGELOG
- [x] 4.2 `openspec validate add-mcp-actions --strict`
