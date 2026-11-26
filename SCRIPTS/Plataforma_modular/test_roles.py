# -*- coding: utf-8 -*-
"""
test_roles.py — Perfiles de operador, matriz de permisos e indicadores históricos de la Demo.

Uso (desde SCRIPTS\\Plataforma):   python -m pytest test_roles.py -v
Las pruebas de interfaz (AppTest) abren la aplicación con cada perfil y revisan qué controles aparecen.
"""
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))

import roles as RO  # noqa: E402

ESCRITURA = ["reconocer_alarma", "ordenar_ingreso", "ordenar_egreso", "reiniciar_corrida", "editar_dotacion", "mover_equipo",
             "configurar_alarma_sonora"]


def test_seis_perfiles_y_nombres_unicos():
    assert len(RO.OPERADORES) == 6
    assert len(set(RO.OPERADORES.values())) == 6
    assert set(RO.OPERADORES.values()) == set(RO.PERMISOS) == set(RO.ROLES_NOMBRE)


def test_compatibilidad_con_los_cuatro_perfiles_originales():
    """Antes: es_jefatura = «JEFATURA» en el nombre; es_bioingenieria = BIOMEDICA, SOPORTE o JEFATURA. Todos podían reconocer y ordenar ADT."""
    for op in RO.OPERADORES:
        if op.startswith(("DR. INTENSIVISTA", "AUDITORIA")):
            continue
        assert RO.puede(op, "editar_dotacion") == ("JEFATURA" in op), op
        assert RO.puede(op, "mover_equipo") == any(k in op for k in ("BIOMEDICA", "SOPORTE", "JEFATURA")), op
        for a in ("reconocer_alarma", "ordenar_ingreso", "ordenar_egreso", "reiniciar_corrida"):
            assert RO.puede(op, a), (op, a)


def test_auditoria_es_solo_lectura():
    op = "AUDITORIA (SOLO LECTURA)"
    for a in ESCRITURA:
        assert not RO.puede(op, a), a
    assert RO.puede(op, "ver_dotacion")
    assert "solo lectura" in RO.mensaje_negado(op, "reconocer_alarma")


def test_medico_actua_sobre_el_paciente_pero_no_sobre_recursos():
    op = "DR. INTENSIVISTA (MEDICO DE TURNO)"
    for a in ("reconocer_alarma", "ordenar_ingreso", "ordenar_egreso", "ver_dotacion"):
        assert RO.puede(op, a), a
    for a in ("editar_dotacion", "mover_equipo"):
        assert not RO.puede(op, a), a


def test_operador_desconocido_no_escribe():
    for a in ESCRITURA:
        assert not RO.puede("NOMBRE QUE NO EXISTE", a)
    with pytest.raises(KeyError):
        RO.puede("DR. OLMOS, CARLOS (JEFATURA)", "borrar_todo")


def test_matriz_cubre_todas_las_acciones_y_roles():
    m = RO.matriz()
    assert len(m) == len(RO.ACCIONES)
    for _, fila in m:
        assert set(fila) == set(RO.PERMISOS)


# ------------------------------------------------------------------ indicadores históricos (salida de kpis_gestion_demo.py)
@pytest.fixture(scope="module")
def kpis():
    r = AQUI / "kpis_gestion_demo.csv"
    if not r.exists():
        pytest.skip("kpis_gestion_demo.csv no generado")
    return pd.read_csv(r)


def _v(df, ind, sub=""):
    f = df[(df["indicador"] == ind) & (df["subgrupo"].fillna("") == sub)]
    assert len(f) == 1, (ind, sub)
    return f.iloc[0]


def test_kpis_coherencia_basica(kpis):
    assert _v(kpis, "Mortalidad en UTI")["valor"] <= _v(kpis, "Mortalidad hospitalaria")["valor"] + 1e-9
    h = _v(kpis, "Mortalidad hospitalaria")
    post = _v(kpis, "Mortalidad hospitalaria posterior al egreso de UTI")
    uti_adm = h["numerador"] - post["numerador"]
    assert 0 < uti_adm <= _v(kpis, "Mortalidad en UTI")["numerador"]
    assert _v(kpis, "Estancia en UTI: percentil 25")["valor"] <= _v(kpis, "Estancia en UTI: mediana")["valor"] <= \
        _v(kpis, "Estancia en UTI: percentil 75")["valor"] <= _v(kpis, "Estancia en UTI: máxima")["valor"]
    assert abs(_v(kpis, "Días-paciente en UTI")["valor"] / _v(kpis, "Estadías en UTI")["valor"]
               - _v(kpis, "Estancia en UTI: media")["valor"]) < 1e-6


def test_kpis_distribuciones_suman_100(kpis):
    for ind in ("Admisiones según unidad de ingreso a UTI", "Admisiones según tipo de ingreso", "Admisiones según procedencia",
                "Admisiones según destino al alta hospitalaria", "Pacientes según edad", "Pacientes según sexo"):
        g = kpis[kpis["indicador"] == ind]
        assert abs(g["valor"].sum() - 100.0) < 1e-6, ind
        assert g["numerador"].sum() == g["denominador"].iloc[0], ind


def test_kpis_no_calculables_sin_valor(kpis):
    nc = kpis[kpis["estado"] != "calculado"]
    assert len(nc) >= 6
    assert nc["valor"].isna().all()
    assert nc["definicion"].str.len().gt(10).all()          # cada uno explica el motivo


def test_kpis_advertencias_en_metadatos():
    r = AQUI / "kpis_gestion_demo.json"
    if not r.exists():
        pytest.skip("kpis_gestion_demo.json no generado")
    meta = json.loads(r.read_text(encoding="utf-8"))
    assert any("expire_flag" in a for a in meta["advertencias"])
    assert meta["calculados"] > 40


# ------------------------------------------------------------------ interfaz con cada perfil
def _abrir(operador):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(AQUI / "Interfaz_uti_db.py"), default_timeout=300)
    at.session_state["autenticado"] = True
    at.session_state["profesional_activo"] = operador
    at.run()
    return at


def _modo(at, texto):
    [r for r in at.radio if r.label.startswith("MODO")][0].set_value(texto)
    at.run()


def test_interfaz_auditoria_no_ve_controles_de_escritura():
    at = _abrir("AUDITORIA (SOLO LECTURA)")
    assert not at.exception
    _modo(at, "CONFIGURACION")
    assert not at.exception
    reiniciar = [b for b in at.button if b.label == "REINICIAR"][0]
    assert reiniciar.disabled
    _modo(at, "GESTION DE CAMAS (ADT)")
    assert not at.exception
    assert not [f for f in at.button if "EJECUTAR" in (f.label or "")]
    assert any("solo lectura" in w.value for w in at.warning)
    _modo(at, "INDICADORES DE GESTION")
    assert not at.exception
    codigo = " ".join(c.value for c in at.code)
    assert "Ratio Médico" in codigo and "Ratio Enfermería" in codigo
    assert not [b for b in at.button if b.label in ("ACTUALIZAR BASE DE DATOS RRHH", "REGISTRAR MOVIMIENTO")]


def test_reloj_en_configuracion_y_ayuda_aparte_con_la_barra_lateral_sin_reloj():
    at = _abrir("DR. OLMOS, CARLOS (JEFATURA)")
    assert not at.exception
    en_barra = {b.label for b in at.sidebar.button}
    assert not en_barra & {"INICIAR", "PAUSA", "REINICIAR", "IR"}          # los controles del reloj salieron de la barra lateral
    assert not any("AUDIBLE" in (c.label or "") for c in at.sidebar.toggle)       # el interruptor no está en la barra lateral
    assert not at.sidebar.select_slider and not at.sidebar.number_input
    modos = [r for r in at.radio if r.label.startswith("MODO")][0].options
    assert "CONFIGURACION" in modos and "AYUDA" in modos
    _modo(at, "CONFIGURACION")
    assert not at.exception
    assert {"INICIAR", "REINICIAR", "IR"} <= {b.label for b in at.button}
    assert len(at.toggle) == 1 and "ALARMA AUDIBLE" in at.toggle[0].label           # la alarma audible se activa acá, junto al reloj
    assert [s for s in at.select_slider if s.label.startswith("VELOCIDAD")]
    assert [n for n in at.number_input if n.label.startswith("Ir al segundo")]
    assert not at.expander                                                      # la guía no está en esta pantalla
    _modo(at, "AYUDA")
    assert not at.exception
    assert any("Reloj de simulación" in (e.label or "") for e in at.expander)  # la guía sí
    assert not {"INICIAR", "PAUSA", "REINICIAR", "IR"} & {b.label for b in at.button}
    assert not at.toggle                                                        # el interruptor de la alarma audible vive en CONFIGURACION
    leer = [e for e in at.expander if "Cómo leer cada pantalla" in (e.label or "")]
    assert leer, "las explicaciones de las pantallas viven en AYUDA"
    texto = " ".join(m.value for m in leer[0].markdown)
    assert "Orden de las camas" in texto and "Fichas técnicas" in texto and "Procedencia" in texto


def test_interfaz_medico_ordena_adt_y_ve_ratio_sin_editar():
    at = _abrir("DR. INTENSIVISTA (MEDICO DE TURNO)")
    assert not at.exception
    _modo(at, "INDICADORES DE GESTION")
    assert not at.exception
    codigo = " ".join(c.value for c in at.code)
    assert "Ratio Médico" in codigo
    assert not [b for b in at.button if b.label == "ACTUALIZAR BASE DE DATOS RRHH"]
    _modo(at, "GESTION DE CAMAS (ADT)")
    assert not at.exception
    assert not any("ACCESO RESTRINGIDO" in w.value for w in at.warning)


def test_interfaz_jefatura_edita_dotacion_y_ve_indicadores_historicos():
    at = _abrir("DR. OLMOS, CARLOS (JEFATURA)")
    _modo(at, "INDICADORES DE GESTION")
    assert not at.exception
    assert [b for b in at.button if b.label == "ACTUALIZAR BASE DE DATOS RRHH"]
    assert any("INDICADORES HISTÓRICOS" in (t.label or "") for t in at.tabs)
    assert any(m.label == "MORTALIDAD HOSPITALARIA" for m in at.metric)


def test_vista_micro_sin_tarjeta_de_oxigenacion_y_con_detalle_de_shock():
    at = _abrir("DR. OLMOS, CARLOS (JEFATURA)")
    vista = [r for r in at.radio if r.label == "VISTA"][0]
    vista.set_value([o for o in vista.options if o == "ANALISIS DETALLADO (VISTA MICRO)"][0])
    at.run()
    assert not at.exception
    detalle = [r for r in at.radio if r.label == "Detalle del indicador"][0]
    assert "Índice de shock" in detalle.options and not any("xigenaci" in o for o in detalle.options)
    detalle.set_value("Índice de shock")
    at.run()
    assert not at.exception
    assert not [w for w in at.warning if "No se pudo" in w.value]
    assert not any("OXIGENACI" in (m.label or "").upper() for m in at.metric)


def test_sofa_muestra_su_tendencia_dentro_del_mismo_indicador():
    at = _abrir("DR. OLMOS, CARLOS (JEFATURA)")
    vista = [r for r in at.radio if r.label == "VISTA"][0]
    vista.set_value([o for o in vista.options if o == "ANALISIS DETALLADO (VISTA MICRO)"][0])
    at.run()
    assert not at.exception
    assert not any("CAMBIO DEL SOFA" in m.value for m in at.markdown)        # no hay tarjeta aparte
    assert any("SOFA PARCIAL" in m.value.upper() and "hace 6 h" in m.value for m in at.markdown)
    assert not [w for w in at.warning if "No se pudo" in w.value]
    graficos = len(at.get("plotly_chart"))
    detalle = [r for r in at.radio if r.label == "Detalle del indicador"][0]
    detalle.set_value("SOFA parcial")
    at.run()
    assert not at.exception
    assert any("Cambio (6 h)" in m.value for m in at.markdown)               # columna de cambio por órgano en el detalle
    assert len(at.get("plotly_chart")) == graficos                           # sin gráficos nuevos


def test_vista_micro_muestra_el_panel_de_tendencia_con_las_tres_variables():
    at = _abrir("DR. OLMOS, CARLOS (JEFATURA)")
    vista = [r for r in at.radio if r.label == "VISTA"][0]
    assert vista.options == ["VISION GENERAL DE LA UNIDAD", "ANALISIS DETALLADO (VISTA MICRO)",
                             "TABLERO DE GRAVEDAD (INDICADORES CLINICOS)"], "las vistas no llevan número entre corchetes"
    vista.set_value("ANALISIS DETALLADO (VISTA MICRO)")
    at.run()
    assert not at.exception
    panel = [m.value for m in at.markdown if "metric-box" in m.value and ("Al inicio de la ventana" in m.value
                                                                          or "Sin datos suficientes" in m.value)]
    assert len(panel) == 3
    assert not any(k in x for x in panel for k in ("relevante", "SUBIÓ", "BAJÓ")), "el panel describe el cambio sin calificarlo"
    assert [x for x in panel if "FC [lpm]" in x] and [x for x in panel if "PAM (" in x] and [x for x in panel if "SpO2 [%]" in x]


def test_vista_micro_muestra_el_panel_clinico_en_tarjetas_sin_rangos_de_referencia():
    at = _abrir("DR. OLMOS, CARLOS (JEFATURA)")
    vista = [r for r in at.radio if r.label == "VISTA"][0]
    vista.set_value("ANALISIS DETALLADO (VISTA MICRO)")
    at.run()
    assert not at.exception
    tarjetas = [m.value for m in at.markdown if "metric-box" in m.value]
    for nombre in ("PaO2", "FiO2", "Dispositivo de O2", "Glasgow total", "Temperatura", "Creatinina", "Bilirrubina total", "Plaquetas"):
        assert any(f">{nombre}<" in t for t in tarjetas), nombre
    nombres = ("PaO2", "FiO2", "Dispositivo de O2", "Glasgow total", "Temperatura", "Creatinina", "Bilirrubina total", "Plaquetas")
    clinicas = [x for x in tarjetas if any(f">{n}<" in x for n in nombres)]
    assert len(clinicas) == 8
    assert not any("referencia" in x.lower() or "Referencia" in x for x in clinicas), "el panel no interpreta los valores: sin rangos de referencia"
    assert any("Laboratorio ·" in x or "Enfermería ·" in x for x in tarjetas), "cada tarjeta indica origen y antigüedad"
    assert not any("Antigüedad" in "".join(d.value.columns.astype(str)) for d in at.dataframe), "ya no hay tabla de laboratorio"


def test_lectura_de_fc_es_descriptiva_sin_rangos_ni_causas():
    at = _abrir("DR. OLMOS, CARLOS (JEFATURA)")
    vista = [r for r in at.radio if r.label == "VISTA"][0]
    vista.set_value("ANALISIS DETALLADO (VISTA MICRO)")
    at.run()
    assert not at.exception
    textos = " ".join(m.value for m in at.markdown)
    assert "Frecuencia cardíaca · evolución" in textos
    for prohibido in ("rango normal", "Qué podría significar", "Rangos de referencia", "posibles causas"):
        assert prohibido not in textos, prohibido


def test_analisis_fc_no_interpreta():
    import numpy as np
    import analisis_fc as AF
    t = np.arange(-7200, 1, 60.0)
    te = AF.tendencia(t, 85 + np.clip((t + 3600) / 3600, 0, 1) * 40, 0.0)
    lec = AF.leer_fc(125.0, True, "", te)
    assert lec["resumen"] == "125 lpm"
    assert not hasattr(AF, "banda_fc") and not hasattr(AF, "texto_shock")
    assert all(rot in ("Última hora", "Dato desactualizado") for rot, _, _ in lec["puntos"])
    assert AF.leer_fc(None, True, "", None)["puntos"] == []


# ------------------------------------------------------------------------------------------------ REGISTRO Y TRAZABILIDAD
def _tabs_registro(at):
    return [t.label for t in at.tabs]


@pytest.mark.parametrize("operador", list(RO.OPERADORES)[:4])
def test_modo_registro_abre_para_todos_los_perfiles(operador):
    at = _abrir(operador)
    _modo(at, "REGISTRO Y TRAZABILIDAD")
    assert not at.exception, [getattr(e, "stack_trace", e.message) for e in at.exception]
    etiquetas = " ".join(_tabs_registro(at)).upper()
    for t in ("BITÁCORA", "LÍNEA DE TIEMPO", "CICLO DE VIDA", "AUDITORÍA", "PROCEDENCIA"):
        assert t in etiquetas, t


def test_registro_la_auditoria_no_se_duplica_al_recargar():
    import persistencia as PE
    operador = list(RO.OPERADORES)[0]
    at = _abrir(operador)
    _modo(at, "REGISTRO Y TRAZABILIDAD")
    n0 = len(PE.Persistencia(PE.RUTA_PLATAFORMA).auditoria())
    for _ in range(3):
        at.run()
    assert len(PE.Persistencia(PE.RUTA_PLATAFORMA).auditoria()) == n0
    assert PE.Persistencia(PE.RUTA_PLATAFORMA).verificar_auditoria()["ok"]


# ------------------------------------------------------------------------------------------------ orden de las camas por prioridad
def _orden_de_tarjetas(at):
    import re
    out = []
    for m in at.markdown:
        if "border-top: 3px" in m.value or "DESOCUPADA" in m.value:
            x = re.search(r"BOX-(\d\d)", m.value)
            if x:
                out.append(int(x.group(1)))
    return out


def test_vista_general_ordena_las_camas_por_prioridad_de_alarmas():
    import datos_db as ddb
    import presentacion_alarmas as PA
    import reglas_basicas as R
    at = _abrir("DR. OLMOS, CARLOS (JEFATURA)")
    _modo(at, "CONFIGURACION")
    [n for n in at.number_input if n.label.startswith("Ir al segundo")][0].set_value(1200)
    at.run()
    [b for b in at.button if b.label == "IR"][0].click()
    at.run()
    _modo(at, "MONITOREO CLINICO")
    assert not at.exception
    radio = [r for r in at.radio if r.label == "ORDEN DE LAS CAMAS"][0]
    assert radio.value == "Por número de box" and _orden_de_tarjetas(at) == list(range(1, 16)), "por defecto el orden es el de siempre"
    radio.set_value("Por prioridad de alarmas")
    at.run()
    assert not at.exception, [getattr(e, "stack_trace", e.message) for e in at.exception]
    obtenido = _orden_de_tarjetas(at)
    assert sorted(obtenido) == list(range(1, 16)), "cada cama aparece una sola vez"
    # el mismo orden, calculado por fuera de la interfaz con las reglas y la base
    base = ddb.BaseUTI()
    umb = R.especificacion(base)["umbrales"]
    info = {}
    for cama in range(1, 16):
        est = base.estadia_de_cama(cama)
        if est is None:
            info[cama] = {"ocupada": False}
            continue
        al = R.evaluar(base.snapshot(est, 1200.0), umb, base)
        info[cama] = {"ocupada": True, "estado": R.estado_cama(al), "n_activas": len(al),
                      "sin_reconocer": R.principal_clinica(al) is not None}
    assert obtenido == PA.orden_por_prioridad(info)
    assert obtenido != list(range(1, 16)), "con alarmas activas el orden cambia"
    assert not any("Primero las camas con alarma crítica" in c.value for c in at.caption), "la explicación va solo en AYUDA"
    radio = [r for r in at.radio if r.label == "ORDEN DE LAS CAMAS"][0]
    radio.set_value("Por número de box")
    at.run()
    assert _orden_de_tarjetas(at) == list(range(1, 16)), "se puede volver al orden por número"
