"""nas-sort: ordena librerías de series para Jellyfin sin tocar los originales."""

import os

# La imagen publicada la recibe del tag de git (NASSORT_VERSION, ver docker/Dockerfile y
# .github/workflows/release.yml). Fuera de una imagen publicada es "dev".
__version__ = os.environ.get("NASSORT_VERSION") or "dev"
