# Proposal

## Why

El mantenedor quiere que un agente siga sus órdenes por MCP sin tener que tocar la interfaz:
escanear, identificar, decidir propuestas y aplicar o deshacer planes. D-021 y D-045 solo dejaban
leer y proponer.

## What Changes

- Dos ajustes nuevos, apagados por defecto:
  - `mcp_allow_jobs`: el agente puede lanzar trabajos de análisis y decidir propuestas.
    - Trabajos: escanear, agrupar, identificar, `ffprobe` y comprobar enlaces.
    - También puede aceptar o rechazar propuestas y cancelar trabajos.
    - Solo leen los originales y escriben en `/config`.
  - `mcp_allow_apply`: el agente puede aplicar, deshacer y reparar en el destino.
    - Pasa por las mismas comprobaciones que la interfaz: modo escritura, preflight y confirmación
      con el número de operaciones.
    - Todo va por el FS Guard y nunca toca los originales.
- Herramientas de lectura nuevas, siempre disponibles: estado de trabajos, preflight y vista
  previa de deshacer.
- `tools/list` solo muestra las herramientas de los niveles permitidos. Llamar a una desactivada
  devuelve un error que dice qué ajuste activar.
- Lo que hace el agente queda con autor `ai`: trabajos, ejecuciones, propuestas decididas y
  asignaciones. Sus asignaciones manuales se protegen de los recálculos igual que las del usuario.
- Migración 8: `proposals.decided_by` admite `ai`.
- Sigue sin haber herramientas que cambien ajustes, el modo o el token.

Decisión nueva: D-046, que sustituye a D-021 y D-045 en lo que limitaban.

## Capabilities

### Modified Capabilities
- `mcp-server`: niveles de permisos y herramientas de trabajos y de aplicar.

## Impact

- Código: `mcp/tools.py` y `mcp/server.py`, `services/settings.py` (ajustes sí/no),
  `services/proposals.py` (decide `user` o `ai`), `services/identify.py` (protege las asignaciones
  `ai`), `jobs/manager.py` (`recent`), migración 8 y Ajustes en la interfaz.
- Disco: con `mcp_allow_apply`, el agente escribe en el destino como la interfaz. Los originales
  siguen en solo lectura.
