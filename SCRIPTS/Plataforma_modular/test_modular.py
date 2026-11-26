# -*- coding: utf-8 -*-
"""
test_modular.py — Contrato del paquete, emisores de reproducción, central duradera y entrada de paquetes externos.

Uso (desde SCRIPTS\\Plataforma_modular):   python -m pytest test_modular.py -v
No abre la interfaz. Todas las pruebas leen benchmark_uti.db en solo lectura; una de ellas comprueba que no cambió.
"""
import hashlib
import sys
import threading
import time
from pathlib import Path

import pytest

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))

import config as CFG  # noqa: E402
import datos_db as ddb  # noqa: E402
import emisor_externo_demo as DEMO  # noqa: E402
import emisores as EMI  # noqa: E402
import escucha_tcp as ET  # noqa: E402
import servicio_central as SV  # noqa: E402


@pytest.fixture(scope="module")
def base():
    return ddb.BaseUTI()


def _hash(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def _paquete_ok(**cambios):
    p = {"cama": 3, "seq": 1, "t_emision": 60.0, "origen": "equipo",
         "medidas": [("fc", 60.0, 80.0, "", "numericos")]}
    p.update(cambios)
    return p


# ---------------------------------------------------------------------------------------------- contrato
def test_paquete_valido_no_tiene_errores():
    assert EMI.validar_paquete(_paquete_ok()) == []


@pytest.mark.parametrize("campo", EMI.CAMPOS_OBLIGATORIOS)
def test_falta_de_campo_obligatorio(campo):
    p = _paquete_ok()
    del p[campo]
    errores = EMI.validar_paquete(p)
    assert errores and campo in errores[0]


@pytest.mark.parametrize("cambios", [
    {"cama": "x"}, {"cama": 0}, {"seq": -1}, {"seq": "a"}, {"t_emision": "ayer"}, {"origen": ""},
    {"tipo_dispositivo": "heladera"}, {"medidas": "fc=80"}, {"medidas": [("fc", 60.0, 80.0)]},
    {"medidas": [("fc", "t", 80.0, "", "numericos")]}, {"medidas": [("fc", 60.0, "alto", "", "numericos")]},
    {"medidas": [("", 60.0, 80.0, "", "numericos")]},
])
def test_paquetes_invalidos_se_detectan(cambios):
    assert EMI.validar_paquete(_paquete_ok(**cambios))
    with pytest.raises(ValueError):
        EMI.normalizar_paquete(_paquete_ok(**cambios))


def test_paquete_que_no_es_diccionario():
    assert EMI.validar_paquete([1, 2, 3])


def test_normalizar_convierte_tipos_y_no_modifica_el_original():
    p = _paquete_ok(cama="3", seq="7", t_emision="60", medidas=[["fc", "60", "80", "", "numericos"], ["spo2", 60, None, "", "numericos"]])
    q = EMI.normalizar_paquete(p)
    assert (q["cama"], q["seq"], q["t_emision"]) == (3, 7, 60.0)
    assert q["medidas"][0] == ("fc", 60.0, 80.0, "", "numericos") and q["medidas"][1][2] is None
    assert p["cama"] == "3" and isinstance(p["medidas"][0], list)


def test_emisor_base_exige_implementacion():
    e = EMI.Emisor()
    with pytest.raises(NotImplementedError):
        e.datos_paciente()
    with pytest.raises(NotImplementedError):
        e.paquetes(0.0)


# ---------------------------------------------------------------------------------------------- emisores de reproducción
def test_replay_cumple_el_contrato_y_no_adelanta_datos(base):
    e = EMI.EmisorReplay(base, 3)
    for t in (0.0, 60.0, 120.0, 600.0):
        p = e.paquete(t)
        assert EMI.validar_paquete(p) == []
        assert all(m[1] <= t + 1e-9 for m in p["medidas"]), "un emisor no puede entregar datos posteriores a t"
        assert all(m[1] > t - e.dt - 1e-9 for m in p["medidas"])
    assert e.seq == 4


def test_replay_cama_inexistente(base):
    with pytest.raises(ValueError):
        EMI.EmisorReplay(base, 99)


def test_historia_es_secuencia_cero_y_anterior_al_inicio(base):
    h = EMI.EmisorReplay(base, 3).historia(0.0)
    assert h["seq"] == 0 and h["origen"] == "historia" and h["t_emision"] < 0
    assert all(m[1] <= h["t_emision"] + 1e-9 for m in h["medidas"])


def test_crear_emisores_arma_los_dispositivos(base):
    emisores = EMI.crear_emisores(base)
    assert {e.cama for e in emisores} == set(range(1, 16))
    for e in emisores:
        assert isinstance(e, EMI.Emisor)
    vent = {c for c in range(1, 16)
            for e in [next(x for x in emisores if x.cama == c)] if any(p.get("tipo_dispositivo") == "respirador" for p in e.paquetes(0.0) + e.paquetes(600.0))}
    assert vent <= {2, 7}, "solo las camas 2 y 7 tienen respirador"


def test_crear_emisores_limitado_a_unas_camas(base):
    emisores = EMI.crear_emisores(base, camas=[2, 5])
    assert {e.cama for e in emisores} == {2, 5}


def test_los_paquetes_de_dispositivos_cumplen_el_contrato(base):
    for e in EMI.crear_emisores(base, camas=[1, 2, 7]):
        for t in (0.0, 60.0, 300.0, 900.0):
            for p in e.paquetes(t):
                assert EMI.validar_paquete(p) == [], (e.cama, t, p.get("dispositivo"))


# ---------------------------------------------------------------------------------------------- central
def test_activar_emisores_es_idempotente(base):
    c = SV.Central(base)
    e1 = c.activar_emisores()
    e2 = c.activar_emisores()
    assert e1 is e2, "con la misma configuración no se deben reconstruir los emisores"
    e3 = c.activar_emisores(seguimiento_s=1.0)
    assert e3 is not e1 and c.activar_emisores(seguimiento_s=1.0) is e3
    e4 = c.activar_emisores(seguimiento_s=1.0, camas=[1, 2])
    assert e4 is not e3 and e4.camas == (1, 2)


def test_sin_emisores_la_central_entrega_la_base(base):
    c = SV.Central(base)
    assert c.receptor is None and c.datos is base
    c.activar_emisores()
    assert c.datos is c.receptor and c.receptor is not None
    c.desactivar_emisores()
    assert c.datos is base


def test_el_estado_de_la_central_sobrevive_entre_ejecuciones(base):
    """Simula varias ejecuciones del script de Streamlit: el receptor y lo que acumuló son los mismos objetos."""
    c = SV.Central(base)
    r0 = c.activar_emisores().receptor
    c.reloj.ir_a(300.0)
    c.sincronizar()
    n = r0.n_recibidos
    assert n > 0
    for _ in range(5):                                    # cinco «ejecuciones» más
        c.activar_emisores()
        c.sincronizar()
        assert c.receptor is r0
    assert r0.n_recibidos == n, "sincronizar sin avanzar el reloj no debe emitir de nuevo"


def test_la_reproduccion_coincide_con_la_lectura_directa(base):
    c = SV.Central(base)
    c.activar_emisores()
    c.reloj.ir_a(900.0)
    c.sincronizar()
    r = c.receptor
    for cama in (1, 3, 8):
        eid = base.estadia_de_cama(cama)
        for var in ("fc", "spo2"):
            a = [(round(x, 6), round(v, 6)) for x, v in zip(*_tv(base.serie(eid, var, 0, 900)))]
            b = [(round(x, 6), round(v, 6)) for x, v in zip(*_tv(r.serie(eid, var, 0, 900)))]
            assert a and a == b, (cama, var)


def _tv(serie):
    """Acepta lo que devuelve .serie (DataFrame o lista de objetos) y entrega (tiempos, valores)."""
    if hasattr(serie, "columns"):
        col_t = "t_s" if "t_s" in serie.columns else serie.columns[0]
        col_v = "valor" if "valor" in serie.columns else serie.columns[1]
        s = serie[serie[col_v].notna()]
        return list(s[col_t]), list(s[col_v])
    s = [x for x in serie if getattr(x, "valor", None) is not None]
    return [x.t_s for x in s], [x.valor for x in s]


def test_el_reloj_retrocede_y_el_enlace_se_reconstruye(base):
    c = SV.Central(base)
    c.activar_emisores()
    c.reloj.ir_a(600.0)
    c.sincronizar()
    n600 = c.receptor.n_recibidos
    c.reloj.ir_a(120.0)
    c.sincronizar()
    assert 0 < c.receptor.n_recibidos < n600


def test_autonomo_avanza_sin_pantalla(base):
    c = SV.Central(base, periodo_s=0.05)
    c.activar_emisores()
    c.reloj.velocidad = 600.0                             # 1 s real = 10 min de simulación
    c.reloj.iniciar()
    c.iniciar_autonomo()
    try:
        assert c.autonomo
        t0 = time.time()
        while c.estado()["t_s"] < 300.0 and time.time() - t0 < 10:
            time.sleep(0.05)
        e = c.estado()
        assert e["t_s"] >= 300.0 and e["paquetes_recibidos"] > 0 and e["autonomo"]
    finally:
        c.detener_autonomo()
    assert not c.autonomo
    t_fin = c.estado()["t_s"]
    time.sleep(0.2)
    assert c.estado()["t_s"] == t_fin, "detenido el hilo, el reloj no debe seguir avanzando"


def test_lecturas_concurrentes_con_el_hilo_autonomo(base):
    c = SV.Central(base, periodo_s=0.01)
    c.activar_emisores()
    c.reloj.velocidad = 1200.0
    c.reloj.iniciar()
    c.iniciar_autonomo()
    errores = []

    def lector():
        try:
            for _ in range(40):
                with c.bloqueo:
                    c.receptor.snapshot(base.estadia_de_cama(1), c.reloj.t_s)
                c.estado()
        except Exception as error:                        # pragma: no cover
            errores.append(error)

    hilos = [threading.Thread(target=lector) for _ in range(3)]
    [h.start() for h in hilos]
    [h.join(15) for h in hilos]
    c.detener_autonomo()
    assert not errores and not getattr(c, "ultimo_error", None)


# ---------------------------------------------------------------------------------------------- entrada de paquetes externos
def test_ingresar_paquete_exige_emisores_activados(base):
    with pytest.raises(RuntimeError):
        SV.Central(base).ingresar_paquete(_paquete_ok())


def test_ingresar_paquete_rechaza_lo_que_incumple_el_contrato(base):
    c = SV.Central(base)
    c.activar_emisores()
    with pytest.raises(ValueError):
        c.ingresar_paquete({"cama": 3})
    with pytest.raises(ValueError):
        c.ingresar_paquete(_paquete_ok(medidas="no"))


def test_cama_no_registrada_genera_evento_y_no_almacena(base):
    c = SV.Central(base)
    c.activar_emisores(camas=[1])
    n_ev = len(c.receptor.eventos_calidad)
    assert c.ingresar_paquete(_paquete_ok(cama=9), 60.0) == 0
    assert len(c.receptor.eventos_calidad) == n_ev + 1
    assert c.receptor.eventos_calidad[-1]["tipo"] == "cama_desconocida"


def test_registrar_paciente_e_ingresar_un_paquete_externo(base):
    c = SV.Central(base)
    c.activar_emisores(camas=[c_ for c_ in range(1, 16) if c_ != 3])
    ficha = EMI.EmisorReplay(base, 3).datos_paciente()
    c.registrar_paciente(3, **ficha)
    n = c.ingresar_paquete(DEMO.paquetes_de_cama(base, 3, 60.0)[1], 60.0)
    assert n > 0
    assert c.receptor.snapshot(ficha["estadia_id"], 60.0) is not None


def test_paquete_repetido_es_detectado_por_el_receptor(base):
    c = SV.Central(base)
    c.activar_emisores(camas=[c_ for c_ in range(1, 16) if c_ != 3])
    c.registrar_paciente(3, **EMI.EmisorReplay(base, 3).datos_paciente())
    p = DEMO.paquetes_de_cama(base, 3, 60.0)[1]
    c.ingresar_paquete(p, 60.0)
    n_ev = len(c.receptor.eventos_calidad)
    c.ingresar_paquete(p, 61.0)
    assert len(c.receptor.eventos_calidad) > n_ev


# ---------------------------------------------------------------------------------------------- TCP entre procesos (en bucle local)
def test_tcp_emisor_externo_de_una_cama(base):
    c = SV.Central(base)
    c.activar_emisores(camas=[k for k in range(1, 16) if k != 3])
    ficha = EMI.EmisorReplay(base, 3).datos_paciente()
    c.registrar_paciente(3, **ficha)
    escucha = ET.EscuchaTCP(c, puerto=0).iniciar()
    try:
        paquetes = DEMO.paquetes_de_cama(base, 3, 300.0)
        malo = {"cama": 3, "seq": 99}                       # incumple el contrato
        respuestas = ET.enviar_paquetes(paquetes + [malo], escucha.puerto)
    finally:
        escucha.detener()
    assert len(respuestas) == len(paquetes) + 1
    assert all(r.startswith("OK") for r in respuestas[:-1]), respuestas
    assert respuestas[-1].startswith("ERROR")
    # la cama externa quedó en el receptor, con los mismos valores que la base en ese tramo
    s_rec = _tv(c.receptor.serie(ficha["estadia_id"], "fc", 0, 300))
    s_bas = _tv(base.serie(ficha["estadia_id"], "fc", 0, 300))
    assert s_rec[1] and s_rec == s_bas


def test_tcp_json_mal_formado(base):
    import socket
    c = SV.Central(base)
    c.activar_emisores(camas=[1])
    escucha = ET.EscuchaTCP(c, puerto=0).iniciar()
    try:
        with socket.create_connection(("127.0.0.1", escucha.puerto), timeout=5) as s:
            f = s.makefile("rwb")
            f.write(b"esto no es json\n")
            f.flush()
            assert f.readline().decode().startswith("ERROR")
    finally:
        escucha.detener()


# ---------------------------------------------------------------------------------------------- la base no se toca
def test_la_base_de_referencia_no_cambio_con_nada_de_lo_anterior():
    """El archivo se compara contra su huella al empezar el módulo de pruebas (ver conftest implícito abajo)."""
    assert _HUELLA_INICIAL == _hash(CFG.BASE_ORIGINAL)


_HUELLA_INICIAL = _hash(CFG.BASE_ORIGINAL)
