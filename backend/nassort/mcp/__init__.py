"""Servidor MCP (D-021, D-043): una IA puede leer y crear propuestas, nunca aplicar.

- Solo usa servicios (`nassort.services`); no importa la BD, el FS Guard ni `os`.
- Las herramientas están en una lista cerrada (`tools.TOOLS`). No hay ninguna que aplique o
  deshaga planes, cambie ajustes o escriba en disco.
"""
