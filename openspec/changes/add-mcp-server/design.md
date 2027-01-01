# Design

## Context

Las reglas de agrupación e identificación (fases 2 y 3) dejan casos dudosos en `proposals` para
que el usuario decida (D-033). El MCP añade otra fuente de propuestas: una IA que lee lo mismo que
ve el usuario y sugiere correcciones. La seguridad del proyecto depende de que esa IA no pueda
escribir en disco ni decidir nada (D-021, regla 5 de `AGENTS.md`).

## Decisions

### D-043: MCP propio sobre HTTP en `/mcp`, sin dependencias nuevas
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Decisión:** se implementa el subconjunto de MCP que hace falta, JSON-RPC 2.0 por `POST /mcp`
  (transporte Streamable HTTP sin sesiones ni flujo SSE):
  - métodos `initialize`, `ping`, `tools/list` y `tools/call`;
  - las notificaciones reciben `202` sin cuerpo; `GET` y `DELETE` reciben `405`;
  - no se admiten lotes JSON-RPC;
  - versiones de protocolo 2025-06-18, 2025-03-26 y 2024-11-05.
  - El paquete `nassort/mcp/` solo importa servicios. Un test de capas le prohíbe importar la BD,
    el FS Guard, `os`, `pathlib`, `shutil`, `subprocess` y FastAPI.
  - La ruta HTTP está en `api/mcp.py`, y cada llamada se ejecuta en el pool de hilos.
- **Alternativas:**
  - SDK oficial `mcp`. Se descarta porque trae muchas dependencias y un servidor propio, y aquí
    solo hacen falta cuatro métodos.
  - stdio. Se descarta porque dentro del contenedor obliga a `docker exec`.

### D-044: Token obligatorio; sin token, el MCP está apagado
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Decisión:** el MCP solo responde con `Authorization: Bearer <mcp_token>`:
  - el token se compara en tiempo constante;
  - si `mcp_token` está vacío (el valor por defecto), responde `403` y explica cómo encenderlo;
  - con un token incorrecto responde `401`;
  - si llega un `Origin` de otro host, responde `403`, contra el DNS rebinding.
  - El token es un ajuste secreto: la API nunca lo devuelve y ninguna herramienta lo expone.
- **Alternativas:** abierto dentro de la LAN. Se descarta porque el puerto puede quedar expuesto
  por Tailscale.

### D-045: Lista cerrada de herramientas: leer y proponer
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Decisión:** las herramientas están en una tupla fija (`nassort.mcp.tools.TOOLS`).
  - Lectura: estado, raíces, series, detalle, matriz, versiones, vídeos sin grupo, búsqueda en el
    proveedor, propuestas, planes y operaciones, ejecuciones y salud de enlaces.
  - Propuestas, guardadas en `proposals` con autor `ai` y estado `pending`:
    - `identification`: grupos y candidato;
    - `mapping`: vídeo, temporada y episodio;
    - `group_edit`: nombre, variante, estado, unir o separar.
    - Cada una lleva un motivo (`reason`) que se muestra al usuario.
    - Se validan al crearlas: los grupos y ficheros existen y los valores tienen sentido.
  - `draft_plan` genera un plan con autor `ai`, que solo se guarda en la BD. Aplicarlo sigue
    pidiendo el preflight y la confirmación del usuario en la interfaz.
  - Aceptar una propuesta es una acción del usuario: el cambio queda con autor `user`. Primero se
    hace el cambio y después se marca la propuesta, así que si el cambio falla sigue pendiente.
  - Los errores de servicio vuelven como resultado con `isError`, no como error del protocolo, para
    que la IA pueda corregir sus argumentos.
- **Alternativas:** que la IA decida propuestas de confianza alta. Se descarta por D-021: nada de
  la IA se aplica sin una persona.

## Risks / Trade-offs

- Una IA puede crear muchas propuestas. Se pueden filtrar por tipo y rechazar; no hay límite de
  ritmo, porque el MCP lo usa el propio usuario con su token.
- `draft_plan` sobre un origen entero puede tardar. Se ejecuta en un hilo, no bloquea el servidor
  y no escribe en disco.
