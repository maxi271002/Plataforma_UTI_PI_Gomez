# -*- coding: utf-8 -*-
"""
seguimiento.py — Seguimiento por segundo del monitor, derivado de las ondas (125 Hz).

El monitor de cada cama registra tres ondas continuas (ECG II, presión arterial invasiva ABP y pletismografía PLETH), que la
interfaz muestra todo el tiempo, y sus valores numéricos, que la base guarda una vez por minuto. Este módulo calcula, para cada
segundo, los valores que se pueden obtener de las ondas con un método simple y trazable:

  fc_1s            frecuencia cardíaca desde los intervalos entre ondas R del ECG, con los latidos de los últimos 8 s
  pa_inv_sis_1s    presión sistólica: máximo de la onda ABP en los últimos 2 s
  pa_inv_dia_1s    presión diastólica: mínimo de la onda ABP en los últimos 2 s
  pa_inv_media_1s  presión media: promedio de la onda ABP en los últimos 2 s

No se derivan SpO2 ni frecuencia respiratoria: la SpO2 requiere la calibración del sensor y la FR la calcula el monitor con
un algoritmo propio; ambas siguen llegando una vez por minuto. Solo se usan datos hasta el segundo t (nunca futuros), con la
salvedad de que los picos R se detectan una sola vez sobre el tramo registrado con un filtro de fase cero, igual que el resto
de la plataforma. Son valores derivados de la señal, NO los números del monitor: no reemplazan a fc ni a pa_inv_*.
"""
import numpy as np

VARIABLES_1S = ("fc_1s", "pa_inv_sis_1s", "pa_inv_dia_1s", "pa_inv_media_1s")
VENTANA_FC_S = 8.0           # latidos considerados para la FC
VENTANA_PA_S = 2.0           # ventana de la presión (cubre al menos un latido hasta 30 lpm)
MIN_LATIDOS = 3              # con menos latidos en la ventana no se informa FC
RANGO_RR_MS = (300.0, 2000.0)
PULSO_MIN_MMHG = 10.0        # una presión pulsátil con menos de 10 mmHg de amplitud se considera onda amortiguada o sin señal
MIN_FRACCION_PA = 0.8        # fracción mínima de muestras válidas de la ventana de presión


def disponible(base, estadia):
    """Canales de señal disponibles para la estadía: {'ecg': bool, 'abp': bool}, o None si no tiene tramo."""
    info = base.info_tramo(estadia)
    if info is None:
        return None
    nombres = [c.upper() for c in info["canales"]]
    return {"ecg": any(c in ("II", "ECG", "I", "V") for c in nombres), "abp": "ABP" in nombres}


def valores(ritmo, base, estadia, t):
    """Valores del segundo t: {variable: valor} solo con las variables que se pudieron calcular."""
    info = base.info_tramo(estadia)
    if info is None:
        return {}
    out = {}
    picos = ritmo.picos_r(estadia, info["ruta"])
    if len(picos):
        a = np.searchsorted(picos, t - VENTANA_FC_S, side="right")
        b = np.searchsorted(picos, t, side="right")
        p = picos[a:b]
        if len(p) >= MIN_LATIDOS:
            rr = np.diff(p) * 1000.0
            rr = rr[(rr >= RANGO_RR_MS[0]) & (rr <= RANGO_RR_MS[1])]
            if len(rr) >= MIN_LATIDOS - 1:
                out["fc_1s"] = float(60000.0 / rr.mean())
    tramo = ritmo.tramo(estadia, info["ruta"])
    if "ABP" in [c.upper() for c in tramo.canales]:
        v = tramo.ventana(max(0.0, t - VENTANA_PA_S), t, ["ABP"])
        y = next(iter(v.values()))[1] if v else np.array([])
        ok = y[~np.isnan(y)] if len(y) else y
        if len(y) and len(ok) >= MIN_FRACCION_PA * VENTANA_PA_S * tramo.fs and (ok.max() - ok.min()) >= PULSO_MIN_MMHG:
            out["pa_inv_sis_1s"] = float(ok.max())
            out["pa_inv_dia_1s"] = float(ok.min())
            out["pa_inv_media_1s"] = float(ok.mean())
    return out
