# Tasks

> Tests con árboles sintéticos y red falsa; la IA nunca toca ficheros.

## 1. Propuestas

- [x] 1.1 `ProposalsService.create` para `identification`, `mapping` y `group_edit`, con validación
- [x] 1.2 Aceptar los tipos nuevos con autor `user` (primero el cambio, luego la marca); tests

## 2. Servidor

- [x] 2.1 Protocolo (`initialize`, `ping`, `tools/list`, `tools/call`) en `nassort/mcp/server.py`
- [x] 2.2 Herramientas de lectura y de propuesta en una lista cerrada; tests
- [x] 2.3 `POST /mcp` con token, `Origin`, `202` para notificaciones y `405` para `GET`; tests
- [x] 2.4 Test de capas: el MCP solo importa servicios

## 3. Interfaz y documentación

- [x] 3.1 Pantalla de propuestas con los tipos nuevos, el motivo y un filtro por tipo
- [x] 3.2 Etiqueta del token en Ajustes, sección MCP en el README y CHANGELOG

## 4. Cierre

- [x] 4.1 `openspec validate add-mcp-server --strict`
- [ ] 4.2 Probar con un cliente MCP real contra el contenedor (lo hace el mantenedor)
