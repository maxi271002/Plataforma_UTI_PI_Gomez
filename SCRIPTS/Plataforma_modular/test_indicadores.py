# -*- coding: utf-8 -*-
"""
test_indicadores.py — Fichas técnicas de los indicadores.

Uso (desde SCRIPTS\\Plataforma_modular):   python -m pytest test_indicadores.py -v
"""
import sys
from pathlib import Path

import pandas as pd
import pytest

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))

import fichas_kpi as FK  # noqa: E402
import roles as RO  # noqa: E402


@pytest.fixture(scope="module")
def kp():
    return pd.read_csv(AQUI / "kpis_gestion_demo.csv", encoding="utf-8-sig")


# ------------------------------------------------------------------------------------------------ fichas técnicas
def test_todo_indicador_del_csv_tiene_ficha_y_viceversa(kp):
    sin_ficha, sin_fila = FK.faltantes(kp)
    assert sin_ficha == [] and sin_fila == []


def test_las_fichas_no_se_repiten():
    claves = [(f["ambito"], f["categoria"], f["indicador"]) for f in FK.FICHAS]
    assert len(claves) == len(set(claves))


def test_cada_ficha_tiene_los_elementos_de_la_metodologia():
    obligatorios = ["indicador", "descripcion", "formula", "frecuencia", "fuente", "responsable_medicion", "responsable_analisis", "meta",
                    "donde_se_calcula", "verificacion"]
    for f in FK.FICHAS:
        assert set(FK.CAMPOS) - {"subgrupos"} <= set(f), f["indicador"]
        for c in obligatorios:
            assert str(f[c]).strip(), (f["indicador"], c)
        assert f["ambito"] in FK.AMBITOS


def test_las_fichas_no_fijan_metas_ni_rangos():
    for f in FK.FICHAS:
        assert f["meta"] == FK.META_SIN, f["indicador"]
    texto = " ".join(str(v) for f in FK.FICHAS for k, v in f.items() if k != "limitaciones").lower()
    for palabra in ("semáforo verde", "meta:", "objetivo de", "rango normal", "valores normales"):
        assert palabra not in texto


def test_la_tabla_toma_unidad_estado_y_subgrupos_del_csv(kp):
    t = FK.tabla_fichas(kp)
    hist = t[t["ambito"] == FK.AMBITO_HIST]
    assert len(hist) == len(kp.groupby(["categoria", "indicador"]))
    for _, f in hist.iterrows():
        filas = kp[(kp["categoria"] == f["categoria"]) & (kp["indicador"] == f["indicador"])]
        unidad = filas["unidad"].iloc[0]
        assert f["unidad"] == ("" if pd.isna(unidad) else unidad), f["indicador"]
        assert f["estado"] == filas["estado"].iloc[0], f["indicador"]
    unidades = t[t["indicador"] == "Admisiones según unidad de ingreso a UTI"].iloc[0]
    assert set(unidades["subgrupos"].split(", ")) == {"CCU", "CSRU", "MICU", "SICU", "TSICU"}


def test_la_tabla_funciona_sin_csv_y_filtra_por_ambito():
    t = FK.tabla_fichas(None)
    assert len(t) == len(FK.FICHAS) and (t["subgrupos"] == "").all()
    assert set(FK.tabla_fichas(None, FK.AMBITO_ALARMAS)["ambito"]) == {FK.AMBITO_ALARMAS}
    assert set(FK.tabla_fichas(None, [FK.AMBITO_VIVO, FK.AMBITO_CALIDAD])["ambito"]) == {FK.AMBITO_VIVO, FK.AMBITO_CALIDAD}


def test_las_fichas_de_los_indicadores_en_vivo_coinciden_con_el_panel():
    """Cada tarjeta del panel general tiene su ficha (si cambia una tarjeta o una ficha, esta prueba avisa)."""
    codigo = (AQUI / "Interfaz_uti_db.py").read_text(encoding="utf-8")
    tarjeta_a_ficha = {
        "OCUPACION": "Ocupación de camas", "ESTANCIA HASTA AHORA (PROMEDIO)": "Estancia hasta ahora (promedio)",
        "ALARMAS ACTIVAS": "Alarmas activas", "ALARMAS REGISTRADAS": "Alarmas registradas",
        "TIEMPO MEDIO HASTA RECONOCER": "Tiempo medio hasta reconocer", "CAMAS CON NEWS2 ≥ 5": "Camas con NEWS2 ≥ 5",
        "NEWS2 PROMEDIO": "NEWS2 promedio", "CAMAS CON qSOFA POSITIVO": "Camas con qSOFA positivo",
        "SOFA PARCIAL PROMEDIO (≥)": "SOFA parcial promedio (≥)", "PAQUETES RECIBIDOS": "Paquetes recibidos",
        "MEDIDAS RECHAZADAS": "Medidas rechazadas", "EVENTOS DE CALIDAD": "Eventos de calidad", "PAQUETES FALTANTES": "Paquetes faltantes"}
    en_fichas = {f["indicador"] for f in FK.FICHAS if f["ambito"] != FK.AMBITO_HIST}
    for tarjeta, ficha in tarjeta_a_ficha.items():
        assert f'"{tarjeta}"' in codigo, f"la tarjeta {tarjeta} ya no está en el panel: actualizar la prueba"
        assert ficha in en_fichas, f"falta la ficha «{ficha}»"


def test_exportacion_csv(tmp_path, kp, monkeypatch):
    monkeypatch.setattr(FK, "AQUI", tmp_path)
    (tmp_path / "kpis_gestion_demo.csv").write_text((AQUI / "kpis_gestion_demo.csv").read_text(encoding="utf-8-sig"), encoding="utf-8-sig")
    FK.main()
    out = pd.read_csv(tmp_path / "fichas_kpi.csv", encoding="utf-8-sig")
    assert len(out) == len(FK.FICHAS) and list(out.columns) == FK.CAMPOS


# ------------------------------------------------------------------------------------------------ interfaz
def _abrir(operador):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(AQUI / "Interfaz_uti_db.py"), default_timeout=300)
    at.session_state["autenticado"] = True
    at.session_state["profesional_activo"] = operador
    at.run()
    return at


@pytest.mark.parametrize("operador", list(RO.OPERADORES)[:4])
def test_la_pestana_de_fichas_se_abre_para_todos_los_perfiles(operador):
    at = _abrir(operador)
    [r for r in at.radio if r.label.startswith("MODO")][0].set_value("INDICADORES DE GESTION")
    at.run()
    assert not at.exception, [getattr(e, "stack_trace", e.message) for e in at.exception]
    assert "FICHAS TÉCNICAS" in [t.label for t in at.tabs]
    assert any(s.label == "Ver la ficha de" for s in at.selectbox)


def test_la_ficha_elegida_muestra_los_campos_y_no_una_meta_numerica():
    at = _abrir("DR. OLMOS, CARLOS (JEFATURA)")
    [r for r in at.radio if r.label.startswith("MODO")][0].set_value("INDICADORES DE GESTION")
    at.run()
    sel = [s for s in at.selectbox if s.label == "Ver la ficha de"][0]
    sel.set_value(0)
    at.run()
    assert not at.exception
    texto = " ".join(m.value for m in at.markdown)
    for rotulo in ("DESCRIPCIÓN", "FÓRMULA DE CÁLCULO", "FUENTE DE INFORMACIÓN", "FRECUENCIA DE MEDICIÓN", "META", "DÓNDE SE CALCULA"):
        assert rotulo in texto, rotulo
    assert "Sin meta definida" in texto
