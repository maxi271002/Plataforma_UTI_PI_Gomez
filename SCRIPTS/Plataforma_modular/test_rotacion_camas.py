# -*- coding: utf-8 -*-
"""
test_rotacion_camas.py — Sugerencia de rotación de camas (rotacion_camas.py).

Uso (desde SCRIPTS\\Plataforma_modular):   python -m pytest test_rotacion_camas.py -v
No necesita benchmark_uti.db.
"""
import sys
from pathlib import Path

import pandas as pd

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))

import rotacion_camas as ROT  # noqa: E402

TODAS_OCUPADAS = {c: 100 + c for c in range(1, 16)}


def _ids(cola):
    return [x["cama"] for x in cola]


def test_sin_ordenes_las_libres_del_inicio_van_por_numero_de_box():
    base = {**TODAS_OCUPADAS, 4: None, 2: None, 9: None}
    assert _ids(ROT.cola_rotacion(base, [])) == [2, 4, 9]
    assert all(x["libre_desde_s"] is None for x in ROT.cola_rotacion(base, []))


def test_se_sugiere_la_que_se_desocupo_primero():
    ordenes = [(10, 7, None), (20, 8, None), (30, 9, None)]
    cola = ROT.cola_rotacion(TODAS_OCUPADAS, ordenes)
    assert _ids(cola) == [7, 8, 9] and ROT.sugerida(cola) == 7
    assert [x["libre_desde_s"] for x in cola] == [10.0, 20.0, 30.0]


def test_ejemplo_del_pedido_ingresar_a_otra_cama_no_cambia_el_criterio():
    """Se liberan 7, 8 y 9 (en ese orden); el ingreso va al 9: se sigue sugiriendo el 7 y el 9 sale de las posibilidades."""
    ordenes = [(10, 7, None), (20, 8, None), (30, 9, None), (40, 9, 555)]
    cola = ROT.cola_rotacion(TODAS_OCUPADAS, ordenes)
    assert _ids(cola) == [7, 8] and ROT.sugerida(cola) == 7
    # y sigue: el siguiente ingreso va al 8 → todavía se sugiere el 7
    cola = ROT.cola_rotacion(TODAS_OCUPADAS, ordenes + [(50, 8, 556)])
    assert _ids(cola) == [7]
    # y si ingresa el 7, ya no hay camas
    assert ROT.cola_rotacion(TODAS_OCUPADAS, ordenes + [(50, 8, 556), (60, 7, 557)]) == []


def test_una_cama_liberada_de_nuevo_vuelve_al_final_de_la_cola():
    ordenes = [(10, 3, None), (20, 5, None), (30, 3, 777), (40, 3, None)]       # el 3 se liberó, se ocupó y se liberó otra vez
    cola = ROT.cola_rotacion(TODAS_OCUPADAS, ordenes)
    assert _ids(cola) == [5, 3] and cola[1]["libre_desde_s"] == 40.0


def test_las_libres_del_inicio_van_antes_que_las_liberadas_en_la_corrida():
    base = {**TODAS_OCUPADAS, 12: None}
    cola = ROT.cola_rotacion(base, [(10, 1, None)])
    assert _ids(cola) == [12, 1]


def test_liberar_una_cama_ya_libre_no_cambia_el_orden():
    ordenes = [(10, 7, None), (20, 8, None), (30, 7, None)]                    # orden repetida sobre el 7 (ya libre)
    assert _ids(ROT.cola_rotacion(TODAS_OCUPADAS, ordenes)) == [7, 8]


def test_sin_camas_libres_no_hay_sugerencia():
    cola = ROT.cola_rotacion(TODAS_OCUPADAS, [])
    assert cola == [] and ROT.sugerida(cola) is None


def test_desde_la_tabla_de_persistencia_que_viene_de_la_mas_nueva_a_la_mas_vieja():
    df = pd.DataFrame([  # como persistencia.ordenes_adt: ORDER BY id DESC
        {"t_s": 40.0, "cama_id": 9, "estadia_id": 555.0, "operador": "x", "motivo": "ingreso"},
        {"t_s": 30.0, "cama_id": 9, "estadia_id": None, "operador": "x", "motivo": "alta"},
        {"t_s": 20.0, "cama_id": 8, "estadia_id": None, "operador": "x", "motivo": "alta"},
        {"t_s": 10.0, "cama_id": 7, "estadia_id": None, "operador": "x", "motivo": "alta"},
    ])
    assert _ids(ROT.cola_desde_tabla(TODAS_OCUPADAS, df)) == [7, 8]
    assert ROT.cola_desde_tabla(TODAS_OCUPADAS, pd.DataFrame()) == []


def test_con_persistencia_real(tmp_path):
    import persistencia as PE
    p = PE.Persistencia(tmp_path / "r.db")
    jefe = "DR. OLMOS, CARLOS (JEFATURA)"
    c = p.nueva_corrida(jefe, t_s=0)
    for t, cama in ((10, 7), (20, 8), (30, 9)):
        p.registrar_orden_adt(c, t, cama, None, jefe, "alta")
    p.registrar_orden_adt(c, 40, 9, 555, jefe, "ingreso")
    cola = ROT.cola_desde_tabla(TODAS_OCUPADAS, p.ordenes_adt(c))
    assert _ids(cola) == [7, 8]
    # coincide con la ocupación que calcula persistencia
    libres = [k for k, e in p.ocupacion(c, TODAS_OCUPADAS).items() if e is None]
    assert sorted(libres) == sorted(_ids(cola))


def test_las_libres_se_ordenan_con_la_sugerida_primero():
    cola = ROT.cola_rotacion(TODAS_OCUPADAS, [(10, 7, None), (20, 8, None), (30, 2, None)])
    assert ROT.ordenar_libres([2, 7, 8], cola) == [7, 8, 2]
    assert ROT.ordenar_libres([2, 7, 8, 11], cola) == [7, 8, 2, 11]            # lo que la cola no conoce, al final


def test_cuadro_en_pantalla_muestra_la_sugerida_y_la_cola_sin_advertencias():
    from streamlit.testing.v1 import AppTest
    codigo = (
        "import sys\n"
        f"sys.path.insert(0, {str(AQUI)!r})\n"
        "import rotacion_camas as ROT\n"
        "cola = ROT.cola_rotacion({c: 100 + c for c in range(1, 16)}, [(10, 7, None), (20, 8, None), (30, 9, None), (40, 9, 555)])\n"
        "ROT.mostrar(cola, lambda c: f'BOX-{c:02d}')\n"
    )
    at = AppTest.from_string(codigo, default_timeout=30).run()
    assert not at.exception
    texto = " ".join(m.value for m in at.markdown)
    assert "PROXIMA CAMA SUGERIDA" in texto and "BOX-07" in texto and "BOX-08" in texto
    assert "BOX-09" not in texto                                                # ocupada: salió de las posibilidades
    assert not at.warning and not at.error                                      # si se ingresó a otra cama, no se advierte nada
    assert "120" not in texto and "higiene" not in texto.lower()
