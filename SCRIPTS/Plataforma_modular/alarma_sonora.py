# -*- coding: utf-8 -*-
"""
alarma_sonora.py — Alarma audible de la central (criterio y sonidos). No depende de Streamlit.

Qué hace
  * Decide si debe sonar algo: suena mientras haya al menos una alarma CLÍNICA abierta y sin reconocer. Las fallas técnicas (cian)
    no suenan. Si varias camas alarman a la vez suena UN solo patrón, el de mayor prioridad (no se suman tonos: así no se repite
    el sobrealarmado que llevó a quitar el sonido el 9/11). Reconocer la alarma la silencia, igual que detiene su parpadeo.
  * Genera los sonidos como audio WAV (sin archivos externos): CRÍTICA = ráfaga de 5 pulsos agudos cada ~3,5 s;
    ADVERTENCIA = ráfaga de 3 pulsos más graves cada ~6 s. La prioridad se distingue por la cantidad de pulsos, el tono y la
    repetición, como hace la IEC 60601-1-8 (diseño «inspirado en» la norma: NO se midieron nivel sonoro ni temporización en un
    equipo real y no se declara conformidad).
  * Una persona decide si la alarma audible está activa o no, y eso queda en la auditoría (persistencia.cambiar_alarma_sonora):
    quién, con qué perfil, cuándo (hora real y segundo simulado) y a qué estado. Por defecto está DESACTIVADA.

Límite de los navegadores: no dejan reproducir sonido hasta que la persona hizo clic en la página (iniciar sesión ya cuenta).
Si se recarga la página con F5, hay que volver a hacer un clic en cualquier lado.
"""
import io
import math
import struct
import wave
from functools import lru_cache

NIVELES_SONORO = ("CRITICA", "ADVERTENCIA")          # de mayor a menor prioridad

ACCION_ACTIVAR = "ALARMA_SONORA_ACTIVAR"
ACCION_DESACTIVAR = "ALARMA_SONORA_DESACTIVAR"

TASA_HZ = 8000
# nivel -> (frecuencia Hz, pulsos, duración de cada pulso s, silencio entre pulsos s, duración total del ciclo s)
PATRONES = {
    "CRITICA": (880.0, 5, 0.12, 0.08, 3.5),
    "ADVERTENCIA": (587.0, 3, 0.20, 0.15, 6.0),
}


def nivel_sonoro(pendientes):
    """Nivel que debe sonar a partir de {cama: nivel pendiente} (presentacion_alarmas.pendientes_por_cama), o None."""
    niveles = set((pendientes or {}).values())
    for nivel in NIVELES_SONORO:
        if nivel in niveles:
            return nivel
    return None


def _pulso(frecuencia, duracion_s):
    """Pulso con tono fundamental + 2.º armónico y rampas de 8 ms (sin chasquidos al empezar y terminar)."""
    n = int(TASA_HZ * duracion_s)
    rampa = max(1, int(TASA_HZ * 0.008))
    muestras = []
    for i in range(n):
        t = i / TASA_HZ
        v = math.sin(2 * math.pi * frecuencia * t) + 0.3 * math.sin(2 * math.pi * 2 * frecuencia * t)
        env = min(1.0, i / rampa, (n - 1 - i) / rampa)
        muestras.append(0.55 * v / 1.3 * env)
    return muestras


def _wav(muestras):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(TASA_HZ)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1.0, min(1.0, m)) * 32767)) for m in muestras))
    return buf.getvalue()


def _rafaga(nivel):
    frecuencia, pulsos, dur, sil, _ = PATRONES[nivel]
    muestras = []
    for i in range(pulsos):
        muestras += _pulso(frecuencia, dur)
        if i < pulsos - 1:
            muestras += [0.0] * int(TASA_HZ * sil)
    return muestras


@lru_cache(maxsize=None)
def onda_wav(nivel):
    """WAV de un ciclo completo (ráfaga + silencio hasta la repetición); se reproduce en bucle mientras la alarma siga sin reconocer."""
    if nivel not in PATRONES:
        raise KeyError(f"Nivel sin sonido: {nivel}")
    muestras = _rafaga(nivel)
    total = int(TASA_HZ * PATRONES[nivel][4])
    muestras += [0.0] * max(0, total - len(muestras))
    return _wav(muestras)


@lru_cache(maxsize=None)
def onda_prueba():
    """Una sola ráfaga de cada prioridad (advertencia y luego crítica) para comprobar el volumen, sin repetición."""
    return _wav(_rafaga("ADVERTENCIA") + [0.0] * int(TASA_HZ * 0.6) + _rafaga("CRITICA"))


def duracion_ciclo_s(nivel):
    return PATRONES[nivel][4]


def activa_desde_accion(accion):
    """Estado que deja una acción de auditoría: True / False, o None si no es una acción de la alarma audible."""
    return {ACCION_ACTIVAR: True, ACCION_DESACTIVAR: False}.get(accion)
