# -*- coding: utf-8 -*-
"""
rotacion_camas.py — Sugerencia de rotación de camas para los ingresos (modo GESTION DE CAMAS (ADT)).

Criterio: la próxima cama sugerida es la que se desocupó primero (la que lleva más tiempo libre). Así las camas rotan en lugar de
usarse siempre las mismas.
  * Es una SUGERENCIA, no una regla: si se ingresa a otra cama no se advierte nada ni se registra un desvío. La cola se arma sola con
    lo que pasó: una cama ocupada sale de la cola y una cama liberada entra al final.
    Ejemplo: se liberan los boxes 7, 8 y 9, en ese orden → cola 7, 8, 9. Si el siguiente ingreso va al 9, la cola queda 7, 8 y se sigue
    sugiriendo el 7.
  * Las camas que ya estaban libres al empezar la corrida llevan más tiempo libre que cualquiera liberada después: van primero, por
    número de box.
  * Reemplaza al cartel fijo «protocolo de higiene: 120 min de desinfección», que no tenía una fuente donde apoyarse (ver LEEME).
    No se modela ningún tiempo de limpieza.
No depende de Streamlit (salvo mostrar(), que lo importa al usarse).
"""
import math


def cola_rotacion(base_camas, ordenes):
    """Camas libres en el orden en que conviene ocuparlas.

    base_camas: {cama_id: estadia_id | None} al empezar la corrida.
    ordenes: [(t_s, cama_id, estadia_id | None)] de la más antigua a la más nueva (estadia None = se liberó la cama).
    Devuelve [{"posicion": 1, "cama": 7, "libre_desde_s": 120.0 | None}], donde None = libre desde el inicio de la corrida."""
    ocupada = {int(c): e is not None for c, e in base_camas.items()}
    rango = {c: (0, c) for c, o in ocupada.items() if not o}        # libres desde el inicio: primero, por número de box
    desde = {c: None for c in rango}
    n = 0
    for t_s, cama, estadia in ordenes:
        cama = int(cama)
        if estadia is None or (isinstance(estadia, float) and math.isnan(estadia)):
            if ocupada.get(cama, False):                              # liberar una cama ya libre no cambia nada
                ocupada[cama] = False
                n += 1
                rango[cama] = (1, n)
                desde[cama] = float(t_s)
        else:
            ocupada[cama] = True
            rango.pop(cama, None)
            desde.pop(cama, None)
    cola = sorted(rango, key=lambda c: rango[c])
    return [{"posicion": i + 1, "cama": c, "libre_desde_s": desde[c]} for i, c in enumerate(cola)]


def cola_desde_tabla(base_camas, ordenes_df):
    """Igual que cola_rotacion con la tabla de órdenes de persistencia.ordenes_adt (viene de la más nueva a la más vieja)."""
    if ordenes_df is None or len(ordenes_df) == 0:
        return cola_rotacion(base_camas, [])
    cron = ordenes_df.iloc[::-1]
    return cola_rotacion(base_camas, list(zip(cron["t_s"], cron["cama_id"], cron["estadia_id"])))


def sugerida(cola):
    return cola[0]["cama"] if cola else None


def ordenar_libres(camas_libres, cola):
    """Las camas libres en el orden de la cola (la sugerida primero); lo que la cola no conozca va al final."""
    en_cola = [x["cama"] for x in cola if x["cama"] in set(camas_libres)]
    return en_cola + [c for c in sorted(camas_libres) if c not in en_cola]


def etiqueta_libre_desde(x):
    return "libre desde el inicio" if x["libre_desde_s"] is None else f"liberada en t = {x['libre_desde_s']:.0f} s"


def mostrar(cola, box):
    """Cuadro «ROTACION DE CAMAS» (Streamlit). `box` da el nombre de una cama (BOX-07)."""
    import streamlit as st
    with st.container(border=True):
        st.markdown("<p style='color:#A3ADBD; font-size:12px; font-weight:bold;'>ROTACION DE CAMAS</p>", unsafe_allow_html=True)
        if not cola:
            st.caption("No hay camas libres: no hay cama para sugerir.")
        else:
            st.markdown(f"<p style='font-size:11px; color:#A3ADBD; margin:0;'>PROXIMA CAMA SUGERIDA</p>"
                        f"<p style='font-size:22px; font-weight:600; color:#EEF1F5; margin:0 0 6px 0;'>{box(cola[0]['cama'])}</p>",
                        unsafe_allow_html=True)
            st.markdown("<br>".join(
                f"<span style='font-size:12px; color:#A3ADBD;'>{x['posicion']}. <b style='color:#EEF1F5;'>{box(x['cama'])}</b> · "
                f"{etiqueta_libre_desde(x)}</span>" for x in cola), unsafe_allow_html=True)
        st.caption("Se sugiere la cama que se desocupó primero, para que las camas roten. Es solo una sugerencia: se puede ingresar a "
                   "cualquier cama libre sin aviso, y la sugerencia sigue con la que quedó primera.")
