"""Servidor MCP (D-043, D-044, D-046): un agente maneja nas-sort con los permisos del usuario.

- Solo usa servicios (`nassort.services`); no importa la BD, el FS Guard ni `os`.
- Las herramientas están en una lista cerrada por niveles (`tools.TOOLS`). Sin permisos extra solo
  lee y propone; ninguna cambia ajustes, el modo ni el token.
"""
