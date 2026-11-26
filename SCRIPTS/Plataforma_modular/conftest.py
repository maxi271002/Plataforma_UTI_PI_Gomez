# -*- coding: utf-8 -*-
"""
conftest.py — Las pruebas automáticas usan una plataforma_uti.db temporal: no escriben en la real (alarmas, auditoría, órdenes).
Se define antes de que cualquier módulo importe persistencia.py.
"""
import os
import tempfile
from pathlib import Path

os.environ.setdefault("UTI_PLATAFORMA_DB", str(Path(tempfile.mkdtemp(prefix="uti_pruebas_")) / "plataforma_uti_prueba.db"))
