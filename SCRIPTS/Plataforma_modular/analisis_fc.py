# -*- coding: utf-8 -*-
"""
analisis_fc.py — Evolución de la frecuencia cardíaca (FC) para la vista clínica.

Todo se calcula con los datos que ya están en la base (serie de FC del monitor, ~1 muestra/min, más las
mediciones manuales) y nunca con datos posteriores al instante simulado. No depende de Streamlit ni de
Plotly: son funciones puras que se pueden probar solas (ver el bloque `if __name__ == "__main__"`).

Es DESCRIPTIVO: informa qué valores tuvo la FC y cómo cambió, sin rangos de referencia, sin categorías (normal, taquicardia, ...)
y sin posibles causas. La interpretación queda a criterio del profesional que mira la pantalla, porque un mismo valor
puede ser esperable en un paciente y preocupante en otro. Las alarmas se evalúan aparte (reglas_basicas.py).

Qué entrega:
  * tendencia(t_s, valores)  -> pendiente en lpm/h, cambio, mínimo y máximo en la ventana
  * flecha(tend)             -> símbolo ▲ ▼ ► según el sentido de la pendiente
  * indice_shock(fc, pas)    -> FC / PAS (cociente; sin interpretación)
  * leer_fc(...)             -> resumen de la última hora para mostrar en la pantalla
"""
import numpy as np

VENTANA_TENDENCIA_S = 3600.0     # pendiente y rango: última hora
UMBRAL_PENDIENTE_LPM_H = 5.0     # por debajo de esto la flecha de las tarjetas es «►» (sin cambio apreciable)


def _limpiar(t_s, valores):
    t = np.asarray(t_s, dtype=float)
    v = np.asarray(valores, dtype=float)
    m = ~(np.isnan(t) | np.isnan(v))
    return t[m], v[m]


def tendencia(t_s, valores, t_actual, ventana_s=VENTANA_TENDENCIA_S, min_puntos=6, min_cobertura_s=1200.0):
    """Pendiente por regresión lineal sobre la ventana. Devuelve None si hay pocos datos.

    pendiente_h : lpm por hora        cambio : último - primero de la ventana (lpm)
    vmin, vmax  : extremos de la ventana    n : puntos usados
    sentido     : 'sube' | 'baja' | 'estable' (según UMBRAL_PENDIENTE_LPM_H)
    primero, ultimo : primer y último valor de la ventana
    """
    t, v = _limpiar(t_s, valores)
    m = t >= t_actual - ventana_s
    t, v = t[m], v[m]
    if len(v) < min_puntos or (t[-1] - t[0]) < min_cobertura_s:
        return None
    pend = float(np.polyfit((t - t[0]) / 3600.0, v, 1)[0])
    if abs(pend) < UMBRAL_PENDIENTE_LPM_H:
        sentido = "estable"
    else:
        sentido = "sube" if pend > 0 else "baja"
    return {"pendiente_h": pend, "cambio": float(v[-1] - v[0]), "vmin": float(v.min()), "vmax": float(v.max()),
            "n": int(len(v)), "sentido": sentido, "primero": float(v[0]), "ultimo": float(v[-1])}


def flecha(tend):
    """Símbolo corto para tarjetas: ▲ ▼ ► (vacío si no hay dato)."""
    if tend is None:
        return ""
    return {"sube": "▲", "baja": "▼", "estable": "►"}[tend["sentido"]]


def indice_shock(fc, pas):
    """FC / PAS. None si falta alguno."""
    if fc is None or pas is None or pas <= 0:
        return None
    return float(fc) / float(pas)


def leer_fc(fc, vigente, antiguedad_txt, tend):
    """Resumen descriptivo de la FC: devuelve dict(color, resumen, puntos[]) con textos en español.

    `puntos` es una lista de (rotulo, texto, color). No incluye rangos de referencia, categorías ni causas posibles."""
    if fc is None:
        return {"color": "#777777", "resumen": "Sin dato de FC en este momento.", "puntos": []}
    puntos = []
    if not vigente:
        puntos.append(("Dato desactualizado",
                       f"El último valor de FC es de {antiguedad_txt or 'hace tiempo'}; puede no reflejar el estado actual. "
                       "Verificar sensor/derivación.", "#00BCD4"))
    if tend is not None:
        puntos.append(("Última hora",
                       f"De {tend['primero']:.0f} a {tend['ultimo']:.0f} lpm (cambio {tend['cambio']:+.0f} lpm). "
                       f"Mínimo {tend['vmin']:.0f}, máximo {tend['vmax']:.0f}. Pendiente {tend['pendiente_h']:+.0f} lpm/h.", "#A0A0A0"))
    else:
        puntos.append(("Última hora", "Todavía no hay suficientes datos en la última hora para describir la evolución.", "#777777"))
    return {"color": "#A0A0A0", "resumen": f"{fc:.0f} lpm", "puntos": puntos}


# ---------------------------------------------------------------------------
# Prueba rápida:  python analisis_fc.py
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    rng = np.random.default_rng(1)
    t = np.arange(-7200, 1, 60.0)
    caso = {
        "estable": 80 + rng.normal(0, 1.2, len(t)),
        "en_ascenso": 85 + np.clip((t + 3600) / 3600, 0, 1) * 40 + rng.normal(0, 1, len(t)),
        "plana": np.full(len(t), 77.0),
    }
    for nombre, v in caso.items():
        te = tendencia(t, v, 0.0)
        lec = leer_fc(float(v[-1]), True, "", te)
        print(f"[{nombre}] {lec['resumen']}")
        for rot, txt, _ in lec["puntos"]:
            print(f"   - {rot}: {txt}")
