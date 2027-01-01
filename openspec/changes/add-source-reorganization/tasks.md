# Tasks

> Tests siempre con árboles sintéticos en `tmp_path`: el "origen" es una carpeta temporal.

## 1. Modo y FS Guard (D-047)

- [x] 1.1 `NASSORT_MODE=reorganize`; `Mode.writes`; en `reorganize` no se exige origen `ro`
- [x] 1.2 FS Guard: `mkdir_source`, `rename_source` (misma raíz, sin sobrescribir, verifica inode
  y tamaño, `EXDEV` nunca copia), `rmdir_empty_source` y `relink_own_symlink`; solo en
  `reorganize`; tests
- [x] 1.3 Estado: aviso de modo reorganizar y `can_reorganize`

## 2. Plan (D-048)

- [x] 2.1 Migraciones: `reorg_plans`/`reorg_ops` (librería 9), `runs.kind` e índice `ops_src`
  (journal 3)
- [x] 2.2 Calcular el plan desde el journal: destino = ruta del enlace bajo la subcarpeta, prefijo
  opcional, conflictos que bloquean, carpetas vacías a quitar; tests
- [x] 2.3 Preflight: modo, raíz escribible, plan, destino, muestra de originales, aviso de otros
  programas

## 3. Aplicar, deshacer y recuperar (D-049)

- [x] 3.1 Aplicar por lotes: `rename` y reapuntar sus enlaces; el journal y la BD siguen a los
  ficheros; `EXDEV` para; un original cambiado falla y el resto sigue; tests
- [x] 3.2 Deshacer entera con vista previa y confirmación; no admite carpeta; tests
- [x] 3.3 Recuperación de operaciones pendientes mirando el disco; test

## 4. API, interfaz y MCP

- [x] 4.1 `/api/reorganize/plans` (listar, calcular, ver, operaciones, preflight, aplicar); deshacer
  por `/api/runs/{id}/undo`; test
- [x] 4.2 Página *Reorganizar originales*; *Ejecuciones* muestra y deshace reorganizaciones
- [x] 4.3 MCP: `draft_reorganization`, `list_reorganizations`, `get_reorganization`,
  `get_reorganization_ops`, `reorganization_preflight` y `apply_reorganization` (nivel
  `mcp_allow_reorganize`); `undo_run` de una reorganización pide ese permiso; tests

## 5. Cierre

- [x] 5.1 AGENTS.md (reglas 2, 4 y 5), decisiones, README, plantilla y CHANGELOG
- [x] 5.2 `openspec validate add-source-reorganization --strict`
