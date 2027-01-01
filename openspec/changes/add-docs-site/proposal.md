# Proposal

## Why

Hasta ahora la única documentación era el README y los documentos de OpenSpec. Quien instala
nas-sort necesita una explicación de qué hace y cómo se usa, paso a paso. Quien colabora necesita
una descripción técnica de cómo funciona por dentro. Es el mismo patrón que los otros proyectos
del mantenedor: una web en GitHub Pages con las funciones y la instalación, y una documentación
técnica completa.

## What Changes

- `docs/site/`: web estática sin dependencias, con tres páginas: inicio, funciones e instalación.
- `docs/wiki/`: guía de uso y documentación técnica con MkDocs Material, publicada en `/wiki/`.
  Incluye tal cual `CHANGELOG.md` y `openspec/decisions.md`.
- `docs/build.py`: construye las dos en `_site/`, en modo estricto (un enlace roto es un error).
- Job `pages` en `.github/workflows/release.yml`, **solo con tags `v*.*.*`**. No hay workflows
  nuevos ni disparadores por commits, ramas o pull requests.
- `AGENTS.md`: regla para mantener la documentación al día.

Decisión nueva: D-050.

## Capabilities

### New Capabilities
- `documentation`: web y documentación publicadas, y cuándo se publican.

## Impact

- Sin cambios en el código de la aplicación.
- CI: un job más en el único workflow, con `timeout-minutes`. La primera vez hay que activar
  *Settings → Pages → Source: GitHub Actions* en el repositorio.
- Un repositorio privado necesita un plan de GitHub que permita Pages en privados. Además, la web
  publicada es pública aunque el código no lo sea.
