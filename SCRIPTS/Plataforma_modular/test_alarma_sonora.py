# -*- coding: utf-8 -*-
"""
test_alarma_sonora.py — Alarma audible: criterio de qué suena, sonidos, interruptor y registro de quién lo cambió.

Uso (desde SCRIPTS\\Plataforma_modular):   python -m pytest test_alarma_sonora.py -v
No necesita benchmark_uti.db: usa una plataforma_uti.db temporal por prueba (no toca la real).
"""
import io
import struct
import sys
import wave
from pathlib import Path

import pytest

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))

import alarma_sonora as AS  # noqa: E402
import persistencia as PE  # noqa: E402
import roles as RO  # noqa: E402

JEFE = "DR. OLMOS, CARLOS (JEFATURA)"
ENFERMERA = "LIC. ENFERMERIA (TURNO)"
AUDITOR = "AUDITORIA (SOLO LECTURA)"


@pytest.fixture
def pers(tmp_path):
    return PE.Persistencia(tmp_path / "prueba.db")


def _muestras(wav_bytes):
    with wave.open(io.BytesIO(wav_bytes)) as w:
        n = w.getnframes()
        datos = struct.unpack("<%dh" % n, w.readframes(n))
        return datos, w.getframerate(), w.getnchannels(), w.getsampwidth()


# ------------------------------------------------------------------ qué suena
def test_suena_la_prioridad_mas_alta_y_un_solo_patron():
    assert AS.nivel_sonoro({}) is None
    assert AS.nivel_sonoro(None) is None
    assert AS.nivel_sonoro({1: "ADVERTENCIA"}) == "ADVERTENCIA"
    assert AS.nivel_sonoro({1: "ADVERTENCIA", 2: "CRITICA", 3: "ADVERTENCIA"}) == "CRITICA"   # varias camas: no se suman sonidos


def test_las_fallas_tecnicas_no_suenan():
    assert AS.nivel_sonoro({1: "REQUIERE REVISION"}) is None
    assert AS.nivel_sonoro({1: "REQUIERE REVISION", 2: "ADVERTENCIA"}) == "ADVERTENCIA"


def test_reconocida_no_suena():
    """pendientes_por_cama solo trae las alarmas clínicas abiertas y SIN reconocer; reconocer deja el diccionario vacío."""
    import pandas as pd
    import presentacion_alarmas as PA
    ev = pd.DataFrame([{"cama_id": 3, "nivel": "CRITICA", "t_fin_s": None, "reconocido_por": None}])
    assert AS.nivel_sonoro(PA.pendientes_por_cama(ev)) == "CRITICA"
    ev["reconocido_por"] = JEFE
    assert AS.nivel_sonoro(PA.pendientes_por_cama(ev)) is None


# ------------------------------------------------------------------ los sonidos
@pytest.mark.parametrize("nivel", AS.NIVELES_SONORO)
def test_wav_valido_con_rafaga_y_silencio_hasta_la_repeticion(nivel):
    datos, tasa, canales, ancho = _muestras(AS.onda_wav(nivel))
    assert (canales, ancho, tasa) == (1, 2, AS.TASA_HZ)
    assert len(datos) == int(AS.TASA_HZ * AS.duracion_ciclo_s(nivel))
    assert max(abs(x) for x in datos) > 8000                      # se oye
    assert max(abs(x) for x in datos) < 32767                     # sin saturar
    cola = datos[-int(AS.TASA_HZ * 1.0):]
    assert max(abs(x) for x in cola) == 0                         # silencio final: la repetición no es continua


def _pulsos(datos):
    """Cantidad de pulsos: tramos de sonido separados por silencios de al menos 40 ms."""
    umbral, silencio_min, n, activo, mudo = 500, int(AS.TASA_HZ * 0.04), 0, False, 0
    for x in datos:
        if abs(x) > umbral:
            if not activo:
                n += 1
            activo, mudo = True, 0
        else:
            mudo += 1
            if mudo >= silencio_min:
                activo = False
    return n


def test_la_prioridad_se_distingue_por_cantidad_de_pulsos_y_tono():
    crit, _, _, _ = _muestras(AS.onda_wav("CRITICA"))
    adv, _, _, _ = _muestras(AS.onda_wav("ADVERTENCIA"))
    assert _pulsos(crit) == 5 and _pulsos(adv) == 3
    assert AS.PATRONES["CRITICA"][0] > AS.PATRONES["ADVERTENCIA"][0]          # crítica más aguda
    assert 150 <= AS.PATRONES["ADVERTENCIA"][0] < AS.PATRONES["CRITICA"][0] <= 1000   # tono fundamental en el rango de la norma
    assert AS.duracion_ciclo_s("CRITICA") < AS.duracion_ciclo_s("ADVERTENCIA")  # la crítica se repite más seguido


def test_sonido_de_prueba_tiene_las_dos_prioridades_y_nivel_desconocido_falla():
    datos, _, _, _ = _muestras(AS.onda_prueba())
    assert _pulsos(datos) == 3 + 5
    with pytest.raises(KeyError):
        AS.onda_wav("REQUIERE REVISION")


# ------------------------------------------------------------------ estado y auditoría
def test_por_defecto_esta_desactivada_y_no_registra_nada(pers):
    assert pers.alarma_sonora_activa() is False
    assert len(pers.auditoria()) == 0


def test_activar_y_desactivar_dejan_quien_cuando_y_perfil(pers):
    c = pers.nueva_corrida(JEFE, t_s=0)
    i1 = pers.cambiar_alarma_sonora(True, ENFERMERA, corrida_id=c, t_s=125.0)
    assert i1 is not None and pers.alarma_sonora_activa() is True
    i2 = pers.cambiar_alarma_sonora(False, JEFE, corrida_id=c, t_s=300.0)
    assert i2 is not None and pers.alarma_sonora_activa() is False
    a = pers.auditoria()
    a = a[a["accion"].isin([AS.ACCION_ACTIVAR, AS.ACCION_DESACTIVAR])]
    assert list(a["accion"]) == [AS.ACCION_ACTIVAR, AS.ACCION_DESACTIVAR]
    assert list(a["operador"]) == [ENFERMERA, JEFE]
    assert list(a["rol"]) == ["Enfermería", "Jefatura"]
    assert list(a["t_s"]) == [125.0, 300.0]
    assert all(str(r).startswith("20") for r in a["registrado"])                 # hora real registrada
    assert "ACTIVADA" in a["detalle"].iloc[0] and "DESACTIVADA" in a["detalle"].iloc[1]
    assert pers.verificar_auditoria()["ok"]                                     # la cadena de huellas sigue íntegra


def test_repetir_el_mismo_estado_no_duplica_la_auditoria(pers):
    assert pers.cambiar_alarma_sonora(False, JEFE) is None                      # ya estaba desactivada
    assert pers.cambiar_alarma_sonora(True, JEFE) is not None
    assert pers.cambiar_alarma_sonora(True, ENFERMERA) is None                  # ya estaba activada
    assert len(pers.auditoria()) == 1


def test_el_estado_sobrevive_al_reinicio_de_la_plataforma(tmp_path):
    ruta = tmp_path / "persistente.db"
    PE.Persistencia(ruta).cambiar_alarma_sonora(True, JEFE)
    assert PE.Persistencia(ruta).alarma_sonora_activa() is True


def test_las_acciones_tienen_etiqueta_legible_en_la_auditoria():
    assert PE.ACCIONES_AUDITORIA[AS.ACCION_ACTIVAR] == "Alarma audible activada"
    assert PE.ACCIONES_AUDITORIA[AS.ACCION_DESACTIVAR] == "Alarma audible desactivada"
    assert AS.activa_desde_accion(AS.ACCION_ACTIVAR) is True
    assert AS.activa_desde_accion(AS.ACCION_DESACTIVAR) is False
    assert AS.activa_desde_accion("RECONOCER_ALARMA") is None


# ------------------------------------------------------------------ permisos
def test_permiso_para_todos_menos_auditoria():
    for op in RO.OPERADORES:
        assert RO.puede(op, "configurar_alarma_sonora") == (op != AUDITOR), op


# ------------------------------------------------------------------ pantalla (Streamlit AppTest, sin la base clínica)
def _abrir_config(operador, ruta_db):
    from streamlit.testing.v1 import AppTest
    # AppTest.from_function no pasa argumentos: se inyectan como texto en el cuerpo de la función
    codigo = (
        "import sys\n"
        f"sys.path.insert(0, {str(AQUI)!r})\n"
        "import persistencia as pe\nimport panel_alarma_sonora as pas\n"
        f"P = pe.Persistencia({str(ruta_db)!r})\n"
        f"pas.panel_configuracion(P, {operador!r}, 1, 42.0)\n"
    )
    return AppTest.from_string(codigo, default_timeout=30).run()


def test_pantalla_el_interruptor_registra_quien_lo_acciono(tmp_path):
    ruta = tmp_path / "ui.db"
    at = _abrir_config(JEFE, ruta)
    assert not at.exception
    assert len(at.toggle) == 1 and at.toggle[0].value is False and "DESACTIVADA" in at.toggle[0].label
    at.toggle[0].set_value(True).run()
    assert not at.exception
    assert at.toggle[0].value is True and "ACTIVADA" in at.toggle[0].label and "DESACTIVADA" not in at.toggle[0].label
    p = PE.Persistencia(ruta)
    a = p.auditoria()
    assert list(a["accion"]) == [AS.ACCION_ACTIVAR] and list(a["operador"]) == [JEFE] and list(a["t_s"]) == [42.0]
    assert any(JEFE in c.value for c in at.caption)                               # «Último cambio: activada por …»
    at.toggle[0].set_value(False).run()
    assert list(PE.Persistencia(ruta).auditoria()["accion"]) == [AS.ACCION_ACTIVAR, AS.ACCION_DESACTIVAR]


def test_pantalla_auditoria_solo_lectura_no_puede_cambiarla(tmp_path):
    at = _abrir_config(AUDITOR, tmp_path / "ui2.db")
    assert not at.exception
    assert at.toggle[0].disabled
    assert len(PE.Persistencia(tmp_path / "ui2.db").auditoria()) == 0


def test_pantalla_boton_probar_sonido_no_registra_nada(tmp_path):
    ruta = tmp_path / "ui3.db"
    at = _abrir_config(ENFERMERA, ruta)
    prueba = [b for b in at.button if b.label == "PROBAR SONIDO"]
    assert prueba
    prueba[0].click().run()
    assert not at.exception
    assert len(PE.Persistencia(ruta).auditoria()) == 0


def _abrir_monitoreo(ruta_db, activa, pendientes):
    from streamlit.testing.v1 import AppTest
    codigo = (
        "import sys\n"
        f"sys.path.insert(0, {str(AQUI)!r})\n"
        "import persistencia as pe\nimport panel_alarma_sonora as pas\n"
        f"P = pe.Persistencia({str(ruta_db)!r})\n"
        f"P.cambiar_alarma_sonora({activa!r}, {JEFE!r})\n"
        f"act, niv = pas.audio_monitoreo(P, {pendientes!r})\n"
        "pas.estado_en_monitoreo(act, niv)\n"
    )
    return AppTest.from_string(codigo, default_timeout=30).run()


@pytest.mark.parametrize("activa,pendientes,texto,suena", [
    (False, {1: "CRITICA"}, "DESACTIVADA", False),     # desactivada: aunque haya alarma, no suena
    (True, {}, "en silencio", False),                   # activada sin alarmas: silencio
    (True, {1: "ADVERTENCIA"}, "SONANDO: alarma advertencia", True),
    (True, {1: "ADVERTENCIA", 2: "CRITICA"}, "SONANDO: alarma critica", True),
])
def test_pantalla_monitoreo_emite_audio_solo_cuando_corresponde(tmp_path, activa, pendientes, texto, suena):
    at = _abrir_monitoreo(tmp_path / "m.db", activa, pendientes)
    assert not at.exception
    assert any(texto in c.value for c in at.caption), [c.value for c in at.caption]
    audio = at.get("audio")
    assert len(audio) == (1 if suena else 0)                                      # un solo reproductor aunque alarmen varias camas
    if suena:
        assert audio[0].proto.autoplay and audio[0].proto.loop                    # arranca solo y repite hasta reconocer
