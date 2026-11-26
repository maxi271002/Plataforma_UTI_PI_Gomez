# -*- coding: utf-8 -*-
"""
presentacion_alarmas.py — Cómo se ven las alarmas (criterios visuales).

Por qué existe: la norma IEC 60601-1-8 fija el color y el parpadeo de cada prioridad de alarma. Estos valores
estaban repartidos por la interfaz; acá viven juntos, sin depender de Streamlit, para poder probarlos y documentarlos.

Qué se tomó de la norma (y qué no):
  * Color: rojo = prioridad alta (alarma CRÍTICA); amarillo = prioridad media (ADVERTENCIA); cian = prioridad baja
    (fallas técnicas). El rojo no se usa para identificar ningún parámetro ni onda.
  * Parpadeo: rojo ~2 Hz (rango de la norma 1,4–2,8 Hz); amarillo ~0,6 Hz (0,4–0,8 Hz); el cian queda fijo. Parpadea el
    contorno de la tarjeta de la cama y la marca de prioridad (!!!, !!); los números no parpadean, para poder leerlos.
  * Sonido: opcional (alarma_sonora.py). Se eliminó el 9/11 porque con varias camas en alarma generaba sobrealarmado; vuelve el 19/11
    como interruptor del modo CONFIGURACION, desactivado por defecto, con UN solo patrón (el de mayor prioridad) y registrado en la auditoría.
  * Reconocer una alarma deja el contorno fijo (la alarma sigue a la vista mientras dura).
  * NO se afirma conformidad con la norma: no se midió luminancia ni temporización en un equipo real.
"""

# ----------------------------------------------------------------- colores de alarma
ROJO = "#E74C3C"            # prioridad alta: alarma CRÍTICA
AMARILLO = "#F1C40F"        # prioridad media: ADVERTENCIA
CIAN = "#00BCD4"            # prioridad baja: falla técnica (REQUIERE REVISION)
NEUTRO = "#90A4AE"          # información sin alarma
COLOR_ESTADO = {"CRITICA": ROJO, "ADVERTENCIA": AMARILLO, "REQUIERE REVISION": CIAN, "ESTABLE": "#2A2A2A"}

# ----------------------------------------------------------------- colores de parámetros (sin rojo, amarillo ni cian)
COLOR_FC = "#2ECC71"        # verde
COLOR_SPO2 = "#3498DB"      # azul
COLOR_PA = "#B388FF"        # violeta
COLOR_PA_SUAVE = "#D1C4E9"  # violeta claro (presión media junto a la sistólica)
COLOR_FR = "#E0E0E0"        # blanco grisáceo

# ----------------------------------------------------------------- parpadeo
PARPADEO_HZ = {"CRITICA": 2.0, "ADVERTENCIA": 0.6}
MARCA_PRIORIDAD = {"CRITICA": "!!!", "ADVERTENCIA": "!!"}
CLASE_PARPADEO = {"CRITICA": "parp-critica", "ADVERTENCIA": "parp-advertencia"}
NIVELES_CLINICOS = ("CRITICA", "ADVERTENCIA")            # de mayor a menor


def css_parpadeo():
    """Hoja de estilo del parpadeo. La interfaz anula todas las animaciones (para que no titile al recargar cada segundo):
    estas clases las reactivan, y como el HTML de una tarjeta solo cambia cuando cambian sus datos, la fase se mantiene."""
    partes = []
    for nivel, hz in PARPADEO_HZ.items():
        clase, color = CLASE_PARPADEO[nivel], COLOR_ESTADO[nivel]
        periodo = 1.0 / hz
        partes.append(
            f"@keyframes {clase} {{ 0% {{ border-color: {color}; box-shadow: 0 0 10px {color}99; }} "
            f"50% {{ border-color: #2A2A2A; box-shadow: none; }} 100% {{ border-color: {color}; box-shadow: 0 0 10px {color}99; }} }}\n"
            f".{clase} {{ animation-name: {clase}; animation-duration: {periodo:.3f}s !important; "
            f"animation-timing-function: steps(1, end); animation-iteration-count: infinite; }}\n"
            f".{clase}-marca {{ animation: {clase}-marca {periodo:.3f}s steps(1, end) infinite; animation-duration: {periodo:.3f}s !important; }}\n"
            f"@keyframes {clase}-marca {{ 0% {{ opacity: 1; }} 50% {{ opacity: 0.15; }} 100% {{ opacity: 1; }} }}")
    return "\n".join(partes)


def clase_parpadeo(nivel, reconocida):
    """Clase CSS de la tarjeta: parpadea solo si es una alarma clínica sin reconocer."""
    return CLASE_PARPADEO.get(nivel, "") if (nivel in CLASE_PARPADEO and not reconocida) else ""


def marca_html(nivel, reconocida):
    """Marca de prioridad (!!! / !!) delante del mensaje clínico; parpadea mientras no se reconoce."""
    m = MARCA_PRIORIDAD.get(nivel)
    if not m:
        return ""
    clase = f" class='{CLASE_PARPADEO[nivel]}-marca'" if not reconocida else ""
    return f"<span{clase} style='margin-right:4px;'>{m}</span>"


# ----------------------------------------------------------------- reconocimiento
def pendientes_por_cama(eventos):
    """{cama_id: nivel más alto de las alarmas clínicas abiertas y sin reconocer} a partir de la tabla de eventos."""
    if eventos is None or len(eventos) == 0:
        return {}
    abiertos = eventos[eventos["t_fin_s"].isna() & eventos["reconocido_por"].isna() & eventos["nivel"].isin(NIVELES_CLINICOS)]
    out = {}
    for cama, nivel in zip(abiertos["cama_id"], abiertos["nivel"]):
        actual = out.get(int(cama))
        if actual is None or NIVELES_CLINICOS.index(nivel) < NIVELES_CLINICOS.index(actual):
            out[int(cama)] = nivel
    return out


# ----------------------------------------------------------------- orden de las camas por prioridad de alarma
ORDEN_ESTADO = {"CRITICA": 0, "ADVERTENCIA": 1, "REQUIERE REVISION": 2, "ESTABLE": 3}
DESCRIPCION_ORDEN = ("Primero las camas con alarma crítica, luego advertencia, luego falla técnica y al final las que no tienen alarma activa; "
                     "las camas libres van últimas. Dentro de cada grupo, primero las alarmas sin reconocer, después las camas con más "
                     "alarmas activas y, a igual cantidad, por número de box.")


def clave_prioridad(ocupada, estado, sin_reconocer, n_activas, cama):
    """Clave de orden de una cama (menor = más arriba). Solo usa lo que está activo ahora: el estado de alarma que ya muestra la tarjeta,
    si hay una alarma clínica sin reconocer y cuántas alarmas activas tiene. No usa tiempos ni historial, para que las tarjetas no se
    reacomoden sin que cambie algo visible."""
    if not ocupada:
        return (4, 0, 0, int(cama))
    return (ORDEN_ESTADO.get(estado, 3), 0 if sin_reconocer else 1, -int(n_activas), int(cama))


def orden_por_prioridad(camas):
    """Lista de camas ordenada por prioridad de alarma. `camas`: {cama: {"ocupada": bool, "estado": str, "sin_reconocer": bool,
    "n_activas": int}} (las claves de cada cama salvo "ocupada" pueden faltar en las libres)."""
    return sorted(camas, key=lambda c: clave_prioridad(camas[c].get("ocupada", False), camas[c].get("estado", "ESTABLE"),
                                                       camas[c].get("sin_reconocer", False), camas[c].get("n_activas", 0), c))
