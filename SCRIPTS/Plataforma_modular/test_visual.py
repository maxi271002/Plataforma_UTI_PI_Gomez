# -*- coding: utf-8 -*-
"""
test_visual.py — Criterios visuales de las alarmas (presentacion_alarmas.py, IEC 60601-1-8).

Uso (desde SCRIPTS\\Plataforma):   python -m pytest test_visual.py -v
"""
import re
import sys
from pathlib import Path

import pandas as pd

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))

import presentacion_alarmas as PA  # noqa: E402


def _eventos(filas):
    return pd.DataFrame(filas, columns=["cama_id", "nivel", "t_fin_s", "reconocido_por"])


def test_parpadeo_dentro_de_los_rangos_de_la_norma():
    assert 1.4 <= PA.PARPADEO_HZ["CRITICA"] <= 2.8          # prioridad alta
    assert 0.4 <= PA.PARPADEO_HZ["ADVERTENCIA"] <= 0.8      # prioridad media
    css = PA.css_parpadeo()
    for nivel, hz in PA.PARPADEO_HZ.items():
        m = re.search(rf"\.{PA.CLASE_PARPADEO[nivel]} \{{[^}}]*animation-duration: ([0-9.]+)s", css)
        assert m and abs(float(m.group(1)) - 1.0 / hz) < 1e-3, nivel
    assert "parp-" in css and "steps(1, end)" in css          # 50 % encendido, 50 % apagado


def test_la_falla_tecnica_no_parpadea():
    assert PA.clase_parpadeo("REQUIERE REVISION", False) == ""
    assert PA.clase_parpadeo("ESTABLE", False) == ""
    assert PA.marca_html("REQUIERE REVISION", False) == ""


def test_reconocida_queda_fija():
    assert PA.clase_parpadeo("CRITICA", False) == "parp-critica"
    assert PA.clase_parpadeo("CRITICA", True) == ""
    assert "class=" not in PA.marca_html("CRITICA", True)      # la marca se ve, pero no titila
    assert "!!!" in PA.marca_html("CRITICA", True) and "!!" in PA.marca_html("ADVERTENCIA", False)


def test_pendientes_toma_solo_clinicas_abiertas_y_sin_reconocer():
    ev = _eventos([
        (1, "CRITICA", None, None),                  # abierta, sin reconocer -> cuenta
        (1, "ADVERTENCIA", None, None),              # misma cama, menor nivel -> gana la crítica
        (2, "ADVERTENCIA", None, None),              # cuenta
        (3, "CRITICA", None, "OPERADOR"),            # reconocida -> no cuenta
        (4, "CRITICA", 120.0, None),                 # ya terminó -> no cuenta
        (5, "REQUIERE REVISION", None, None),        # técnica -> no cuenta
    ])
    assert PA.pendientes_por_cama(ev) == {1: "CRITICA", 2: "ADVERTENCIA"}
    assert PA.pendientes_por_cama(_eventos([])) == {}
    assert PA.pendientes_por_cama(None) == {}


def test_el_rojo_esta_reservado_al_nivel_critico():
    """En la interfaz el rojo solo entra por la constante de alarma crítica; ningún parámetro ni onda lo usa."""
    fuente = (AQUI / "Interfaz_uti_db.py").read_text(encoding="utf-8")
    assert PA.ROJO.upper() not in fuente.upper()                           # sin literales rojos sueltos
    for color in (PA.COLOR_FC, PA.COLOR_SPO2, PA.COLOR_PA, PA.COLOR_PA_SUAVE, PA.COLOR_FR):
        assert color.upper() not in (PA.ROJO.upper(), PA.AMARILLO.upper(), PA.CIAN.upper())
    assert PA.COLOR_ESTADO["CRITICA"] == PA.ROJO and PA.COLOR_ESTADO["ADVERTENCIA"] == PA.AMARILLO
    assert PA.COLOR_ESTADO["REQUIERE REVISION"] == PA.CIAN


# ------------------------------------------------------------------------------------------------ orden de las camas por prioridad
def _cama(estado, sin_reconocer=False, n=1):
    return {"ocupada": True, "estado": estado, "sin_reconocer": sin_reconocer, "n_activas": n}


def test_orden_por_prioridad_de_alarma():
    camas = {1: _cama("ESTABLE", n=0), 2: _cama("ADVERTENCIA"), 3: _cama("CRITICA", sin_reconocer=True), 4: {"ocupada": False},
             5: _cama("REQUIERE REVISION"), 6: _cama("CRITICA", sin_reconocer=False)}
    assert PA.orden_por_prioridad(camas) == [3, 6, 2, 5, 1, 4]       # crítica, crítica reconocida, advertencia, técnica, estable, libre


def test_dentro_del_mismo_nivel_van_primero_sin_reconocer_luego_mas_alarmas_y_luego_el_box():
    camas = {1: _cama("ADVERTENCIA", True, 1), 2: _cama("ADVERTENCIA", False, 3), 3: _cama("ADVERTENCIA", True, 2),
             4: _cama("ADVERTENCIA", True, 2), 5: _cama("ADVERTENCIA", False, 3)}
    assert PA.orden_por_prioridad(camas) == [3, 4, 1, 2, 5]


def test_las_camas_libres_van_al_final_y_el_orden_es_estable():
    camas = {c: {"ocupada": False} for c in (3, 1, 2)}
    camas[9] = _cama("ESTABLE", n=0)
    assert PA.orden_por_prioridad(camas) == [9, 1, 2, 3]
    assert PA.orden_por_prioridad(camas) == PA.orden_por_prioridad(dict(reversed(list(camas.items()))))   # no depende del orden de entrada
    assert PA.orden_por_prioridad({}) == []


def test_el_orden_solo_usa_lo_que_esta_activo_ahora():
    import inspect
    assert not any(p in inspect.signature(PA.clave_prioridad).parameters for p in ("t_s", "tiempo", "historial", "desde"))
    assert "tiempos ni historial" in PA.clave_prioridad.__doc__
