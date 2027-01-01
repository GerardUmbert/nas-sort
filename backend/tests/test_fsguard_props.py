"""Propiedad: ninguna ruta de destino aceptada queda fuera del destino ni dentro del origen."""

import os
from pathlib import Path

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from nassort.fsguard import OperationRefusedError
from tests.conftest import make_guard

segment = st.sampled_from(
    ["..", ".", "", "media", "dest", "Serie", "Season 01", "a", "ñ", "x.mkv", "..."]
)
paths = st.lists(segment, min_size=0, max_size=6)


@settings(max_examples=400, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(parts=paths, absolute_from=st.sampled_from(["dest", "tmp", "source", "relative"]))
def test_ninguna_ruta_aceptada_escapa(roots, tmp_path, parts, absolute_from):
    source, dest = roots
    g = make_guard(source, dest)
    base = {"dest": str(dest), "tmp": str(tmp_path), "source": str(source), "relative": ""}[
        absolute_from
    ]
    raw = os.path.join(base, *parts) if parts else base
    try:
        accepted = g.check_dest(Path(raw) if raw else Path("."))
    except OperationRefusedError:
        return
    real_parent = Path(os.path.realpath(accepted.parent))
    real_dest = Path(os.path.realpath(dest))
    real_source = Path(os.path.realpath(source))
    assert accepted != g.dests[0]
    assert accepted.is_relative_to(g.dests[0])
    assert real_parent == real_dest or real_parent.is_relative_to(real_dest)
    assert not real_parent.is_relative_to(real_source)
    assert ".." not in Path(raw).parts
