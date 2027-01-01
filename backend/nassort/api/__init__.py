"""Routers HTTP. Solo validan la entrada y llaman a `services/` o `jobs/`: sin lógica de dominio.

No pueden importar `nassort.db` ni `nassort.fsguard` (lo comprueba `tests/test_lint_layers.py`).
"""
