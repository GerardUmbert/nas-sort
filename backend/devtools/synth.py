"""Generador de árboles sintéticos para pruebas (nunca toca carpetas reales).

Dos entradas:

- YAML (`tests/trees/*.yaml`): carpetas como mapas, ficheros como claves con un tamaño nominal.
  Admite rangos `{001..153}` y listas `{001..040,042..153}` en los nombres.
- `inventario.tsv` (D-013): `find -printf '%s\\t%T@\\t%i\\t%n\\t%p\\n'`. Se recrean las rutas con
  ficheros vacíos bajo la carpeta indicada.

Cada fichero recibe como contenido su ruta relativa (unos bytes), para que todos tengan un hash
distinto. El tamaño nominal se guarda en el manifiesto, no se reserva en disco.

Uso: python -m devtools.synth <arbol.yaml|inventario.tsv> <carpeta-vacía>
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

import yaml

_SIZE_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([KMGT]?)i?B?\s*$", re.IGNORECASE)
_BRACE_RE = re.compile(r"\{([^{}]+)\}")
_UNITS = {"": 1, "K": 1024, "M": 1024**2, "G": 1024**3, "T": 1024**4}
_FORBIDDEN_PREFIXES = ("/mnt/", "/media/", "/boot/", "/srv/", "/volume")


class UnsafeTargetError(RuntimeError):
    pass


@dataclass(frozen=True)
class SynthFile:
    path: PurePosixPath
    nominal_size: int


def parse_size(value: object) -> int:
    if value is None:
        return 0
    if isinstance(value, int):
        return value
    m = _SIZE_RE.match(str(value))
    if not m:
        raise ValueError(f"Tamaño no válido: {value!r}")
    return int(float(m.group(1)) * _UNITS[m.group(2).upper()])


def _expand_item(item: str) -> list[str]:
    if ".." not in item:
        return [item]
    a, b = item.split("..", 1)
    width = len(a) if a.startswith("0") else 0
    return [str(i).zfill(width) for i in range(int(a), int(b) + 1)]


def expand_name(name: str) -> list[str]:
    m = _BRACE_RE.search(name)
    if not m:
        return [name]
    values = [v for item in m.group(1).split(",") for v in _expand_item(item.strip())]
    head, tail = name[: m.start()], name[m.end() :]
    return [n for v in values for n in expand_name(f"{head}{v}{tail}")]


_ROOT = PurePosixPath()


def walk_tree(node: dict, prefix: PurePosixPath = _ROOT) -> Iterator[SynthFile]:
    for raw_name, value in node.items():
        for name in expand_name(str(raw_name)):
            if "/" in name or name in ("", ".", ".."):
                raise ValueError(f"Nombre no válido en el árbol: {name!r}")
            path = prefix / name
            if isinstance(value, dict):
                yield from walk_tree(value, path)
            else:
                yield SynthFile(path, parse_size(value))


def load_yaml(path: Path) -> list[SynthFile]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return list(walk_tree(data.get("tree", {})))


def load_inventory(path: Path, strip_prefix: str | None = None) -> list[SynthFile]:
    """Lee un inventario TSV. Las rutas absolutas pasan a relativas (sin el prefijo común)."""
    rows: list[tuple[int, str]] = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        parts = line.split("\t", 4)
        if len(parts) != 5:
            raise ValueError(f"Línea {lineno}: se esperaban 5 columnas separadas por tabulador")
        rows.append((int(parts[0]), parts[4]))
    if strip_prefix is None and rows:
        strip_prefix = _common_dir([p for _, p in rows])
    files = []
    for size, raw in rows:
        rel = PurePosixPath(raw).relative_to(strip_prefix) if strip_prefix else PurePosixPath(raw)
        if rel.is_absolute() or ".." in rel.parts:
            raise ValueError(f"Ruta no válida en el inventario: {raw}")
        files.append(SynthFile(rel, size))
    return files


def _common_dir(paths: list[str]) -> str:
    split = [PurePosixPath(p).parent.parts for p in paths]
    common: list[str] = []
    for parts in zip(*split, strict=False):
        if all(p == parts[0] for p in parts):
            common.append(parts[0])
        else:
            break
    return str(PurePosixPath(*common)) if common else ""


def _check_target(root: Path) -> None:
    resolved = root.resolve()
    posix = resolved.as_posix()
    if any(posix.startswith(p) for p in _FORBIDDEN_PREFIXES):
        raise UnsafeTargetError(f"Me niego a generar dentro de {resolved}: parece una ruta real")
    if resolved.exists() and any(resolved.iterdir()):
        raise UnsafeTargetError(f"La carpeta {resolved} no está vacía")


def materialize(files: list[SynthFile], root: Path) -> dict[str, int]:
    """Crea los ficheros bajo `root` (vacía o inexistente). Devuelve ruta relativa → tamaño."""
    _check_target(root)
    root.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, int] = {}
    for f in files:
        dest = root.joinpath(*f.path.parts)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(str(f.path).encode("utf-8"))
        manifest[str(f.path)] = f.nominal_size
    return manifest


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("source", type=Path, help="árbol .yaml o inventario .tsv")
    ap.add_argument("target", type=Path, help="carpeta vacía donde generar")
    args = ap.parse_args(argv)
    files = (
        load_inventory(args.source)
        if args.source.suffix.lower() == ".tsv"
        else load_yaml(args.source)
    )
    manifest = materialize(files, args.target)
    print(f"{len(manifest)} ficheros generados en {args.target.resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
