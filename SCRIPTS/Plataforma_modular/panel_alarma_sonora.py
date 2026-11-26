# -*- coding: utf-8 -*-
"""
panel_alarma_sonora.py — Piezas de interfaz de la alarma audible (Streamlit). La lógica y los sonidos están en alarma_sonora.py;
el estado y su auditoría, en persistencia.py. Se separó de Interfaz_uti_db.py para poder probarlo solo (test_alarma_sonora.py).
"""
import streamlit as st

import alarma_sonora as AS
import roles as RO

CLAVE_INTERRUPTOR = "sonora_interruptor"
CLAVE_REPRODUCTOR = "audio_alarma"          # contenedor oculto por CSS en Interfaz_uti_db.py (.st-key-audio_alarma)


def panel_configuracion(P, operador, corrida, t_s):
    """Cuadro «ALARMA AUDIBLE» del modo CONFIGURACION: interruptor (registra quién), prueba de sonido y último cambio."""
    puede = RO.puede(operador, "configurar_alarma_sonora")

    def _cambiar():
        P.cambiar_alarma_sonora(st.session_state[CLAVE_INTERRUPTOR], operador, corrida_id=corrida, t_s=t_s)

    with st.container(border=True):
        st.markdown("<p style='color:#A3ADBD; font-size:12px; font-weight:bold;'>ALARMA AUDIBLE</p>", unsafe_allow_html=True)
        activa = P.alarma_sonora_activa()
        st.session_state[CLAVE_INTERRUPTOR] = activa            # lo que se ve es siempre lo que quedó registrado
        c1, c2 = st.columns([2.4, 1], vertical_alignment="center")
        c1.toggle("ALARMA AUDIBLE ACTIVADA" if activa else "ALARMA AUDIBLE DESACTIVADA", key=CLAVE_INTERRUPTOR,
                  on_change=_cambiar, disabled=not puede,
                  help=None if puede else RO.mensaje_negado(operador, "configurar_alarma_sonora"))
        if c2.button("PROBAR SONIDO", use_container_width=True,
                     help="Reproduce una ráfaga de advertencia y una crítica para ajustar el volumen."):
            with st.container(key=CLAVE_REPRODUCTOR):
                st.audio(AS.onda_prueba(), format="audio/wav", autoplay=True)
        aud = P.auditoria()
        ult = aud[aud["accion"].isin([AS.ACCION_ACTIVAR, AS.ACCION_DESACTIVAR])].tail(1)
        if len(ult):
            u = ult.iloc[0]
            st.caption(f"Último cambio: {'activada' if u['accion'] == AS.ACCION_ACTIVAR else 'desactivada'} por {u['operador']} "
                       f"({u['rol']}) el {u['registrado']}.")
        else:
            st.caption("Sin cambios registrados: la alarma audible está desactivada.")
        st.caption("Suena un solo patrón mientras haya alguna alarma clínica sin reconocer: ráfaga de 5 pulsos agudos si es CRITICA, "
                   "de 3 pulsos más graves si es ADVERTENCIA. Las fallas técnicas no suenan. Reconocer la alarma la silencia. "
                   "Cada activación o desactivación queda en REGISTRO Y TRAZABILIDAD > AUDITORIA DE ACCIONES.")


def audio_monitoreo(P, pendientes):
    """Reproduce el sonido de mayor prioridad si la alarma audible está activa y hay alarmas clínicas sin reconocer.
    Devuelve (activa, nivel que suena o None). El contenedor existe siempre (oculto) para no mover el resto de la pantalla."""
    activa = P.alarma_sonora_activa()
    nivel = AS.nivel_sonoro(pendientes) if activa else None
    with st.container(key=CLAVE_REPRODUCTOR):
        if nivel:
            # Mismo WAV mientras no cambie la prioridad: el navegador no lo reinicia en cada actualización; se detiene al reconocer.
            st.audio(AS.onda_wav(nivel), format="audio/wav", loop=True, autoplay=True)
    return activa, nivel


def estado_en_monitoreo(activa, nivel):
    """Línea de estado bajo la cabecera de MONITOREO CLINICO."""
    if not activa:
        st.caption("ALARMA AUDIBLE DESACTIVADA (se activa en CONFIGURACION)")
    elif nivel:
        st.caption(f"ALARMA AUDIBLE ACTIVADA · SONANDO: alarma {nivel.lower()} sin reconocer")
    else:
        st.caption("ALARMA AUDIBLE ACTIVADA · en silencio")
