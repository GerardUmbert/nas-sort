# Proposal

## Why

Los planes de la fase 4 solo se ven y se exportan. Para que Jellyfin vea la librería ordenada hay
que aplicarlos en el destino, con todas las garantías del PLAN §5 y §7.8–7.10: comprobaciones
previas, journal antes de cada operación, idempotencia, deshacer, recuperación tras una caída y
salud de los enlaces cuando un original se mueve fuera de nas-sort.

## What Changes

- Preflight por plan: modo `write`, orígenes montados en solo lectura, destino escribible y
  registrado, plan no bloqueado, objetivos dentro de orígenes montados, enlace de prueba creado,
  resuelto y quitado (con journal), espacio libre y una muestra de originales sin cambios.
- Ejecución (`apply`) como trabajo de escritura: confirmación con el número de operaciones,
  `pending` → FS Guard → verificación → `done`/`skipped`/`failed`; el original cambiado desde el
  escaneo bloquea su operación; `ENOSPC` detiene la ejecución; pausa entre operaciones y
  cancelación.
- Deshacer por ejecución completa o por carpeta, con vista previa (`dry_run`), en orden inverso y
  solo lo que sigue siendo nuestro.
- Recuperación al arrancar: operaciones `pending` se comprueban en disco y se cierran.
- Salud de enlaces: comprobación de los enlaces creados, candidatos para los rotos y reparación
  (quitar el enlace propio y crear otro) registrada y deshacible.
- Páginas Ejecuciones y Salud de enlaces; botón de aplicar en el plan.

Decisiones nuevas: D-037, D-038, D-039.

## Capabilities

### New Capabilities
- `link-execution`: preflight, ejecución, deshacer y recuperación.
- `link-health`: comprobación y reparación de enlaces.

### Modified Capabilities

Ninguna.

## Impact

- Código: `services/execution.py`, `services/links.py`, `api/runs.py`, migración 6 de
  `library.db`, páginas nuevas.
- Disco: escribe **solo** en la raíz de destino y **solo** a través del FS Guard. Lee los originales
  (`lstat`) para comprobar que no han cambiado.
