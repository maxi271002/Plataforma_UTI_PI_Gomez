# -*- coding: utf-8 -*-
"""
test_registro.py — Registro y trazabilidad: auditoría encadenada, calidad de datos, bitácora, línea de tiempo, ciclo de vida de las
alarmas y procedencia del dato.

Uso (desde SCRIPTS\\Plataforma_modular):   python -m pytest test_registro.py -v
Cada prueba usa una plataforma_uti.db temporal; ninguna escribe en la real ni en benchmark_uti.db.
"""
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))

import datos_db as ddb  # noqa: E402
import persistencia as PE  # noqa: E402
import registro as RG  # noqa: E402
import servicio_central as SV  # noqa: E402

JEFE = "DR. OLMOS, CARLOS (JEFATURA)"
INICIO = datetime(2026, 11, 12, 1, 0, 0)


@pytest.fixture
def pers(tmp_path):
    return PE.Persistencia(tmp_path / "prueba.db")


@pytest.fixture(scope="module")
def base():
    return ddb.BaseUTI()


def _alarma(regla="HIPOTENSION", nivel="CRITICA"):
    return {"regla": regla, "nivel": nivel, "mensaje": "msg", "valores": {}}


# ------------------------------------------------------------------------------------------------ auditoría
def test_auditoria_registra_las_acciones_del_operador(pers):
    c = pers.nueva_corrida(JEFE, t_s=0)
    pers.sincronizar_alarmas(c, 3, 10, [_alarma()])
    pers.reconocer(1, JEFE, 30)
    pers.registrar_orden_adt(c, 40, 4, 12345, JEFE, "ingreso")
    pers.registrar_orden_adt(c, 50, 4, None, JEFE, "alta")
    pers.guardar_dotacion(8, 2, 2, 8.5, JEFE, c, 60)
    pers.mover_equipo("Monitor-01-UTI1", "BOX-05", "prueba", JEFE, c, 70)
    a = pers.auditoria()
    assert list(a["accion"]) == ["CORRIDA_NUEVA", "RECONOCER_ALARMA", "ORDEN_INGRESO", "ORDEN_EGRESO", "DOTACION", "TRASLADO_EQUIPO"]
    assert list(a["t_s"]) == [0, 30, 40, 50, 60, 70]
    assert a.loc[a["accion"] == "RECONOCER_ALARMA", "cama_id"].iloc[0] == 3
    assert a.loc[a["accion"] == "TRASLADO_EQUIPO", "cama_id"].iloc[0] == 5
    assert set(a["rol"]) == {"Jefatura"}
    assert pers.verificar_auditoria()["ok"]


def test_reconocer_dos_veces_no_duplica_la_auditoria(pers):
    c = pers.nueva_corrida(JEFE, t_s=0)
    pers.sincronizar_alarmas(c, 1, 10, [_alarma()])
    pers.reconocer(1, JEFE, 20)
    pers.reconocer(1, "LIC. ENFERMERIA (TURNO)", 25)          # ya estaba reconocida: no cambia nada y no se audita
    assert (pers.auditoria()["accion"] == "RECONOCER_ALARMA").sum() == 1


def test_el_sistema_no_es_un_perfil_desconocido(pers):
    pers.nueva_corrida("CENTRAL", t_s=0)
    pers.auditar("SESION_INICIO", "NOMBRE QUE NO EXISTE")
    a = pers.auditoria()
    assert list(a["rol"]) == ["Sistema", "Desconocido"]


def test_la_auditoria_no_se_puede_modificar_ni_borrar(pers):
    pers.nueva_corrida(JEFE, t_s=0)
    with pytest.raises(Exception, match="solo se agrega"):
        pers.con.execute("UPDATE auditoria SET detalle='otra cosa' WHERE id=1")
    with pytest.raises(Exception, match="solo se agrega"):
        pers.con.execute("DELETE FROM auditoria WHERE id=1")
    assert pers.verificar_auditoria()["ok"]


def _sin_disparadores(pers):
    pers.con.execute("DROP TRIGGER auditoria_sin_modificar")
    pers.con.execute("DROP TRIGGER auditoria_sin_borrar")


def test_cadena_detecta_una_fila_modificada_por_fuera(pers):
    c = pers.nueva_corrida(JEFE, t_s=0)
    pers.auditar("SESION_FIN", JEFE, c, 5, detalle="a")
    pers.auditar("SESION_INICIO", JEFE, c, 6, detalle="b")
    _sin_disparadores(pers)
    pers.con.execute("UPDATE auditoria SET detalle='alterado' WHERE id=2")
    pers.con.commit()
    v = pers.verificar_auditoria()
    assert not v["ok"] and v["primer_error"] == 2 and "no coincide" in v["motivo"]


def test_cadena_detecta_una_fila_borrada_en_el_medio(pers):
    c = pers.nueva_corrida(JEFE, t_s=0)
    for i in range(3):
        pers.auditar("SESION_FIN", JEFE, c, i, detalle=str(i))
    _sin_disparadores(pers)
    pers.con.execute("DELETE FROM auditoria WHERE id=2")
    pers.con.commit()
    v = pers.verificar_auditoria()
    assert not v["ok"] and v["primer_error"] == 3


def test_cadena_vacia_es_integra(pers):
    assert pers.verificar_auditoria() == {"ok": True, "filas": 0, "primer_error": None, "motivo": "cadena íntegra"}


def test_huella_cambia_si_cambia_cualquier_campo():
    base_ = ("0" * 64, "2026-11-12 01:00:00", 1, 5.0, JEFE, "Jefatura", "DOTACION", None, "x")
    h0 = PE._huella(*base_)
    for i, nuevo in enumerate(["f" * 64, "2026-11-12 01:00:01", 2, 6.0, "otro", "otro", "OTRA", 3, "y"]):
        campos = list(base_)
        campos[i] = nuevo
        assert PE._huella(*campos) != h0, i


# ------------------------------------------------------------------------------------------------ calidad de datos
class _Receptor:
    """Receptor mínimo: solo la lista de eventos (la usa Registro.volcar_calidad)."""
    def __init__(self):
        self.eventos_calidad = []

    def evento(self, tipo, cama, t, fin=None, variable="", dispositivo="MON-01", detalle=""):
        ev = {"tipo": tipo, "cama": cama, "variable": variable, "dispositivo": dispositivo, "t_inicio": t, "t_fin": fin, "detalle": detalle}
        self.eventos_calidad.append(ev)
        return ev


def test_volcar_calidad_es_idempotente_y_actualiza_el_cierre(pers):
    reg, rec = RG.Registro(pers), _Receptor()
    c = pers.nueva_corrida("CENTRAL")
    abierto = rec.evento("perdida_comunicacion", 2, 100.0, None, detalle="sin paquetes")
    rec.evento("duplicado", 2, 120.0, 120.0)
    assert reg.volcar_calidad(rec, c) == 2
    assert reg.volcar_calidad(rec, c) == 0                       # sin cambios: nada nuevo
    assert len(pers.eventos_calidad(c)) == 2
    assert pers.eventos_calidad(c)["t_fin_s"].isna().sum() == 1
    abierto["t_fin"] = 400.0                                      # el receptor cierra el evento
    reg.volcar_calidad(rec, c)
    q = pers.eventos_calidad(c)
    assert len(q) == 2 and q.loc[q["tipo"] == "perdida_comunicacion", "t_fin_s"].iloc[0] == 400.0
    assert reg.volcar_calidad(rec, c) == 0 and len(pers.eventos_calidad(c)) == 2


def test_eventos_parecidos_del_mismo_instante_no_se_confunden(pers):
    reg, rec = RG.Registro(pers), _Receptor()
    c = pers.nueva_corrida("CENTRAL")
    for i in range(5):                                            # cinco rechazos de la misma variable en el mismo paquete
        rec.evento("rechazo_rango", 1, -60.0, -60.0, "spo2", detalle=f"spo2 = {i}")
    reg.volcar_calidad(rec, c)
    assert len(pers.eventos_calidad(c)) == 5


def test_un_receptor_nuevo_en_la_misma_corrida_no_pisa_los_eventos(pers):
    reg = RG.Registro(pers)
    c = pers.nueva_corrida("CENTRAL")
    r1, r2 = _Receptor(), _Receptor()
    r1.evento("duplicado", 1, 10.0, 10.0)
    reg.volcar_calidad(r1, c)
    r2.evento("duplicado", 1, 10.0, 10.0)
    reg.volcar_calidad(r2, c)
    assert len(pers.eventos_calidad(c)) == 2                      # generación distinta: no hay colisión de claves


def test_la_central_vuelca_la_calidad_sin_duplicar_y_abre_otra_corrida_al_retroceder(base, pers):
    reg = RG.Registro(pers)
    central = SV.Central(base, registro=reg)
    central.activar_emisores()
    central.reloj.ir_a(600.0)
    central.sincronizar()
    primera = central.corrida_central
    n = len(central.receptor.eventos_calidad)
    assert n > 0 and len(pers.eventos_calidad(primera)) == n
    central.sincronizar()
    central.sincronizar()
    assert len(pers.eventos_calidad(primera)) == n
    central.reloj.ir_a(120.0)                                     # el reloj retrocede: el enlace reconstruye el receptor
    central.sincronizar()
    assert central.corrida_central != primera
    assert len(pers.eventos_calidad(primera)) == n                # lo anterior queda como estaba
    assert len(pers.eventos_calidad(central.corrida_central)) == len(central.receptor.eventos_calidad)
    assert central.estado()["corrida_central"] == central.corrida_central


def test_central_sin_registro_sigue_funcionando(base):
    central = SV.Central(base)
    central.activar_emisores()
    central.reloj.ir_a(120.0)
    central.sincronizar()
    assert central.corrida_central is None and central.receptor.n_recibidos > 0


# ------------------------------------------------------------------------------------------------ bitácora
def _datos_bitacora(pers):
    c = pers.nueva_corrida(JEFE, t_s=0)
    pers.sincronizar_alarmas(c, 2, 100, [_alarma("HIPOTENSION", "CRITICA")])
    pers.sincronizar_alarmas(c, 2, 400, [])                       # se cierra
    pers.reconocer(1, JEFE, 200)
    reg, rec = RG.Registro(pers), _Receptor()
    cc = pers.nueva_corrida("CENTRAL")
    rec.evento("perdida_comunicacion", 2, 150.0, 300.0, dispositivo="MON-02", detalle="sin paquetes")
    for _ in range(3):
        rec.evento("rechazo_rango", 5, -60.0, -60.0, "spo2", detalle="spo2 = 0 fuera de [50, 100]")
    reg.volcar_calidad(rec, cc)
    return reg, c, cc


def test_bitacora_une_alarmas_calidad_y_acciones_en_orden_cronologico(pers):
    reg, c, cc = _datos_bitacora(pers)
    df = reg.bitacora(c, cc, t_max=1000, inicio=INICIO)
    assert list(df.columns) == RG.COLUMNAS_BITACORA
    assert df["t_s"].is_monotonic_increasing
    assert set(df["categoria"]) == {RG.CAT_ALARMA, RG.CAT_TECNICO, RG.CAT_CALIDAD, RG.CAT_OPERADOR}
    ev = list(df["evento"])
    assert "Alarma activada: HIPOTENSION" in ev and "Alarma reconocida: HIPOTENSION" in ev and "Alarma cerrada: HIPOTENSION" in ev
    assert "Pérdida de comunicación" in ev and "Pérdida de comunicación: resuelto" in ev
    assert df.loc[df["evento"] == "Alarma reconocida: HIPOTENSION", "operador"].iloc[0] == JEFE
    assert df.iloc[0]["hora_simulada"] == "12/11/2026 00:59:00"   # t = -60 s antes del inicio


def test_bitacora_agrupa_los_eventos_identicos(pers):
    reg, c, cc = _datos_bitacora(pers)
    df = reg.bitacora(c, cc, t_max=1000, inicio=INICIO)
    rech = df[df["evento"] == "Valor fuera del rango del sensor"]
    assert len(rech) == 1 and "(× 3)" in rech["detalle"].iloc[0]


def test_bitacora_solo_muestra_lo_ocurrido_hasta_t(pers):
    reg, c, cc = _datos_bitacora(pers)
    df = reg.bitacora(c, cc, t_max=180, inicio=INICIO)
    ev = list(df["evento"])
    assert "Alarma activada: HIPOTENSION" in ev                    # t = 100; la pérdida de comunicación empieza en 150
    assert "Alarma reconocida: HIPOTENSION" not in ev and "Alarma cerrada: HIPOTENSION" not in ev
    assert "Pérdida de comunicación" in ev and "Pérdida de comunicación: resuelto" not in ev
    assert df["t_s"].max() <= 180


def test_filtros_de_la_bitacora(pers):
    reg, c, cc = _datos_bitacora(pers)
    df = reg.bitacora(c, cc, t_max=1000, inicio=INICIO)
    assert set(RG.filtrar_bitacora(df, [RG.CAT_ALARMA])["categoria"]) == {RG.CAT_ALARMA}
    assert set(RG.filtrar_bitacora(df, cama=2)["cama"]) == {2}
    assert set(RG.filtrar_bitacora(df, nivel="CRITICA")["nivel"]) == {"CRITICA"}
    assert len(RG.filtrar_bitacora(df, texto="olmos")) >= 2        # no distingue mayúsculas; busca en operador
    assert RG.filtrar_bitacora(df, texto="zzz").empty
    assert len(RG.filtrar_bitacora(df)) == len(df)


def test_bitacora_vacia(pers):
    reg = RG.Registro(pers)
    df = reg.bitacora(pers.nueva_corrida(JEFE), None, 100, INICIO)
    assert list(df["categoria"]) == [RG.CAT_OPERADOR]              # solo la apertura de la corrida
    assert RG.bitacora(pd.DataFrame(columns=["a"]).iloc[0:0].reindex(columns=pers.eventos(0).columns),
                       pers.eventos_calidad(-1), pers.auditoria(-1)).empty


# ------------------------------------------------------------------------------------------------ ciclo de vida de las alarmas
def test_ciclo_de_vida_estados_y_tiempos(pers):
    c = pers.nueva_corrida(JEFE, t_s=0)
    pers.sincronizar_alarmas(c, 1, 100, [_alarma("A", "CRITICA"), _alarma("B", "ADVERTENCIA"), _alarma("C", "ADVERTENCIA")])
    pers.reconocer(1, JEFE, 220)                                  # A: reconocida a los 120 s
    pers.sincronizar_alarmas(c, 1, 500, [_alarma("A", "CRITICA")])  # B y C se cierran a los 400 s
    pers.reconocer(2, JEFE, 300)                                  # B: reconocida a los 200 s y luego cerrada
    ciclo = RG.ciclo_alarmas(pers.eventos(c), 700)
    por = ciclo.set_index("regla")
    assert por.loc["A", "estado"] == "ACTIVA RECONOCIDA" and por.loc["A", "hasta_reconocer_s"] == 120 and por.loc["A", "activa_s"] == 600
    assert por.loc["B", "estado"] == "CERRADA RECONOCIDA" and por.loc["B", "activa_s"] == 400
    assert por.loc["C", "estado"] == "CERRADA SIN RECONOCER" and pd.isna(por.loc["C", "hasta_reconocer_s"])
    tot = RG.totales_alarmas(ciclo)
    assert tot == {"alarmas": 3, "reconocidas": 2, "activas": 1, "sin_reconocer": 1, "mediana_hasta_reconocer_min": 2.7}


def test_ciclo_no_adelanta_lo_que_todavia_no_paso(pers):
    c = pers.nueva_corrida(JEFE, t_s=0)
    pers.sincronizar_alarmas(c, 1, 100, [_alarma("A")])
    pers.reconocer(1, JEFE, 300)
    pers.sincronizar_alarmas(c, 1, 500, [])
    assert RG.ciclo_alarmas(pers.eventos(c), 50).empty             # todavía no se activó
    en_200 = RG.ciclo_alarmas(pers.eventos(c), 200).iloc[0]
    assert en_200["estado"] == "ACTIVA SIN RECONOCER" and pd.isna(en_200["reconocida_s"]) and en_200["activa_s"] == 100
    en_400 = RG.ciclo_alarmas(pers.eventos(c), 400).iloc[0]
    assert en_400["estado"] == "ACTIVA RECONOCIDA" and en_400["hasta_reconocer_s"] == 200
    assert RG.ciclo_alarmas(pers.eventos(c), 600).iloc[0]["estado"] == "CERRADA RECONOCIDA"


def test_resumen_por_regla_y_por_cama(pers):
    c = pers.nueva_corrida(JEFE, t_s=0)
    pers.sincronizar_alarmas(c, 1, 0, [_alarma("A", "CRITICA")])
    pers.sincronizar_alarmas(c, 2, 0, [_alarma("A", "CRITICA"), _alarma("B", "ADVERTENCIA")])
    pers.reconocer(1, JEFE, 600)
    pers.sincronizar_alarmas(c, 2, 1200, [])
    ciclo = RG.ciclo_alarmas(pers.eventos(c), 1500)
    r = RG.resumen_alarmas(ciclo, "regla").set_index("regla")
    assert r.loc["A", "alarmas"] == 2 and r.loc["A", "criticas"] == 2 and r.loc["A", "reconocidas"] == 1
    assert r.loc["A", "reconocidas_%"] == 50 and r.loc["A", "mediana_hasta_reconocer_min"] == 10 and r.loc["A", "activas"] == 1
    assert r.loc["B", "mediana_duracion_min"] == 20
    k = RG.resumen_alarmas(ciclo, "cama").set_index("cama")
    assert k.loc[2, "alarmas"] == 2 and k.loc[1, "alarmas"] == 1
    assert RG.resumen_alarmas(ciclo.iloc[0:0], "cama").empty


# ------------------------------------------------------------------------------------------------ línea de tiempo
def test_linea_de_tiempo_recorre_la_estadia_hasta_t(base, pers):
    reg = RG.Registro(pers)
    cama = 2
    est = base.estadia_de_cama(cama)
    c = pers.nueva_corrida(JEFE, t_s=0)
    pers.sincronizar_alarmas(c, cama, 100, [_alarma("HIPOTENSION")])
    pers.sincronizar_alarmas(c, 5, 100, [_alarma("OTRA")])         # otra cama: no debe aparecer
    pers.registrar_orden_adt(c, 150, cama, None, JEFE, "alta")
    lin = reg.linea_de_tiempo(base, c, None, cama, est, 600, INICIO, con_puntajes=False)
    cats = set(lin["categoria"])
    assert {"INGRESO", "LABORATORIO", RG.CAT_ALARMA, RG.CAT_OPERADOR} <= cats and "PUNTAJES" not in cats
    assert lin["t_s"].is_monotonic_increasing and lin["t_s"].max() <= 600
    assert lin.iloc[0]["evento"] == "Ingreso a la unidad" or (lin["evento"] == "Ingreso a la unidad").sum() == 1
    assert not lin["detalle"].str.contains("OTRA").any()
    assert set(lin["cama"].dropna()) == {cama}


def test_linea_de_tiempo_con_puntajes(base, pers):
    reg = RG.Registro(pers)
    est = base.estadia_de_cama(2)
    c = pers.nueva_corrida(JEFE, t_s=0)
    lin = reg.linea_de_tiempo(base, c, None, 2, est, 600, INICIO, con_puntajes=True)
    p = lin[lin["categoria"] == "PUNTAJES"]
    assert 2 <= len(p) <= 6 and p["detalle"].str.contains("NEWS2").all()
    assert p["t_s"].max() == 600 and p["t_s"].min() >= 600 - RG.VENTANA_PUNTAJES_S
    assert (lin["t_s"] > 600).sum() == 0


def test_la_linea_de_tiempo_no_muestra_laboratorio_futuro(base, pers):
    reg = RG.Registro(pers)
    est = base.estadia_de_cama(2)
    c = pers.nueva_corrida(JEFE, t_s=0)
    antes = reg.linea_de_tiempo(base, c, None, 2, est, -50000, INICIO, con_puntajes=False)
    despues = reg.linea_de_tiempo(base, c, None, 2, est, 600, INICIO, con_puntajes=False)
    assert antes["t_s"].max() <= -50000 and len(despues) > len(antes)


# ------------------------------------------------------------------------------------------------ procedencia del dato
def test_procedencia_con_lectura_directa_de_la_base(base):
    est = base.estadia_de_cama(2)
    p = base.procedencia(est, "fc", 300)
    assert p["origen"] == "lectura directa de la base" and p["dispositivo"] is None and p["seq"] is None and p["fuente"] == "numericos"
    assert base.procedencia(est, "variable_que_no_existe", 300) is None
    t = RG.tabla_procedencia(base, est, 300, INICIO)
    assert not t.empty and (t["dispositivo"] == "—").all() and t["secuencia"].isna().all()


def test_procedencia_con_el_receptor_indica_dispositivo_secuencia_y_tiempos(base):
    central = SV.Central(base)
    central.activar_emisores()
    central.reloj.ir_a(300.0)
    central.sincronizar()
    r = central.receptor
    est = base.estadia_de_cama(2)
    fc = r.procedencia(est, "fc", 300)
    assert fc["dispositivo"] == "MON-02" and fc["tipo_dispositivo"] == "monitor" and fc["origen"] == "paquete del emisor"
    assert fc["seq"] == 6 and fc["t_emision"] == 300 and fc["t_recepcion"] == 300 and fc["demora_s"] == 0
    fio2 = r.procedencia(est, "fio2", 300)
    assert fio2["dispositivo"] == "VENT-02" and fio2["tipo_dispositivo"] == "respirador"
    lab = r.procedencia(est, "creatinina", 300)
    assert lab["dispositivo"] == "LAB-02" and lab["origen"] == "historia previa" and lab["seq"] == 0 and lab["demora_s"] is None
    enf = r.procedencia(est, "temperatura", 300)
    assert enf["dispositivo"] == "ENF-02"
    # el valor informado coincide con el que lee el resto de la plataforma
    assert fc["valor"] == r.ultimo(est, "fc", 300).valor


def test_la_procedencia_no_mira_el_futuro(base):
    central = SV.Central(base)
    central.activar_emisores()
    central.reloj.ir_a(600.0)
    central.sincronizar()
    est = base.estadia_de_cama(2)
    p = central.receptor.procedencia(est, "fc", 180)
    assert p["t_medicion"] <= 180 and p["t_recepcion"] <= 180
    assert central.receptor.procedencia(est, "fc", -10_000_000) is None


def test_tabla_de_procedencia_formatea_texto_y_numeros(base):
    central = SV.Central(base)
    central.activar_emisores()
    central.reloj.ir_a(120.0)
    central.sincronizar()
    est = base.estadia_de_cama(1)
    t = RG.tabla_procedencia(central.receptor, est, 120, INICIO).set_index("variable")
    assert t.loc["Dispositivo de O2", "valor"] and not t.loc["Dispositivo de O2", "valor"].replace(".", "").isdigit()
    assert t.loc["Frecuencia cardíaca", "dispositivo"] == "MON-01" and t.loc["Frecuencia cardíaca", "secuencia"] == 3
    assert pd.api.types.is_numeric_dtype(t["demora_s"])
    assert t.loc["Creatinina", "origen"] == "historia previa" and pd.isna(t.loc["Creatinina", "demora_s"])


# ------------------------------------------------------------------------------------------------ nada toca la base de referencia
def test_hora_simulada():
    assert RG.hora_simulada(0, INICIO) == "12/11/2026 01:00:00"
    assert RG.hora_simulada(-3600, INICIO) == "12/11/2026 00:00:00"
    assert RG.hora_simulada(None, INICIO) == "" and RG.hora_simulada(5, None) == ""
