# Proposal

## Why

D-021 prometió un servidor MCP para que una IA analice la librería y proponga cambios. Una IA es
útil justo donde fallan las reglas: nombres raros, episodios sin número y grupos mal partidos. Pero
no puede tocar nada por su cuenta: todo lo que proponga tiene que pasar por el usuario.

## What Changes

- Servidor MCP en `POST /mcp` (JSON-RPC 2.0, transporte HTTP sin sesiones), en el mismo puerto de
  la interfaz.
  - Protegido con un token (`mcp_token` en Ajustes). Sin token, el servidor está apagado.
- Herramientas de lectura:
  - estado y raíces;
  - series, detalle, matriz de episodios, versiones y vídeos sin grupo;
  - búsqueda en TMDB o TheTVDB;
  - propuestas, planes, ejecuciones y salud de enlaces.
- Herramientas de propuesta:
  - identificar grupos;
  - asignar un vídeo a un episodio;
  - corregir un grupo: renombrar, cambiar la variante o el estado, unir o separar.
  - generar un plan borrador, que solo se guarda en la base de datos.
- No hay ninguna herramienta que aplique o deshaga planes, repare enlaces, escanee, cambie ajustes
  o escriba en disco.
- La pantalla de propuestas muestra los tipos nuevos y el motivo. Aceptar deja el cambio con autor
  `user`.

Decisiones nuevas: D-043, D-044, D-045.

## Capabilities

### New Capabilities
- `mcp-server`: transporte, token, lista cerrada de herramientas y propuestas de la IA.

## Impact

- Código: paquete `nassort/mcp/`, ruta `api/mcp.py`, `services/proposals.py` (crear propuestas y
  aceptar los tipos nuevos), pantalla de propuestas y etiqueta en Ajustes.
- Disco: ninguna escritura nueva. El MCP solo escribe filas en `proposals` y `plans`.
- Dependencias: ninguna; el protocolo se implementa a mano (unas 100 líneas).
