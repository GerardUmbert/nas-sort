# Agentes de IA (MCP)

nas-sort tiene un servidor [MCP](https://modelcontextprotocol.io) en `/mcp`. Con él, un agente de
IA compatible (un asistente de escritorio, un agente de código, uno propio) puede manejar nas-sort
por ti, con los permisos que le des.

## Permisos

| Permiso en *Ajustes* | Qué puede hacer el agente |
| --- | --- |
| Solo el token | Leer todo; proponer identificaciones, episodios y cambios de grupo; generar planes y planes de reorganización sin aplicarlos |
| + *Permitir al agente lanzar análisis y decidir propuestas* | Escanear, agrupar, identificar, analizar la calidad, comprobar enlaces, aceptar o rechazar propuestas y cancelar trabajos. Solo lee los originales |
| + *Permitir al agente aplicar, deshacer y reparar* | Aplicar planes, deshacer ejecuciones y reparar enlaces en el destino. Necesita el modo `write` y pasa por el mismo preflight y la misma confirmación que tú |
| + *Permitir al agente mover los ficheros originales* | Aplicar y deshacer [reorganizaciones de los originales](reorganizar.md). Necesita el modo `reorganize` |

Reglas que no dependen de los permisos:

- El agente **nunca** puede cambiar ajustes, el modo ni el token.
- Todo lo que hace queda con autor `ai`: lo ves en *Propuestas*, *Ejecuciones* y en cada grupo.
- Lo que aplique, lo puedes deshacer desde *Ejecuciones*.
- Las claves de TMDB, TheTVDB y Jellyfin nunca se le devuelven.
- Si cambias un permiso, reconecta el cliente para que vea la lista nueva de herramientas.

Lista completa de herramientas por nivel: [servidor MCP](../tecnica/mcp.md#herramientas).

## Conectar un cliente

1. En *Ajustes*, pon un **token MCP** largo y aleatorio, por ejemplo el resultado de
   `openssl rand -hex 32`. Mientras esté vacío, el MCP está apagado.
2. Configura el cliente con transporte HTTP:

    ```json
    {
      "mcpServers": {
        "nas-sort": {
          "type": "http",
          "url": "http://<ip-del-nas>:8737/mcp",
          "headers": { "Authorization": "Bearer <tu-token>" }
        }
      }
    }
    ```

    Por Tailscale, usa la URL de Tailscale del contenedor con `/mcp` al final.

3. Para apagarlo, borra el token.

## Ejemplos de lo que se le puede pedir

- *"¿Qué series están en revisión y por qué?"* (solo lectura)
- *"Propón la identificación de las series sin identificar de anime catala."* (proponer)
- *"Escanea la raíz 1, identifica lo que puedas y dime qué queda dudoso."* (trabajos)
- *"Genera el plan de Dragon Ball Z, compruébalo y aplícalo si no hay conflictos."* (aplicar)

El agente sigue el mismo camino que tú: `preflight_plan` le da el número de operaciones, y
`apply_plan` solo acepta ese número como confirmación.
