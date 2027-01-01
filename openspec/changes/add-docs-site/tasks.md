# Tasks

## 1. Web

- [x] 1.1 `docs/site/`: inicio, funciones e instalación, con CSS y JS propios
- [x] 1.2 Icono copiado del frontend al construir

## 2. Documentación

- [x] 2.1 MkDocs Material en `docs/wiki/` (castellano, modo claro y oscuro, búsqueda, diagramas)
- [x] 2.2 Guía de uso: primeros pasos, fuentes, identificación, plan, aplicar, calidad, reorganizar,
  MCP, ajustes y problemas frecuentes
- [x] 2.3 Técnica: arquitectura, seguridad, BD, journal, análisis, planificador, reorganización,
  API, MCP y desarrollo
- [x] 2.4 Referencia: CHANGELOG y decisiones incluidos desde sus ficheros; glosario

## 3. Construcción y publicación

- [x] 3.1 `docs/build.py` en modo estricto; `_site/` ignorado por git
- [x] 3.2 Job `pages` en `release.yml`, solo con `v*.*.*`, con `timeout-minutes`
- [x] 3.3 README, plantilla de Unraid y `AGENTS.md` enlazan la documentación
- [x] 3.4 `openspec validate add-docs-site --strict`
