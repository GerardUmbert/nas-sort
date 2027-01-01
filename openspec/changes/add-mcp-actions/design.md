# Design

## Context

Con D-045, un agente solo podía leer y proponer, y el usuario tenía que ir a la interfaz para
todo lo demás. El mantenedor quiere manejar nas-sort entero a través de un agente.

## Decisions

### D-046: Niveles de permisos del MCP, apagados por defecto
- **Fecha:** 2027-01-01 · **Estado:** aceptada · **Sustituye a:** D-021 y D-045 (en lo que
  prohibían aplicar y lanzar trabajos)
- **Decisión:** las herramientas del MCP tienen un nivel:
  - `read` y `propose` funcionan siempre con el token, como en D-045.
  - `jobs` funciona con `mcp_allow_jobs`:
    - lanzar escaneo, agrupación, identificación, `ffprobe` y comprobación de enlaces;
    - aceptar o rechazar propuestas;
    - cancelar trabajos.
  - `apply` funciona con `mcp_allow_apply`: aplicar un plan, deshacer una ejecución y reparar
    enlaces.
    - Usa los mismos servicios que la interfaz: modo `write`, orígenes en solo lectura, preflight
      correcto y `confirm` igual al número de operaciones (o de entradas que se quitan al
      deshacer).
    - Si algo falla, el agente recibe las comprobaciones que fallaron.
  - `tools/list` solo incluye los niveles permitidos. Llamar a una herramienta desactivada
    devuelve `isError` con el nombre del ajuste que hay que activar.
  - Ninguna herramienta cambia ajustes, el modo ni el token. Los permisos solo se conceden desde
    la interfaz.
  - Todo lo que hace el agente queda con autor `ai`: trabajos, ejecuciones del journal, decisión
    de propuestas (`decided_by = 'ai'`, migración 8) y cambios que resultan de aceptarlas.
  - Las asignaciones manuales con autor `ai` se protegen de los recálculos automáticos, igual que
    las del usuario: son decisiones tomadas por orden del usuario.
- **Alternativas:**
  - Un único permiso para todo. Se descarta porque analizar solo escribe en `/config`, mientras
    que aplicar escribe en la librería que ve Jellyfin.
  - Que el agente active sus propios permisos. Se descarta: el usuario concede los permisos desde
    la interfaz.

## Risks / Trade-offs

- Un agente con `mcp_allow_apply` puede llenar el destino con un plan malo. Tiene los mismos
  límites que la interfaz: solo el destino, nunca sobrescribe, y todo se puede deshacer.
- Los clientes MCP guardan la lista de herramientas al conectar. Tras cambiar un permiso, hay que
  reconectar el cliente para ver las nuevas. Las llamadas a herramientas desactivadas se
  rechazan siempre.
