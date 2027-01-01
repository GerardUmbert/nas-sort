# docs/

| Ruta | Qué es |
| --- | --- |
| `site/` | Web pública de GitHub Pages: inicio, funciones e instalación. HTML y CSS sin dependencias |
| `wiki/` | Guía de uso y documentación técnica (MkDocs Material), publicada en `/wiki/` |
| `build.py` | Construye las dos en `_site/` (ignorado por git) |
| `PLAN.md` | Plan maestro inicial. Si contradice una spec o una decisión, mandan estas |
| `ui-brief.md` | Brief de la interfaz |

## Ver en local

```sh
python -m venv .venv-docs
.venv-docs/bin/pip install -r docs/wiki/requirements.txt    # Windows: .venv-docs\Scripts\pip
.venv-docs/bin/python docs/build.py
.venv-docs/bin/python -m http.server -d _site               # http://localhost:8000
```

Para editar la documentación con recarga automática:
`mkdocs serve -f docs/wiki/mkdocs.yml` (solo la parte `wiki/`, en la raíz).

## Publicar

Se publica sola al empujar un tag `v*.*.*` (job `pages` de `.github/workflows/release.yml`),
nunca con commits. La primera vez hay que activar *Settings → Pages → Source: GitHub Actions*.
Mientras el repo sea privado, el job se salta: el plan gratuito no admite Pages en privados.

## Al cambiar algo

- Una función nueva: su página en `wiki/content/guia/` y, si se ve en la web, en `site/features.html`.
- Un detalle técnico: `wiki/content/tecnica/`.
- `CHANGELOG.md` y `openspec/decisions.md` se incluyen tal cual; no se copian.
- Páginas nuevas: añádelas a `nav` en `wiki/mkdocs.yml`. `build.py` construye con `--strict`: un
  enlace roto hace fallar la construcción.
