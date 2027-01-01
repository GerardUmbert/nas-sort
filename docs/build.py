"""Construye la web de GitHub Pages en `_site/`: la web (docs/site) en la raíz y la documentación
(MkDocs, docs/wiki) en `_site/wiki/`. Lo usan el CI y quien quiera verla en local:

    pip install -r docs/wiki/requirements.txt
    python docs/build.py
    python -m http.server -d _site

Solo escribe dentro de `_site/` del repositorio.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "_site"
SITE = REPO / "docs" / "site"
WIKI = REPO / "docs" / "wiki" / "mkdocs.yml"
ICON = REPO / "frontend" / "public" / "icon.svg"


def main() -> int:
    if OUT.exists():
        shutil.rmtree(OUT)
    shutil.copytree(SITE, OUT)
    shutil.copy2(ICON, OUT / "assets" / "icon.svg")
    (OUT / ".nojekyll").write_text("", encoding="utf-8")
    cmd = [sys.executable, "-m", "mkdocs", "build", "--strict", "-f", str(WIKI),
           "-d", str(OUT / "wiki")]  # fmt: skip
    return subprocess.call(cmd, cwd=REPO)


if __name__ == "__main__":
    raise SystemExit(main())
