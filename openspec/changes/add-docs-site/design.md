# Design

## Context

Los minutos de GitHub Actions del repositorio son limitados, y la regla del proyecto es que nada
se lance con commits. La documentación tiene que poder verse y comprobarse en local, y
publicarse sin un workflow aparte.

## Decisions

### D-050: Web y documentación en GitHub Pages, publicadas solo con las versiones
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Decisión:**
  - La web (`docs/site/`) es HTML y CSS propios, sin CDN ni build. La documentación
    (`docs/wiki/`) usa MkDocs Material.
  - `docs/build.py` las junta en `_site/`: la web en la raíz y la documentación en `wiki/`.
    Construye con `--strict`.
  - Se publican con el job `pages` de `release.yml`, solo con tags `v*.*.*`. Los tags `dev-v*.*.*`
    no publican la web.
  - El CHANGELOG y el índice de decisiones se incluyen desde sus ficheros, para no duplicarlos.
  - La documentación describe el código actual. `docs/PLAN.md` queda como plan inicial.
- **Alternativas:**
  - Workflow `on: push` a `main` con cambios en `docs/`, como en otros proyectos. Se descarta por
    la regla de CI del proyecto.
  - Wiki de GitHub. Se descarta porque no se versiona con el código ni se revisa en los commits.
  - Publicar desde una rama `gh-pages` construida en local. Se descarta porque obliga a empujar
    otra rama a mano y se desincroniza de las versiones.

## Risks / Trade-offs

- La web solo se actualiza al publicar una versión. Los cambios de documentación entre versiones
  se ven en el repositorio, no en la web.
- Mientras el repositorio sea privado, el job `pages` se salta: el plan gratuito no admite Pages
  en privados. Si es público pero Pages no está activado, el job falla; la imagen y la release ya
  se han publicado en el otro job.
