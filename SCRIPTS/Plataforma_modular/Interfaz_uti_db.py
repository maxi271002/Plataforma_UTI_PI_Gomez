#!/usr/bin/env python
# coding: utf-8
# ============================================================
# Interfaz_uti_db.py - Central de monitoreo UTI conectada a benchmark_uti.db
#
# Ejecutar (desde Anaconda Prompt):
#     cd "...\PROYECTO INTEGRADOR\SCRIPTS\Plataforma"
#     streamlit run Interfaz_uti_db.py
#
# Misma interfaz y roles que Interfaz_usuarios.py, pero:
#   - los datos salen de la base (solo lectura, vistas v_*) y avanzan con un reloj de simulación
#   - la vista micro muestra la señal real (ECG / ABP / pletismografía) del tramo y los indicadores clínicos
#     (NEWS2, qSOFA, SOFA y APACHE II parciales, índice de shock)
#   - hay un modo CONFIGURACION con los controles del reloj de simulación y un modo AYUDA con la explicación de lo que ofrece la plataforma
#   - las alarmas se registran en plataforma_uti.db, con reconocimiento por operador
#
# INTEGRACIÓN 22/10/2026 (Celeste) sobre la versión de Maxi del 20/10:
#   1. Motor de reglas v2 (reglas_basicas.py): umbrales de umbrales_validacion.csv, persistencia de 2 muestras,
#      prioridad de fallas técnicas, FR = 0 con SpO2 normal, PA no invasiva con vigencia de 60 min.
#   2. Calidad de dato en pantalla: un valor inválido nunca se muestra como número ('---' sin dato o sensor
#      desconectado, '-?-' fuera de rango). Las fallas técnicas van en cian con borde punteado (IEC 60601-1-8)
#      y no quedan tapadas por la alarma clínica: la tarjeta muestra las dos.
#   3. La lectura de FC solo usa valores válidos (antes leía SpO2 = 0 como «baja»).
#   4. Egreso por óbito con confirmación obligatoria.
#   5. AYUDA: la tabla de umbrales se arma desde la especificación (ya no hay umbrales fijos en el código).
#
# CAMBIOS 19/11/2026 (Maxi): en GESTION DE CAMAS (ADT) el cartel «protocolo de higiene 120 min» (sin fuente) se reemplazó por una sugerencia de
#   rotación de camas (rotacion_camas.py): se sugiere la que se desocupó primero; si se ingresa a otra no se advierte nada.
#   También: vuelve la alarma audible (alarma_sonora.py), ahora OPCIONAL: se activa o desactiva en el modo CONFIGURACION,
#   debajo del reloj, y cada cambio queda en la auditoría (quién, perfil, cuándo). Suena un solo patrón, el de mayor prioridad, mientras haya
#   una alarma clínica sin reconocer; las fallas técnicas no suenan. Por defecto está desactivada.
#
# CAMBIOS VISUALES 18/11/2026 (estilo de Plataforma_modular_visual pasado a esta carpeta): solo apariencia, ver estilo_visual.py. Paleta oscura grafito con
#   acento índigo (los grises anteriores se reemplazaron por sus equivalentes), tipografía IBM Plex Sans, pantalla de ingreso en dos
#   paneles, menú lateral y pestañas de vista con otro aspecto (mismos st.radio y claves). Colores y parpadeo de alarmas sin cambios.
#
# CAMBIOS 9/11/2026 (Maxi): criterios visuales de las alarmas según IEC 60601-1-8 (presentacion_alarmas.py): rojo solo para
#   el nivel crítico, amarillo para advertencia, cian para fallas técnicas; parpadeo (2 y 0,6 Hz) mientras la alarma no se reconoce;
#   PAM y onda arterial pasan a violeta y FR a blanco para liberar el rojo y el amarillo.
#   Alarma sonora eliminada (generaba sobrealarmado). Los controles del reloj de simulación salieron de la barra lateral y se
#   pasaron al modo CONFIGURACION; la guía queda en el modo AYUDA.
#
# CAMBIOS 25/10/2026 (Maxi):
#   1. ORIGEN DE LOS DATOS (barra lateral): BASE DE DATOS (lectura directa) o EMISORES VIRTUALES (emisores -> canal ->
#      receptor, enlace.py). Con emisores se reproducen las 15 camas de la base. Cambiar de origen reinicia la corrida y el reloj.
#
# VERSIÓN MODULAR (noviembre 2026): los emisores salieron de la interfaz. La central (reloj + emisores + canal + receptor) vive en
#   servicio_central.py y se crea UNA sola vez por proceso (st.cache_resource): recargar la página, abrir otra pestaña o interactuar
#   con la pantalla ya no reconstruye emisores ni receptor, solo lee su estado. La única fuente de datos es la base de referencia;
#   los emisores sintéticos y las fallas de transmisión de demostración quedaron fuera de esta versión.
#   2. INDICADORES DE GESTIÓN: bloque «Calidad de datos del enlace» (eventos del receptor) cuando el origen son emisores.
#   0. HORA SIMULADA: arranca en la hora real del equipo en que se ejecuta la plataforma (al abrir la sesión, al REINICIAR o
#      al cambiar de origen) y avanza con el reloj de simulación (t = 0 es la hora de inicio).
#   3. INDICADORES DE GESTIÓN en pestañas: panel general (ocupación, alarmas, gravedad, calidad
#      del enlace, RR.HH.) y trazabilidad de equipamiento (traslados, mapa de activos y hoja de vida).
# ============================================================

import html
import json
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analisis_fc as AF        # noqa: E402
import datos_db as ddb          # noqa: E402
import servicio_central as SV  # noqa: E402
import seguimiento as SG       # noqa: E402
import persistencia as pers     # noqa: E402
import presentacion_alarmas as PA  # noqa: E402
import alarma_sonora as AS      # noqa: E402
import panel_alarma_sonora as PAS  # noqa: E402
import rotacion_camas as ROT    # noqa: E402
import fichas_kpi as FK
import registro as RG       # noqa: E402
import reglas_basicas as reglas  # noqa: E402
import reloj as rl              # noqa: E402
import roles as RO              # noqa: E402
import scores_clinicos as SC    # noqa: E402
import senales                  # noqa: E402
import estilo_visual as EV       # noqa: E402  (solo apariencia: paleta, navegación e ingreso)

# ==============================================================================
# CONFIGURACIÓN Y ESTILOS CLÍNICOS
# ==============================================================================
st.set_page_config(layout="wide", page_title="Sistema Central UTI", initial_sidebar_state="expanded")

st.markdown("""
<style>
    /* Fondo oscuro desde el primer instante (evita el destello al cargar) */
    html, body, .stApp, [data-testid="stAppViewContainer"], [data-testid="stHeader"], [data-testid="stSidebar"],
    [data-testid="stMain"], .main { background-color: #11151C !important; }
    [data-testid="stSidebar"] { background-color: #0C0F14 !important; }
    /* Streamlit atenúa lo "viejo" en cada recarga: se desactiva para que no parpadee */
    [data-stale="true"], .stale-element, .element-container, .stElementContainer, .stPlotlyChart, .stDataFrame {
        opacity: 1 !important; transition: none !important; }
    [data-testid="stStatusWidget"] { visibility: hidden; }
    * { animation-duration: 0s !important; }
    .stApp { background-color: #11151C; color: #EEF1F5; font-family: 'Segoe UI', sans-serif; }
    .stTabs [data-baseweb="tab-list"] { background-color: #1A202B; border-bottom: 1px solid #2A3342; }
    .stTabs [data-baseweb="tab"] { background-color: #151A23; padding: 10px 20px; border: 1px solid #2A3342; border-bottom: none; }
    .stTabs [aria-selected="true"] { background-color: #2A3342 !important; border-top: 3px solid #3498DB !important; }
    .stTabs [data-baseweb="tab-list"] button p { font-size: 12px !important; font-weight: 600 !important; color: #A3ADBD; letter-spacing: 1px; }
    .stTabs [aria-selected="true"] button p { color: #FFF !important; }
    .metric-box { background-color: #1A202B; border-left: 3px solid; padding: 12px; border-radius: 2px; }
    .lcd-val { font-family: 'Consolas', monospace; font-size: 26px; font-weight: bold; margin: 0; }
    .lcd-lbl { font-size: 10px; color: #A3ADBD; text-transform: uppercase; letter-spacing: 1px; margin: 0; }
    .lcd-text { font-family: 'Consolas', monospace; font-weight: bold; }
    /* Sin el menú Deploy de Streamlit (no es parte de la central) */
    [data-testid="stToolbar"], [data-testid="stAppDeployButton"], .stDeployButton, #MainMenu { display: none !important; }
</style>
""", unsafe_allow_html=True)
# Parpadeo de las alarmas (IEC 60601-1-8): ver presentacion_alarmas.py
st.markdown(f"<style>{PA.css_parpadeo()}\n.st-key-audio_alarma {{ display: none; }}</style>", unsafe_allow_html=True)   # el reproductor de la alarma audible no se ve
# Tema visual (paleta, tipografía, menú lateral y pestañas): ver estilo_visual.py. Solo apariencia.
st.markdown(f"<style>{EV.css_tema()}</style>", unsafe_allow_html=True)

# [integración] Las fallas técnicas (REQUIERE REVISION) pasan de violeta a cian (IEC 60601-1-8) y se distinguen por la forma.
COLOR_TECNICO = PA.CIAN
COLOR_ESTADO = PA.COLOR_ESTADO       # rojo = crítica, amarillo = advertencia, cian = falla técnica (IEC 60601-1-8)
ETIQUETA_ESTADO = {"CRITICA": "CRITICA", "ADVERTENCIA": "ADVERTENCIA", "REQUIERE REVISION": "REQUIERE REVISION",
                   "ESTABLE": "PARAMETROS EN RANGO"}


# ==============================================================================
# RECURSOS COMPARTIDOS (se cargan una sola vez)
# ==============================================================================
@st.cache_resource
def abrir_base():
    return ddb.BaseUTI()


@st.cache_resource
def abrir_persistencia():
    return pers.Persistencia()


@st.cache_resource
def abrir_registro():
    """Registro y trazabilidad (bitácora, auditoría, calidad de datos): uno por proceso, sobre plataforma_uti.db."""
    return RG.Registro(abrir_persistencia())


@st.cache_resource
def abrir_central():
    """La central (reloj, emisores, canal y receptor): una por proceso, compartida por todas las sesiones. Vuelca en el registro
    los eventos técnicos y de calidad de datos que detecta el receptor."""
    return SV.Central(abrir_base(), registro=abrir_registro())


@st.cache_resource
def abrir_ritmo():
    return senales.RitmoCache()


try:
    base_real = abrir_base()
    base = base_real          # se reemplaza más abajo por el receptor si el origen son emisores virtuales
except Exception as error:   # base inexistente o ilegible
    st.error(f"No se pudo abrir la base de datos.\n\n{error}")
    st.stop()
P = abrir_persistencia()
REG = abrir_registro()
RITMO = abrir_ritmo()
CENTRAL = abrir_central()

# ==============================================================================
# AUTENTICACIÓN
# ==============================================================================
if "autenticado" not in st.session_state:
    st.session_state.autenticado = False

if not st.session_state.autenticado:
    col_panel, col_form = st.columns([1.15, 1], gap="large")
    with col_panel:
        st.markdown(EV.panel_ingreso_html(), unsafe_allow_html=True)
    with col_form:
        st.markdown(EV.encabezado_ingreso_html(), unsafe_allow_html=True)
        with st.form("login_form"):
            profesional_sel = st.selectbox("SELECCIONE OPERADOR", list(RO.OPERADORES))
            clave = st.text_input("CLAVE DE ACCESO", type="password")
            if st.form_submit_button("INGRESAR AL SISTEMA", use_container_width=True):
                if clave == "123":
                    st.session_state.autenticado = True
                    st.session_state.profesional_activo = profesional_sel
                    P.auditar("SESION_INICIO", profesional_sel, t_s=CENTRAL.reloj.t_s, detalle="ingreso al sistema")
                    st.rerun()
                else:
                    st.error("CREDENCIAL INVALIDA")
    st.stop()

operador = st.session_state.profesional_activo
# Permisos por perfil: ver roles.py (matriz completa en AYUDA, sección 7). Un operador fuera de la lista no tiene permisos de escritura.
es_jefatura = RO.puede(operador, "editar_dotacion")
es_bioingenieria = RO.puede(operador, "mover_equipo")
puede_ack = RO.puede(operador, "reconocer_alarma")
puede_ingreso = RO.puede(operador, "ordenar_ingreso")
puede_egreso = RO.puede(operador, "ordenar_egreso")
puede_reiniciar = RO.puede(operador, "reiniciar_corrida")
ve_dotacion = RO.puede(operador, "ver_dotacion")

# ==============================================================================
# ORIGEN DE LOS DATOS: BASE DE DATOS o EMISORES VIRTUALES
# ==============================================================================
# Los bloques de la barra lateral se reservan ahora, en el orden en que se ven (cabecera, paciente en foco, origen),
# y se completan más abajo; así el origen se resuelve antes de armar el resto de la pantalla.
# Los controles del reloj de simulación no están en la barra lateral: viven en el modo CONFIGURACION.
_sb_cab = st.sidebar.container()
_sb_foco = st.sidebar.container()   # paciente en foco: arriba del selector de origen de datos
_sb_origen = st.sidebar.container()
_sb_sesion = st.sidebar.container()   # [visual] sesión activa y cierre, al pie de la barra lateral (como en la maqueta)

ORIGEN_BASE, ORIGEN_EMISORES = "BASE DE DATOS", "EMISORES VIRTUALES"
with _sb_origen:
    st.markdown("---")
    st.markdown("<p style='color:#A3ADBD; font-size:10px; font-weight:bold;'>ORIGEN DE LOS DATOS</p>", unsafe_allow_html=True)
    origen = st.radio("Origen de los datos", [ORIGEN_BASE, ORIGEN_EMISORES], key="origen_datos", label_visibility="collapsed")
    seguimiento = False
    if origen == ORIGEN_EMISORES:
        seguimiento = st.checkbox("Seguimiento por segundo del monitor", value=True, key="seguimiento_1s")

config_fuente = (origen, seguimiento)
fuente_previa = st.session_state.get("fuente_activa")
cambio_fuente = fuente_previa is not None and fuente_previa != config_fuente
if fuente_previa != config_fuente:
    SC._CACHE.clear()                       # el caché de indicadores es por objeto de datos
    if origen == ORIGEN_EMISORES:
        with st.spinner("Armando emisores, canal y receptor..."):
            CENTRAL.activar_emisores(seguimiento_s=1.0 if seguimiento else None)   # no hace nada si ya están armados así
    st.session_state.fuente_activa = config_fuente
enlace = CENTRAL.enlace if origen == ORIGEN_EMISORES else None      # cada sesión elige qué mira; la central es una sola
base = enlace.receptor if enlace is not None else base_real
with _sb_origen:
    st.caption(enlace.descripcion() if enlace is not None else f"Lectura directa de {base_real.ruta.name} (solo lectura)")


def hace_txt(seg):
    """'hace 5 min', 'hace 2 h 05 min' (para el estado de los dispositivos y el laboratorio)."""
    m = int(round(float(seg) / 60.0))
    return "hace menos de 1 min" if m < 1 else (f"hace {m} min" if m < 60 else f"hace {m // 60} h {m % 60:02d} min")


ESTADO_DISP_COLOR = {"EN LINEA": "#2ECC71", "POR EVENTO": "#3498DB", "DE BAJA": "#A3ADBD", "SIN FLUJO AUN": "#A3ADBD",
                     "SIN COMUNICACION": "#17A2B8"}
ESTADO_DISP_TEXTO = {"EN LINEA": "EN LÍNEA", "POR EVENTO": "POR EVENTO", "DE BAJA": "DE BAJA", "SIN FLUJO AUN": "SIN FLUJO AÚN",
                     "SIN COMUNICACION": "SIN COMUNICACIÓN"}


def chips_dispositivos(est):
    """Una fila de etiquetas, una por dispositivo de la cama. Informativa: lo que es falla se avisa en las alarmas técnicas."""
    out = []
    for r in est.itertuples():
        extra = ""
        if r.estado == "POR EVENTO":
            extra = " · " + (hace_txt(r.ultimo_paquete_hace_s) if r.ultimo_paquete_hace_s is not None else "sin paquetes")
        elif r.estado == "SIN COMUNICACION":
            extra = " · " + hace_txt(r.ultimo_paquete_hace_s)
        if r.paquetes_faltantes:
            extra += f" · faltan {int(r.paquetes_faltantes)} paq."
        out.append(f"<span style='border:1px solid {ESTADO_DISP_COLOR[r.estado]}; color:{ESTADO_DISP_COLOR[r.estado]}; "
                   f"padding:1px 6px; border-radius:2px; margin-right:6px; font-size:10px; white-space:nowrap;'>"
                   f"{html.escape(r.dispositivo)} {ESTADO_DISP_TEXTO[r.estado]}{html.escape(extra)}</span>")
    return "".join(out)

# ==============================================================================
# SIMULACIÓN: corrida y reloj (uno por sesión de navegador)
# ==============================================================================
if "corrida_id" not in st.session_state:
    st.session_state.corrida_id = P.nueva_corrida(operador, t_s=CENTRAL.reloj.t_s)
    st.session_state.reloj = CENTRAL.reloj          # reloj de la central: compartido por todas las sesiones
    st.session_state.hora_inicio_real = datetime.now().replace(microsecond=0)
corrida = st.session_state.corrida_id
reloj = st.session_state.reloj
if cambio_fuente:                           # otro origen = otra corrida, desde el segundo 0
    P.cerrar_todas(corrida, reloj.t_s)
    st.session_state.corrida_id = P.nueva_corrida(operador, t_s=reloj.t_s)
    corrida = st.session_state.corrida_id
    reloj.reiniciar()
    st.session_state.hora_inicio_real = datetime.now().replace(microsecond=0)
if enlace is not None:
    CENTRAL.sincronizar()           # lleva los emisores al instante del reloj (no suma tiempo)

BASE_CAMAS = {int(r.cama_id): (None if pd.isna(r.estadia_actual) else int(r.estadia_actual))
              for r in base.camas.itertuples()}


def ocupacion_actual():
    return P.ocupacion(corrida, BASE_CAMAS)


# ==============================================================================
# FORMATO
# ==============================================================================
def box(cama_id):
    return f"BOX-{int(cama_id):02d}"


# Nombres de columnas de las tablas del modo REGISTRO Y TRAZABILIDAD (en pantalla y en los CSV que se descargan)
RENOMBRE_REGISTRO = {
    "t_s": "t (s)", "hora_simulada": "Hora simulada", "categoria": "Categoría", "nivel": "Nivel", "cama": "Cama", "cama_id": "Cama",
    "evento": "Evento", "detalle": "Detalle", "operador": "Operador", "hora_real": "Hora real del registro", "evento_id": "Alarma #",
    "regla": "Regla", "estado": "Estado", "activada_s": "Activada", "reconocida_s": "Reconocida", "cerrada_s": "Cerrada",
    "reconocida_por": "Reconocida por", "hasta_reconocer_min": "Hasta reconocer (min)", "activa_min": "Activa (min)",
    "alarmas": "Alarmas", "criticas": "Críticas", "reconocidas": "Reconocidas", "reconocidas_%": "Reconocidas (%)",
    "mediana_hasta_reconocer_min": "Mediana hasta reconocer (min)", "mediana_duracion_min": "Mediana de duración (min)",
    "activas": "Activas", "id": "#", "registrado": "Hora real", "rol": "Rol", "accion": "Acción", "huella": "Huella",
    "variable": "Variable", "valor": "Valor", "unidad": "Unidad", "medido": "Medido", "fuente": "Fuente", "dispositivo": "Dispositivo",
    "secuencia": "Secuencia", "emitido_s": "Emitido (s)", "recibido_s": "Recibido (s)", "demora_s": "Demora (s)", "origen": "Origen",
    "calidad": "Calidad", "tipo": "Tipo", "modo": "Modo", "ultimo_paquete_hace_s": "Último paquete hace (s)",
    "paquetes_recibidos": "Paquetes recibidos", "paquetes_faltantes": "Paquetes faltantes", "latencia_media_s": "Latencia media (s)",
}


def num(x, dec=0):
    return "—" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:.{dec}f}"


def hace(segundos):
    if segundos is None:
        return ""
    m = segundos / 60.0
    if m < 1.5:
        return ""
    return f"hace {m:.0f} min" if m < 120 else f"hace {m / 60:.1f} h"


# Reglas v2: los umbrales de alarma salen de umbrales_validacion.csv (los lee reglas_basicas.py).
# UMBRALES_FIJOS queda solo por compatibilidad: reglas_basicas.evaluar() ya no lo usa.
VISTA_GENERAL = "VISION GENERAL DE LA UNIDAD"
VISTA_MICRO = "ANALISIS DETALLADO (VISTA MICRO)"
VISTA_TABLERO = "TABLERO DE GRAVEDAD (INDICADORES CLINICOS)"
VENTANA_TEND_S = 3600.0   # ventana de la flecha de tendencia de FC en las tarjetas
UMBRALES_FIJOS = {"fc_max": 120, "pam_min": 65, "spo2_min": 92, "fr_max": 25, "pas_min": 90}


def umbrales_actuales():
    return UMBRALES_FIJOS


def mostrar(x, estado, dec=0):
    """[integración] Número si el valor es utilizable; símbolo si no lo es."""
    if estado in (reglas.FALTANTE, reglas.DESCONECTADO):
        return "---"
    if estado == reglas.NO_FISIOLOGICO:
        return "-?-"
    return num(x, dec)


def etiqueta_tecnica(alarmas_tec):
    """[integración] Etiqueta de falla técnica: fondo cian, texto negro; lista completa al pasar el mouse."""
    if not alarmas_tec:
        return ""
    textos = [html.escape(a["mensaje"].replace("[REVISAR] ", "")) for a in alarmas_tec]
    extra = f" (+{len(textos) - 1} más)" if len(textos) > 1 else ""
    return (f"<div title='{' | '.join(textos)}' style='background-color:{COLOR_TECNICO}; color:#000; padding:2px 4px; "
            f"margin-top:3px; border-radius:2px; text-align:center; cursor:help;'>{textos[0]}{extra}</div>")


def valor_html(etiqueta, texto, color, dato=None, sufijo=""):
    """Un valor LCD. Si el dato no está vigente se atenúa y se indica su antigüedad."""
    viejo = dato is not None and not dato.vigente and texto not in ("---", "-?-")
    c = "#6F7A8E" if viejo else color
    pie = f"<br><span style='font-size:8px;color:#A3ADBD;'>{hace(dato.antiguedad_s)}</span>" if viejo else ""
    return (f"<div><span style='color:{c};font-size:9px;'>{etiqueta}{sufijo}</span><br>"
            f"<span class='lcd-text' style='color:{c};font-size:16px;'>{texto}</span>{pie}</div>")


def evaluar_cama(estadia_id, t_s, registrar=True, cama_id=None):
    snap = base.snapshot(estadia_id, t_s)
    alarmas = reglas.evaluar(snap, umbrales_actuales(), base)
    if registrar and cama_id is not None:
        P.sincronizar_alarmas(corrida, cama_id, t_s, alarmas)
    return snap, alarmas, reglas.estado_cama(alarmas)


# ==============================================================================
# BARRA LATERAL
# ==============================================================================
_sb_cab.markdown(EV.titulo_lateral_html(), unsafe_allow_html=True)
_sb_sesion.markdown("---")
_sb_sesion.markdown("<p style='color:#A3ADBD; font-size:10px; font-weight:bold;'>SESION ACTIVA</p>", unsafe_allow_html=True)
_sb_sesion.info(operador)
if _sb_sesion.button("CERRAR SESION OPERATIVA", use_container_width=True):
    P.cerrar_todas(corrida, reloj.t_s)
    P.auditar("SESION_FIN", operador, corrida_id=corrida, t_s=reloj.t_s, detalle="cierre de la sesión operativa")
    for clave in ("autenticado", "profesional_activo", "corrida_id", "reloj", "hora_inicio_real"):
        st.session_state.pop(clave, None)
    st.rerun()

_sb_cab.markdown("---")
MODO_REGISTRO, MODO_CONFIG, MODO_AYUDA = "REGISTRO Y TRAZABILIDAD", "CONFIGURACION", "AYUDA"
# [visual] Nombre que se MUESTRA para cada modo. El valor interno no cambia (lo usan la lógica y las pruebas).
NOMBRE_MODO = {"INDICADORES DE GESTION": "GESTION DE LA UNIDAD"}
modo_vista = _sb_cab.radio("MODO DE OPERACION", ["MONITOREO CLINICO", "GESTION DE CAMAS (ADT)", "INDICADORES DE GESTION",
                                                    MODO_REGISTRO, MODO_CONFIG, MODO_AYUDA],
                           format_func=lambda m: NOMBRE_MODO.get(m, m))


ocup = ocupacion_actual()
camas_ocupadas = [c for c, e in ocup.items() if e is not None]
camas_libres = [c for c, e in ocup.items() if e is None]

# ==============================================================================
# MODO: GESTIÓN DE CAMAS (ADT)
# ==============================================================================
if modo_vista == "GESTION DE CAMAS (ADT)":
    st.markdown("<h3 style='color: #FFF; font-weight: 300;'>GESTION DE INGRESOS, EGRESOS Y TRASLADOS (ADT)</h3>", unsafe_allow_html=True)
    ordenes = P.ordenes_adt(corrida)
    cola_rot = ROT.cola_desde_tabla(BASE_CAMAS, ordenes)         # camas libres en orden de rotación (la que se desocupó primero, primera)
    cama_sugerida = ROT.sugerida(cola_rot)
    col_adm, col_estado = st.columns([1.5, 1])
    with col_adm:
        st.markdown("<p style='color:#A3ADBD; font-size:12px; font-weight:bold;'>MODIFICACION DE ESTADO DEL PACIENTE</p>", unsafe_allow_html=True)
        accion = st.radio("TIPO DE ORDEN HIS", ["INGRESAR PACIENTE", "LIBERAR CAMA (ALTA/OBITO)"], horizontal=True)
        st.markdown("<hr style='border-color: #2A3342; margin-top: 5px; margin-bottom: 15px;'>", unsafe_allow_html=True)

        if accion == "INGRESAR PACIENTE":
            sin_cama = [e for e in base.ids_estadias() if e not in ocup.values()]
            if not puede_ingreso:
                st.warning(RO.mensaje_negado(operador, "ordenar_ingreso"))
            elif not camas_libres:
                st.error("ALERTA DE CAPACIDAD: La Unidad se encuentra con 100% de ocupación.")
            elif not sin_cama:
                st.info("No hay pacientes del banco de pruebas pendientes de ingreso. Libere una cama primero.")
            else:
                with st.form("form_ingreso"):
                    cama_sel = st.selectbox("Seleccionar Box Disponible", ROT.ordenar_libres(camas_libres, cola_rot),
                                            format_func=lambda c: box(c) + (" · sugerida por rotación" if c == cama_sugerida else ""))
                    est_sel = st.selectbox("Paciente del banco de pruebas", sin_cama,
                                           format_func=lambda e: f"Paciente {base.ficha(e)['subject_id']} | {base.descripcion(e)}")
                    if st.form_submit_button("EJECUTAR INGRESO"):
                        P.registrar_orden_adt(corrida, reloj.t_s, cama_sel, est_sel, operador, "ingreso")
                        st.success(f"ORDEN EJECUTADA: ingreso registrado en {box(cama_sel)}.")
                        time.sleep(1)
                        st.rerun()
        else:
            if not puede_egreso:
                st.warning(RO.mensaje_negado(operador, "ordenar_egreso"))
            elif not camas_ocupadas:
                st.info("La Unidad se encuentra actualmente sin pacientes activos.")
            else:
                # [integración] Sin st.form: la casilla de confirmación aparece apenas se elige Óbito.
                # El contador en las claves reinicia los campos después de cada egreso.
                n_eg = st.session_state.setdefault("contador_egresos", 0)
                with st.container(border=True):
                    cama_sel = st.selectbox("Seleccionar Box Ocupado", camas_ocupadas, format_func=box, key=f"eg_cama_{n_eg}")
                    motivo = st.selectbox("Motivo", ["Alta", "Óbito", "Traslado"], key=f"eg_motivo_{n_eg}")
                    confirma_obito = False
                    if motivo == "Óbito":
                        confirma_obito = st.checkbox("Confirmo que el egreso es por ÓBITO", key=f"eg_confirma_{n_eg}")
                    if st.button("EJECUTAR ALTA / EGRESO", key=f"eg_boton_{n_eg}"):
                        # Un óbito mal cargado distorsiona la mortalidad: exige confirmación explícita
                        if motivo == "Óbito" and not confirma_obito:
                            st.error("Para registrar un ÓBITO debe tildar la casilla de confirmación. No se realizó ningún cambio.")
                        else:
                            P.registrar_orden_adt(corrida, reloj.t_s, cama_sel, None, operador, motivo.lower())
                            st.session_state.contador_egresos = n_eg + 1
                            st.success(f"ORDEN EJECUTADA: {box(cama_sel)} liberada correctamente ({motivo}).")
                            time.sleep(1)
                            st.rerun()
        if not ordenes.empty:
            st.markdown("<p style='color:#A3ADBD; font-size:12px; font-weight:bold; margin-top:20px;'>ORDENES DE LA SIMULACION</p>", unsafe_allow_html=True)
            st.dataframe(ordenes, use_container_width=True, hide_index=True)
    with col_estado:
        st.markdown("<p style='color:#A3ADBD; font-size:12px; font-weight:bold;'>ESTADO ACTUAL DE OCUPACION</p>", unsafe_allow_html=True)
        st.metric("CAMAS DISPONIBLES", f"{len(camas_libres)} / {base.total_camas}")
        ROT.mostrar(cola_rot, box)      # sugerencia de rotación (reemplaza al cartel del protocolo de higiene de 120 min)

# ==============================================================================
# MODO: INDICADORES DE GESTIÓN
# ==============================================================================
elif modo_vista == "INDICADORES DE GESTION":
    st.markdown("<h3 style='color: #FFF; font-weight: 300;'>PANEL GERENCIAL DE UNIDAD</h3>", unsafe_allow_html=True)
    tab_ind, tab_eq, tab_hist, tab_fic = st.tabs(["PANEL GENERAL", "TRAZABILIDAD DE EQUIPAMIENTO",
                                                   "INDICADORES HISTÓRICOS (MIMIC-III DEMO)", "FICHAS TÉCNICAS"])
    with tab_ind:
        datos_rrhh = P.dotacion()
        t_actual = reloj.t_s
        dias = [base.dias_estancia(e, t_actual) for e in ocup.values() if e is not None]
        dias = [d for d in dias if d is not None]
        eventos = P.eventos(corrida)
        activas = int(eventos["t_fin_s"].isna().sum()) if not eventos.empty else 0

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("OCUPACION", f"{len(camas_ocupadas)} / {base.total_camas}", f"{100 * len(camas_ocupadas) / base.total_camas:.0f}%")
        c2.metric("ESTANCIA HASTA AHORA (PROMEDIO)", f"{np.mean(dias):.1f} días" if dias else "—")
        c3.metric("ALARMAS ACTIVAS", activas)
        c4.metric("ALARMAS REGISTRADAS", len(eventos))
        sc_unidad = [SC.calcular(base, e, t_actual) for e in ocup.values() if e is not None]
        news_u = [r["news2"]["valor"] for r in sc_unidad if r["news2"]["valor"] is not None]
        sofa_u = [r["sofa"]["valor"] for r in sc_unidad if r["sofa"]["valor"] is not None]
        g1, g2, g3, g4 = st.columns(4)
        g1.metric("CAMAS CON NEWS2 ≥ 5", sum(1 for n in news_u if n >= 5))
        g2.metric("NEWS2 PROMEDIO", f"{np.mean(news_u):.1f}" if news_u else "—")
        g3.metric("CAMAS CON qSOFA POSITIVO", sum(1 for r in sc_unidad if (r["qsofa"]["valor"] or 0) >= 2))
        g4.metric("SOFA PARCIAL PROMEDIO (≥)", f"{np.mean(sofa_u):.1f}" if sofa_u else "—")
        st.markdown("<hr style='border-color: #2A3342;'>", unsafe_allow_html=True)

        st.markdown("<p style='color:#A3ADBD; font-size:12px; font-weight:bold;'>ALARMAS DE LA SIMULACION</p>", unsafe_allow_html=True)
        if eventos.empty:
            st.caption("Aún no hay alarmas registradas.")
        else:
            resumen = eventos.groupby(["nivel"]).size().rename("cantidad").reset_index()
            por_cama = eventos.groupby("cama_id").size().rename("alarmas").reset_index()
            reconocidos = eventos.dropna(subset=["t_reconocido_s"])
            ca, cb, cc = st.columns(3)
            ca.dataframe(resumen, hide_index=True, use_container_width=True)
            cb.dataframe(por_cama, hide_index=True, use_container_width=True)
            cc.metric("TIEMPO MEDIO HASTA RECONOCER", f"{(reconocidos['t_reconocido_s'] - reconocidos['t_inicio_s']).mean():.0f} s"
                      if not reconocidos.empty else "—")
            st.markdown("<hr style='border-color: #2A3342;'>", unsafe_allow_html=True)

        if enlace is not None:
            st.markdown("<p style='color:#A3ADBD; font-size:12px; font-weight:bold;'>CALIDAD DE DATOS DEL ENLACE (EMISORES → RECEPTOR)</p>", unsafe_allow_html=True)
            res_enlace = enlace.resumen()
            q1, q2, q3, q4 = st.columns(4)
            q1.metric("PAQUETES RECIBIDOS", res_enlace["paquetes_recibidos"])
            q2.metric("MEDIDAS ACEPTADAS", res_enlace["medidas_aceptadas"])
            q3.metric("MEDIDAS RECHAZADAS", res_enlace["medidas_rechazadas"])
            q4.metric("EVENTOS DE CALIDAD", res_enlace["eventos_de_calidad"])
            est_all = base.estado_dispositivos(t_actual)
            if not est_all.empty:
                d1, d2, d3, d4, d5 = st.columns(5)
                d1.metric("DISPOSITIVOS", len(est_all))
                d2.metric("EN LÍNEA (PERIÓDICOS)", int((est_all["estado"] == "EN LINEA").sum()))
                d3.metric("SIN COMUNICACIÓN", int((est_all["estado"] == "SIN COMUNICACION").sum()))
                d4.metric("DE BAJA", int((est_all["estado"] == "DE BAJA").sum()))
                d5.metric("PAQUETES FALTANTES", int(est_all["paquetes_faltantes"].sum()))
                with st.expander("Estado, integridad y latencia por dispositivo", expanded=False):
                    vista_est = est_all.assign(estado=est_all["estado"].map(ESTADO_DISP_TEXTO),
                                               ultimo_paquete=est_all["ultimo_paquete_hace_s"].map(lambda x: "—" if pd.isna(x) else hace_txt(x)),
                                               latencia_media=est_all["latencia_media_s"].map(lambda x: "—" if pd.isna(x) else f"{x:.0f} s"))
                    st.dataframe(vista_est[["cama", "dispositivo", "tipo", "modo", "estado", "ultimo_paquete", "paquetes_recibidos",
                                            "paquetes_faltantes", "latencia_media"]], hide_index=True, use_container_width=True,
                                 height=min(60 + 36 * len(vista_est), 420))
            ev_cal = base.tabla_eventos()
            if ev_cal.empty:
                st.caption("El receptor no registró eventos de calidad hasta el instante simulado.")
            else:
                por_tipo = ev_cal.groupby(["tipo", "cama"]).size().rename("cantidad").reset_index().sort_values(["tipo", "cama"])
                cq1, cq2 = st.columns([1, 1.4])
                cq1.dataframe(por_tipo, hide_index=True, use_container_width=True, height=min(60 + 36 * len(por_tipo), 360))
                cq2.dataframe(ev_cal[ev_cal["tipo"] != "rechazo_rango"].drop(columns=["abierto_al_final"], errors="ignore").tail(40),
                              hide_index=True, use_container_width=True, height=360)
            st.markdown("<hr style='border-color: #2A3342;'>", unsafe_allow_html=True)

        if ve_dotacion:
            st.markdown("<hr style='border-color: #2A3342;'>", unsafe_allow_html=True)
            _titulo_rrhh = "RECURSOS HUMANOS Y PERSONAL" + ("" if es_jefatura else " (SOLO LECTURA)")
            st.markdown(f"<p style='color:#A3ADBD; font-size:12px; font-weight:bold;'>{_titulo_rrhh}</p>", unsafe_allow_html=True)
            col_form, col_log = st.columns(2) if es_jefatura else (None, st.container())
            if es_jefatura:
                with col_form:
                    st.markdown("<p style='color:#A3ADBD; font-size:12px; font-weight:bold;'>ACTUALIZAR PARAMETROS DE DOTACION</p>", unsafe_allow_html=True)
                    with st.form("form_rrhh"):
                        enf = st.number_input("Enfermeros de Turno", value=int(datos_rrhh["enfermeros"]), min_value=1, max_value=20)
                        med = st.number_input("Médicos Intensivistas", value=int(datos_rrhh["medicos"]), min_value=1, max_value=10)
                        kin = st.number_input("Kinesiólogos", value=int(datos_rrhh["kinesiologos"]), min_value=0, max_value=10)
                        hs = st.number_input("Horas Promedio del Turno", value=float(datos_rrhh["horas_turno"]), format="%.1f")
                        if st.form_submit_button("ACTUALIZAR BASE DE DATOS RRHH"):
                            P.guardar_dotacion(enf, med, kin, hs, operador, corrida, reloj.t_s)
                            st.success("SISTEMA ACTUALIZADO")
                            time.sleep(1)
                            st.rerun()
            with col_log:
                st.markdown("<p style='color:#A3ADBD; font-size:12px; font-weight:bold;'>ESTADO ACTUAL RRHH</p>", unsafe_allow_html=True)

                def _maximo_pacientes(ref, defecto):
                    """'1:2' -> 2.0 pacientes como máximo por profesional."""
                    try:
                        return float(ref.split(":")[1]) / float(ref.split(":")[0])
                    except Exception:
                        return defecto

                ratio_ref = base.parametros.get("ratio_enfermero_paciente", "1:2")
                ratio_ref_med = base.parametros.get("ratio_medico_paciente", "1:7")
                maximo = _maximo_pacientes(ratio_ref, 2.0)
                maximo_med = _maximo_pacientes(ratio_ref_med, 7.0)
                pac = len(camas_ocupadas)
                ratio_enf = pac / datos_rrhh["enfermeros"] if datos_rrhh["enfermeros"] > 0 else 0
                ratio_med = pac / datos_rrhh["medicos"] if datos_rrhh["medicos"] > 0 else 0
                st.code(f"""[ DOTACION DECLARADA ]
    Enfermeros : {datos_rrhh['enfermeros']} (Ratio 1:{ratio_enf:.1f})
    Médicos    : {datos_rrhh['medicos']} (Ratio 1:{ratio_med:.1f})
    Kinesio.   : {datos_rrhh['kinesiologos']}
    Turno (hs) : {datos_rrhh['horas_turno']}

    [ COMPLIANCE NORMATIVO ]
    Ratio Enfermería : {'OPTIMO' if ratio_enf <= maximo else 'SOBRECARGA DETECTADA'} (referencia {ratio_ref})
    Ratio Médico     : {'OPTIMO' if ratio_med <= maximo_med else 'SOBRECARGA DETECTADA'} (referencia {ratio_ref_med})""", language="yaml")

    with tab_eq:
        inv = P.equipos()
        col_act1, col_act2 = st.columns([1.5, 1])
        with col_act1:
            st.markdown("<p style='color:#A3ADBD; font-size:12px; font-weight:bold;'>TRASLADO DE EQUIPAMIENTO</p>", unsafe_allow_html=True)
            if es_bioingenieria:
                with st.form("form_activos"):
                    eq_id = st.selectbox("Seleccionar ID del Equipo", inv["equipo_id"].tolist())
                    nueva_ub = st.selectbox("Destino del Traslado", ["DEPOSITO", "BIOINGENIERIA"] + [box(i) for i in range(1, base.total_camas + 1)])
                    obs = st.text_input("Observación / Motivo (Obligatorio si salida a Depósito/Bioingeniería)")
                    if st.form_submit_button("REGISTRAR MOVIMIENTO"):
                        if nueva_ub in ["DEPOSITO", "BIOINGENIERIA"] and not obs:
                            st.error("ERROR: Debe ingresar el motivo.")
                        else:
                            P.mover_equipo(eq_id, nueva_ub, obs, operador, corrida, reloj.t_s)
                            st.success(f"MOVIMIENTO REGISTRADO: {eq_id} trasladado.")
                            time.sleep(1)
                            st.rerun()
            else:
                st.warning("ACCESO RESTRINGIDO: Solo Bioingeniería, Soporte o Jefatura pueden registrar movimientos de equipamiento.")
        with col_act2:
            st.markdown("<p style='color:#A3ADBD; font-size:12px; font-weight:bold;'>MAPA DE ACTIVOS POR UBICACION</p>", unsafe_allow_html=True)
            filtro = st.selectbox("Filtrar inventario por:", ["DEPOSITO", "BIOINGENIERIA"] + [box(i) for i in range(1, base.total_camas + 1)])
            filtrados = inv[inv["ubicacion"] == filtro]
            if filtrados.empty:
                st.info(f"No hay equipos en {filtro}.")
            for r in filtrados.itertuples():
                borde = "#3498DB" if "Monitor" in r.tipo else "#2ECC71"
                st.markdown(f"""
                <div style="background-color: #1A202B; border-left: 3px solid {borde}; padding: 10px; margin-bottom: 8px;">
                    <span style="color:#FFF; font-size:12px; font-weight:bold;">{r.equipo_id}</span><br>
                    <span style="color:#A3ADBD; font-size:10px;">{r.marca} {r.modelo} | SN: {r.sn}</span>
                </div>""", unsafe_allow_html=True)
        st.markdown("<hr style='border-color: #2A3342;'>", unsafe_allow_html=True)
        st.markdown("<p style='color:#A3ADBD; font-size:12px; font-weight:bold;'>TRAZABILIDAD HISTORICA DEL EQUIPO</p>", unsafe_allow_html=True)
        eq_hist = st.selectbox("Consultar hoja de vida técnica de:", inv["equipo_id"].tolist(), key="eq_hoja_vida")
        hist = P.historial_equipo(eq_hist)
        if hist.empty:
            st.info("Este equipo todavía no tiene movimientos registrados.")
        else:
            st.code("\n".join(f"{r.registrado} | {r.accion} | {r.detalle} ({r.operador})" for r in hist.itertuples()), language="yaml")

    with tab_hist:
        ruta_kpi = Path(__file__).resolve().parent / "kpis_gestion_demo.csv"
        ruta_meta = ruta_kpi.with_suffix(".json")
        if not ruta_kpi.exists():
            st.warning("Todavía no se calcularon los indicadores históricos. Ejecutar «python kpis_gestion_demo.py» en la carpeta "
                       "de la plataforma (necesita la carpeta de la MIMIC-III Demo, config.CARPETA_DEMO).")
        else:
            kp = pd.read_csv(ruta_kpi)
            try:
                meta_kpi = json.loads(ruta_meta.read_text(encoding="utf-8"))
            except Exception:
                meta_kpi = {}
            st.markdown("<p style='color:#A3ADBD; font-size:12px; font-weight:bold;'>COHORTE DE REFERENCIA: MIMIC-III CLINICAL DATABASE DEMO "
                        "(100 PACIENTES)</p>", unsafe_allow_html=True)
            if meta_kpi.get("advertencias"):
                st.warning("**Leer antes de interpretar:**\n" + "\n".join(f"- {adv}" for adv in meta_kpi["advertencias"]))

            def kpi_v(indicador, subgrupo=""):
                f = kp[(kp["indicador"] == indicador) & (kp["subgrupo"].fillna("") == subgrupo)]
                return None if f.empty or pd.isna(f.iloc[0]["valor"]) else f.iloc[0]

            def kpi_txt(indicador, fmt, subgrupo=""):
                f = kpi_v(indicador, subgrupo)
                return "—" if f is None else fmt.format(f["valor"])

            m1, m2, m3, m4 = st.columns(4)
            m1.metric("MORTALIDAD EN UTI", kpi_txt("Mortalidad en UTI", "{:.1f} %"))
            m2.metric("MORTALIDAD HOSPITALARIA", kpi_txt("Mortalidad hospitalaria", "{:.1f} %"))
            m3.metric("ESTANCIA EN UTI (MEDIANA)", kpi_txt("Estancia en UTI: mediana", "{:.1f} días"))
            m4.metric("LARGA ESTADÍA (> 7 DÍAS)", kpi_txt("Pacientes de larga estadía (> 7 días en UTI)", "{:.1f} %"))
            m5, m6, m7, m8 = st.columns(4)
            m5.metric("REINGRESO A UTI ≤ 48 H", kpi_txt("Reingreso a UTI dentro de las 48 h del egreso", "{:.1f} %"))
            m6.metric("VENTILACIÓN INVASIVA", kpi_txt("Admisiones con ventilación mecánica invasiva", "{:.1f} %"))
            m7.metric("ESTADÍAS EN UTI", kpi_txt("Estadías en UTI", "{:.0f}"))
            m8.metric("DÍAS-PACIENTE", kpi_txt("Días-paciente en UTI", "{:.0f}"))

            calc = kp[kp["estado"] == "calculado"]
            categorias = list(dict.fromkeys(calc["categoria"]))
            cat_sel = st.selectbox("Ver el detalle de", categorias, key="kpi_hist_categoria")
            det = calc[calc["categoria"] == cat_sel].copy()
            det["subgrupo"] = det["subgrupo"].fillna("")
            det["valor"] = [("—" if pd.isna(v) else (f"{v:,.0f}" if u in ("pacientes", "admisiones", "estadías") else f"{v:,.2f}"))
                            for v, u in zip(det["valor"], det["unidad"])]
            det["fracción"] = [("" if pd.isna(n) else f"{int(n)} / {int(d)}") for n, d in zip(det["numerador"], det["denominador"])]
            st.dataframe(det[["indicador", "subgrupo", "valor", "unidad", "fracción", "definicion"]].rename(
                columns={"indicador": "indicador", "subgrupo": "subgrupo", "definicion": "definición"}),
                hide_index=True, use_container_width=True, height=min(60 + 36 * len(det), 480))

            nocalc = kp[kp["estado"] != "calculado"]
            if not nocalc.empty:
                with st.expander("Indicadores que NO se pueden calcular con estos datos (y por qué)", expanded=False):
                    st.dataframe(nocalc[["indicador", "definicion"]].rename(columns={"definicion": "motivo"}),
                                 hide_index=True, use_container_width=True)

    # ---------------- Fichas técnicas de los indicadores ----------------
    with tab_fic:
        ruta_kp_f = Path(__file__).resolve().parent / "kpis_gestion_demo.csv"
        kp_f = pd.read_csv(ruta_kp_f, encoding="utf-8-sig") if ruta_kp_f.exists() else None
        fichas = FK.tabla_fichas(kp_f)
        ff1, ff2 = st.columns([1.4, 2])
        amb_f = ff1.selectbox("Ámbito", ["Todos"] + list(FK.AMBITOS), key="fic_ambito")
        txt_f = ff2.text_input("Buscar", key="fic_txt", placeholder="nombre, fórmula o fuente")
        vista_f = fichas if amb_f == "Todos" else fichas[fichas["ambito"] == amb_f]
        if txt_f:
            t_f = txt_f.lower()
            hay = vista_f[["indicador", "descripcion", "formula", "fuente"]].apply(lambda c: c.str.lower().str.contains(t_f, regex=False)).any(axis=1)
            vista_f = vista_f[hay]
        st.markdown(f"<span style='color:#A3ADBD; font-size:11px; font-weight:bold;'>{len(vista_f)} FICHAS</span>", unsafe_allow_html=True)
        if vista_f.empty:
            st.caption("Ninguna ficha coincide con el filtro.")
        else:
            cols_f = {"ambito": "Ámbito", "indicador": "Indicador", "unidad": "Unidad", "formula": "Fórmula", "fuente": "Fuente"}
            st.dataframe(vista_f[list(cols_f)].rename(columns=cols_f), hide_index=True, use_container_width=True,
                         height=min(60 + 36 * len(vista_f), 420))
            st.download_button("DESCARGAR FICHAS (CSV)", vista_f.rename(columns=FK.ROTULOS).to_csv(index=False).encode("utf-8-sig"),
                               file_name="fichas_tecnicas_indicadores.csv", mime="text/csv")
            nombres_f = [f"{a} · {i}" if a == FK.AMBITO_HIST else i for a, i in zip(vista_f["ambito"], vista_f["indicador"])]
            elegido = st.selectbox("Ver la ficha de", range(len(vista_f)), format_func=lambda k: nombres_f[k], key="fic_sel")
            f = vista_f.iloc[elegido]
            with st.container(border=True):
                st.markdown(f"**{f['indicador']}**  \n<span style='color:#A3ADBD; font-size:12px;'>{f['ambito']}"
                            f"{'' if f['estado'] in ('', 'calculado') else ' · ' + f['estado'].upper()}</span>", unsafe_allow_html=True)
                for campo in ("descripcion", "unidad", "formula", "frecuencia", "fuente", "subgrupos", "responsable_medicion",
                              "responsable_analisis", "meta", "donde_se_calcula", "verificacion", "limitaciones"):
                    valor = f[campo]
                    if valor is None or (isinstance(valor, float) and pd.isna(valor)) or str(valor).strip() == "":
                        continue
                    st.markdown(f"<span style='color:#A3ADBD; font-size:11px; font-weight:bold;'>{FK.ROTULOS[campo].upper()}</span>  \n{valor}",
                                unsafe_allow_html=True)

# ==============================================================================
# MODO: REGISTRO Y TRAZABILIDAD
# ==============================================================================
elif modo_vista == MODO_REGISTRO:
    st.markdown("<h3 style='color: #FFF; font-weight: 300;'>REGISTRO Y TRAZABILIDAD</h3>", unsafe_allow_html=True)
    inicio_sim = st.session_state.get("hora_inicio_real", datetime.now().replace(microsecond=0))
    t_reg = float(reloj.t_s)
    corrida_central = CENTRAL.corrida_central if enlace is not None else None
    st.caption(f"Estado al instante simulado t = {t_reg:.0f} s ({RG.hora_simulada(t_reg, inicio_sim)}).")

    def _mostrar(df, descarga, nombre_csv, alto=420, columnas=None):
        """Tabla con nombres legibles y botón de descarga (CSV, tal como se ve)."""
        v = df.rename(columns=RENOMBRE_REGISTRO)
        if columnas:
            v = v[[RENOMBRE_REGISTRO.get(c, c) for c in columnas]]
        v = v.copy()
        if "Cama" in v.columns:
            v["Cama"] = v["Cama"].map(lambda c: "" if pd.isna(c) else box(c))
        for c in v.columns:                                     # los vacíos se ven vacíos, no como «None»
            if v[c].dtype == object:
                v[c] = v[c].where(v[c].notna(), "")
        st.dataframe(v, hide_index=True, use_container_width=True, height=min(alto, 40 + 35 * len(v)))
        st.download_button(descarga, v.to_csv(index=False).encode("utf-8-sig"), file_name=nombre_csv, mime="text/csv")

    t_bit, t_lin, t_alm, t_aud, t_pro = st.tabs(["BITÁCORA", "LÍNEA DE TIEMPO POR CAMA", "CICLO DE VIDA DE LAS ALARMAS",
                                                  "AUDITORÍA DE ACCIONES", "PROCEDENCIA DEL DATO"])
    camas_todas = sorted(int(c) for c in base_real.camas["cama_id"])

    # ---------------- 1. Bitácora unificada ----------------
    with t_bit:
        bit = REG.bitacora(corrida, corrida_central, t_max=t_reg, inicio=inicio_sim)
        cnt = bit["categoria"].value_counts() if not bit.empty else {}
        m = st.columns(5)
        m[0].metric("EVENTOS REGISTRADOS", len(bit))
        for col, cat in zip(m[1:], RG.CATEGORIAS):
            col.metric(cat, int(cnt.get(cat, 0)))
        f1, f2, f3, f4 = st.columns([2.2, 1, 1.2, 1.6])
        cats = f1.multiselect("Categoría", RG.CATEGORIAS, default=list(RG.CATEGORIAS), key="bit_cat")
        cama_f = f2.selectbox("Cama", [None] + camas_todas, format_func=lambda c: "Todas" if c is None else box(c), key="bit_cama")
        niv = f3.selectbox("Nivel de alarma", [None, "CRITICA", "ADVERTENCIA", "REQUIERE REVISION"],
                           format_func=lambda x: "Todos" if x is None else x, key="bit_niv")
        txt = f4.text_input("Buscar texto", key="bit_txt", placeholder="evento, detalle u operador")
        vista_b = RG.filtrar_bitacora(bit, cats, cama_f, niv, txt)
        st.caption(f"{len(vista_b)} de {len(bit)} eventos · corrida {corrida}" + (f" · central, corrida {corrida_central}" if corrida_central else ""))
        if vista_b.empty:
            st.caption("Sin eventos para estos filtros.")
        else:
            _mostrar(vista_b.iloc[::-1], "DESCARGAR BITÁCORA (CSV)", f"bitacora_corrida_{corrida}.csv")

    # ---------------- 2. Línea de tiempo por cama ----------------
    with t_lin:
        cl1, cl2 = st.columns([1, 3], vertical_alignment="bottom")
        cama_l = cl1.selectbox("Cama", camas_todas, format_func=box, key="lin_cama",
                               index=camas_todas.index(st.session_state.get("cama_foco")) if st.session_state.get("cama_foco") in camas_todas else 0)
        con_punt = cl2.checkbox("Incluir puntajes clínicos (NEWS2, qSOFA, SOFA parcial cada 6 h, hasta 24 h atrás)", value=True, key="lin_punt")
        est_l = ocup.get(cama_l)
        if est_l is None:
            st.info(f"{box(cama_l)} está libre en esta corrida: no hay estadía para recorrer.")
        else:
            ficha = base.ficha(est_l)
            dias = base.dias_estancia(est_l, t_reg)
            st.markdown(f"**{box(cama_l)}** · {ficha['unidad']} · {ficha['tipo_internacion']} · {ficha['edad']} años · sexo {ficha['sexo']} · "
                        f"{dias:.1f} días en la unidad al instante actual")
            lin = REG.linea_de_tiempo(base, corrida, corrida_central, cama_l, est_l, t_reg, inicio_sim, con_punt)
            cats_l = st.multiselect("Mostrar", sorted(lin["categoria"].unique()), default=sorted(lin["categoria"].unique()), key="lin_cats")
            vista_l = lin[lin["categoria"].isin(cats_l)]
            st.caption(f"{len(vista_l)} hitos")
            _mostrar(vista_l, "DESCARGAR LÍNEA DE TIEMPO (CSV)", f"linea_de_tiempo_{box(cama_l)}_corrida_{corrida}.csv",
                     columnas=["hora_simulada", "t_s", "categoria", "nivel", "evento", "detalle", "operador"])

    # ---------------- 3. Ciclo de vida de las alarmas ----------------
    with t_alm:
        ciclo = REG.ciclo_alarmas(corrida, t_reg)
        tot = RG.totales_alarmas(ciclo)
        m = st.columns(5)
        m[0].metric("ALARMAS", tot["alarmas"])
        m[1].metric("RECONOCIDAS", tot["reconocidas"])
        m[2].metric("SIN RECONOCER", tot["sin_reconocer"])
        m[3].metric("ACTIVAS AHORA", tot["activas"])
        m[4].metric("MEDIANA HASTA RECONOCER", "—" if tot["mediana_hasta_reconocer_min"] is None else f"{tot['mediana_hasta_reconocer_min']:g} min")
        if ciclo.empty:
            st.caption("Todavía no hay alarmas en esta corrida.")
        else:
            por = st.radio("Resumen por", ["regla", "cama"], horizontal=True, key="alm_por", format_func=lambda x: x.capitalize())
            res = RG.resumen_alarmas(ciclo, por)
            res_v = res.rename(columns=RENOMBRE_REGISTRO)
            for c in ("Mediana hasta reconocer (min)", "Mediana de duración (min)"):
                res_v[c] = pd.to_numeric(res_v[c], errors="coerce")
            if por == "cama":
                res_v["Cama"] = res_v["Cama"].map(box)
            st.dataframe(res_v, hide_index=True, use_container_width=True)
            st.markdown("<span style='color:#A3ADBD; font-size:11px; font-weight:bold;'>DETALLE DE CADA ALARMA</span>", unsafe_allow_html=True)
            det = ciclo.copy()
            for c in ("activada_s", "reconocida_s", "cerrada_s"):
                det[c] = det[c].map(lambda t: "" if pd.isna(t) else RG.hora_simulada(t, inicio_sim))
            det["hasta_reconocer_min"] = (pd.to_numeric(ciclo["hasta_reconocer_s"], errors="coerce") / 60.0).round(1)
            det["activa_min"] = (pd.to_numeric(ciclo["activa_s"], errors="coerce") / 60.0).round(1)
            _mostrar(det, "DESCARGAR CICLO DE ALARMAS (CSV)", f"ciclo_alarmas_corrida_{corrida}.csv", alto=320,
                     columnas=["evento_id", "cama", "regla", "nivel", "estado", "activada_s", "reconocida_s", "cerrada_s",
                               "reconocida_por", "hasta_reconocer_min", "activa_min"])

    # ---------------- 4. Auditoría de acciones del operador ----------------
    with t_aud:
        ver = REG.verificar_auditoria()
        if ver["ok"]:
            st.success(f"Cadena de auditoría íntegra: {ver['filas']} registros verificados.")
        else:
            st.error(f"CADENA ALTERADA a partir del registro #{ver['primer_error']}: {ver['motivo']}. "
                     f"Se verificaron {ver['filas']} registros.")
        alcance = st.radio("Mostrar", ["Esta corrida", "Todas las corridas"], horizontal=True, key="aud_alcance")
        aud = REG.auditoria(corrida if alcance == "Esta corrida" else None)
        if aud.empty:
            st.caption("Sin acciones registradas.")
        else:
            aud = aud.assign(accion=aud["accion"].map(lambda a: pers.ACCIONES_AUDITORIA.get(a, a)),
                             hora_simulada=aud["t_s"].map(lambda t: RG.hora_simulada(t, inicio_sim)),
                             huella=aud["hash"].str[:12])
            st.caption(f"{len(aud)} acciones")
            _mostrar(aud.iloc[::-1], "DESCARGAR AUDITORÍA (CSV)", "auditoria.csv", alto=380,
                     columnas=["id", "registrado", "hora_simulada", "operador", "rol", "accion", "cama_id", "detalle", "huella"])

    # ---------------- 5. Procedencia del dato ----------------
    with t_pro:
        cp1, cp2 = st.columns([1, 3], vertical_alignment="bottom")
        cama_p = cp1.selectbox("Cama", camas_todas, format_func=box, key="pro_cama",
                               index=camas_todas.index(st.session_state.get("cama_foco")) if st.session_state.get("cama_foco") in camas_todas else 0)
        est_p = ocup.get(cama_p)
        if est_p is None:
            st.info(f"{box(cama_p)} está libre en esta corrida.")
        else:
            cp2.caption("De dónde salió el último valor de cada variable: qué dispositivo lo emitió, su número de secuencia, cuándo se "
                        "midió, emitió y recibió, y cuánto tardó en llegar.")
            proc = RG.tabla_procedencia(base, est_p, t_reg, inicio_sim)
            if proc.empty:
                st.caption("Sin datos para esta cama al instante actual.")
            else:
                _mostrar(proc, "DESCARGAR PROCEDENCIA (CSV)", f"procedencia_{box(cama_p)}.csv", alto=420,
                         columnas=["variable", "valor", "unidad", "medido", "fuente", "dispositivo", "secuencia", "emitido_s",
                                   "recibido_s", "demora_s", "origen", "calidad"])
            if enlace is not None:
                st.markdown("<span style='color:#A3ADBD; font-size:11px; font-weight:bold;'>DISPOSITIVOS DE LA CAMA</span>", unsafe_allow_html=True)
                est_d = base.estado_dispositivos(t_reg, cama_p)
                if est_d.empty:
                    st.caption("Todavía no hay dispositivos que hayan enviado paquetes.")
                else:
                    est_d = est_d.copy()
                    for c in ("ultimo_paquete_hace_s", "paquetes_recibidos", "paquetes_faltantes", "latencia_media_s"):
                        est_d[c] = pd.to_numeric(est_d[c], errors="coerce")
                    st.dataframe(est_d.rename(columns=RENOMBRE_REGISTRO), hide_index=True, use_container_width=True)

# ==============================================================================
# MODO: CONFIGURACION (reloj de simulación)
# ==============================================================================
elif modo_vista == MODO_CONFIG:
    st.markdown("<h3 style='color: #FFF; font-weight: 300;'>CONFIGURACION</h3>", unsafe_allow_html=True)

    estado_reloj_cfg = ("EN CURSO x%s" % reloj.velocidad if reloj.corriendo
                        else ("FINALIZADA" if reloj.t_s >= reloj.t_max else "EN PAUSA"))
    with st.container(border=True):
        st.markdown("<p style='color:#A3ADBD; font-size:12px; font-weight:bold;'>RELOJ DE SIMULACION</p>", unsafe_allow_html=True)
        cb1, cb2, cb3 = st.columns([1, 1, 2.4], vertical_alignment="center")
        if cb1.button("PAUSA" if reloj.corriendo else "INICIAR", use_container_width=True):
            reloj.pausar() if reloj.corriendo else reloj.iniciar()
            st.rerun()
        if cb2.button("REINICIAR", use_container_width=True, disabled=not puede_reiniciar,
                      help=None if puede_reiniciar else RO.mensaje_negado(operador, "reiniciar_corrida")):
            P.cerrar_todas(corrida, reloj.t_s)
            st.session_state.corrida_id = P.nueva_corrida(operador, t_s=reloj.t_s)
            reloj.reiniciar()
            st.session_state.hora_inicio_real = datetime.now().replace(microsecond=0)
            st.rerun()
        cb3.markdown(f"<span style='color:#A3ADBD; font-size:12px;'>{estado_reloj_cfg} &nbsp;|&nbsp; t = {reloj.t_s:.0f} s de "
                     f"{int(reloj.t_max)} s</span>", unsafe_allow_html=True)
        cv1, cv2, cv3 = st.columns([2, 1.2, 0.8], vertical_alignment="bottom")
        velocidad = cv1.select_slider("VELOCIDAD (x tiempo real)", options=rl.VELOCIDADES, value=reloj.velocidad)
        reloj.velocidad = velocidad
        salto = cv2.number_input("Ir al segundo (0 a %d)" % base.duracion_s, min_value=0, max_value=int(base.duracion_s),
                                 value=int(reloj.t_s), step=30)
        if cv3.button("IR", use_container_width=True):
            reloj.ir_a(salto)
            st.rerun()

    # ---- Alarma audible: la activa o desactiva una persona y queda registrado quién (auditoría) ----
    PAS.panel_configuracion(P, operador, corrida, reloj.t_s)

# ==============================================================================
# MODO: AYUDA
# ==============================================================================
elif modo_vista == MODO_AYUDA:
    st.markdown("<h3 style='color: #FFF; font-weight: 300;'>AYUDA · QUÉ OFRECE LA PLATAFORMA</h3>", unsafe_allow_html=True)
    st.caption("Guía breve. Cada sección se despliega con un clic.")

    with st.expander("1. Qué es esta plataforma", expanded=True):
        st.markdown(f"""
Es una **central de monitoreo virtual de una UTI** con **{base.total_camas} camas**. Recibe datos biomédicos simulados a partir de un
banco de pruebas armado con registros reales anonimizados (MIMIC-III), los muestra en tiempo simulado y permite
seguir a cada paciente **desde su ingreso hasta el final de su estancia**.

Ofrece, en una sola pantalla:
- **Monitoreo en vivo** de frecuencia cardíaca, presión arterial, SpO2 y frecuencia respiratoria, con la señal continua (ECG, presión arterial invasiva, pletismografía).
- **Alarmas** con registro de eventos y reconocimiento por el operador.
- **Indicadores clínicos de gravedad** (NEWS2, qSOFA, SOFA, APACHE II, índice de shock).
- **Gestión de camas** (ingresos, altas, traslados) e **indicadores de gestión** de la unidad.

Origen de los datos: **{origen}** (`{base_real.ruta.name}`) · {len(base.estadias)} estadías · el reloj de simulación recorre un tramo de {base.duracion_s / 60:.0f} minutos
con hasta 24 h de historia previa por paciente.
""")

    with st.expander("2. Reloj de simulación (modo CONFIGURACION)"):
        st.markdown(f"""
- **INICIAR / PAUSA**: el tiempo simulado avanza o se detiene. Con el reloj en pausa la pantalla muestra siempre el mismo instante.
  Avanza solo con **MONITOREO CLINICO** abierto; en los demás modos queda detenido.
- **VELOCIDAD**: de x1 (tiempo real) hasta x{max(rl.VELOCIDADES)}.
- **Ir al segundo**: salta a un instante del tramo (0 a {int(base.duracion_s)} s) y **IR** lo aplica.
- **REINICIAR**: cierra la corrida actual y empieza otra desde el segundo 0.
- Lo que se muestra **nunca incluye datos posteriores al instante simulado**: la plataforma sólo ve lo que un monitor real habría visto hasta ese momento.
""")

    with st.expander("3. Monitoreo clínico: tres vistas"):
        st.markdown("""
**Visión general de la unidad.** Una tarjeta por box con FC, PAM (invasiva `INV` o no invasiva `NI`), SpO2 y FR. Las tarjetas se ordenan por número de box o, a elección, **por prioridad de alarmas** (críticas primero, luego advertencias, fallas técnicas y camas sin alarma; las libres al final). La flecha junto a FC
indica la tendencia de la última hora. El **color del borde** resume el estado de alarmas; abajo de cada tarjeta se ve la alarma principal
y el **NEWS2** del paciente. Un valor atenuado con «hace X min» es un dato viejo (el sensor no lo actualiza).

**Análisis detallado (vista micro).** Se elige el paciente en la barra lateral. Muestra los cuatro signos vitales, la **evolución de la
frecuencia cardíaca** (valores de la última hora y su cambio, sin interpretarlos), la **señal continua** de los últimos 8 s, los **indicadores
clínicos** con su detalle, el **panel de tendencia de las últimas 2 horas** (FC, PAM y SpO2: valor actual, valor al inicio y variación), el **laboratorio** y las **alarmas de la cama**.

**Tablero de gravedad.** Una fila por paciente con todos los indicadores, ordenada por NEWS2: sirve para decidir a quién mirar primero.
""")

    with st.expander("4. Alarmas y registro de eventos"):
        umb = reglas.especificacion(base)["umbrales"]
        filas_umb = "\n".join(f"| {r.mensaje.title()} | {r.variable.upper()} {r.condicion} {r.umbral:g} | {r.nivel} | {r.referencia} |"
                               for r in umb.itertuples())
        st.markdown(f"""
Las reglas se evalúan en **todas las camas en cada paso**, aunque se esté mirando una sola. Los umbrales están en
`umbrales_validacion.csv` (la misma especificación con la que se arma la verdad de referencia del benchmark):

| Alarma | Condición | Nivel | Referencia |
|---|---|---|---|
{filas_umb}

- **Persistencia:** una alarma desde el monitor exige que la condición se cumpla en **2 muestras seguidas**; una medición
  manual (presión no invasiva) alcanza por sí sola. Las reglas combinadas (shock, insuficiencia respiratoria) exigen todas sus condiciones.
- **Fallas técnicas** (cian, borde discontinuo): sensor desconectado (valor 0), valor fuera de rango (`-?-`), dato vencido,
  FR = 0 con SpO2 normal (posible pérdida de señal respiratoria) y PVC congelada en 0. Cada una tiene prioridad alta, media o baja
  según lo que se deja de vigilar (IEC 60601-1-8) y **no tapa** la alarma clínica.
- Un valor inválido nunca se muestra como número ni se usa para alarmar ni para los peores valores de 8 h.

Estados de una cama: **CRITICA**, **ADVERTENCIA**, **REQUIERE REVISION** (solo fallas técnicas) o parámetros en rango. Cada alarma
queda registrada con su inicio y fin; el operador la **reconoce** desde la vista micro y el tiempo hasta el reconocimiento alimenta
los indicadores de gestión.

**Cómo se ven las alarmas** (criterio visual de la IEC 60601-1-8; la plataforma no declara conformidad con la norma):

| Prioridad | Qué es | Color | Parpadeo |
|---|---|---|---|
| Alta (!!!) | Alarma CRITICA | Rojo | 2 Hz, mientras no se reconozca |
| Media (!!) | Alarma ADVERTENCIA | Amarillo | 0,6 Hz, mientras no se reconozca |
| Baja | Falla técnica | Cian, borde discontinuo | Fija |

El **rojo identifica solo el nivel crítico**: ningún parámetro ni onda se dibuja en rojo (FC verde, SpO2 azul, presión arterial violeta,
FR blanca). Parpadean el contorno de la tarjeta y la marca de prioridad, no los números. **Reconocer** la alarma la deja fija.
**Alarma audible** (opcional, se activa en CONFIGURACION; queda registrado quién la activó o desactivó): suena un solo patrón mientras haya alguna alarma
clínica sin reconocer, el de mayor prioridad (CRITICA: ráfaga de 5 pulsos agudos; ADVERTENCIA: ráfaga de 3 pulsos más graves). Las fallas técnicas no suenan y
reconocer la alarma la silencia. El navegador solo reproduce sonido después de un clic en la página.
Un dato vencido se atenúa y muestra su antigüedad; `---` es sin dato o sensor desconectado y `-?-`, valor fuera de rango.
Las escalas de riesgo (NEWS2) conservan sus propios colores oficiales.
""")

    with st.expander("5. Indicadores clínicos: qué miden y cómo leerlos"):
        st.markdown("""
| Indicador | Qué mide | Cómo leerlo |
|---|---|---|
| **NEWS2** | Alerta temprana de deterioro a partir de 7 parámetros (FR, SpO2, oxígeno, presión sistólica, FC, conciencia, temperatura). | 0-4 bajo · 5-6 medio · ≥ 7 alto. Un solo parámetro con 3 puntos pide revisión urgente aunque el total sea bajo. |
| **qSOFA** | Tamizaje rápido de riesgo en sospecha de sepsis (FR ≥ 22, PAS ≤ 100, alteración mental). | ≥ 2 puntos = positivo. No descarta sepsis si es negativo. |
| **SOFA parcial** | Disfunción de 6 órganos (respiración, coagulación, hígado, circulación, sistema nervioso, riñón) con el peor valor de 24 h. | ≥ 2 puntos sugiere disfunción orgánica. Es un **valor mínimo** («≥»). La tarjeta indica además cuánto cambió respecto de 6 h antes (flecha y puntos, sobre los órganos con dato en ambos momentos); es informativo y no genera alarma. |
| **APACHE II parcial** | Gravedad por fisiología aguda (temperatura, PAM, FC, FR, oxigenación, creatinina, Glasgow) más edad. | Puntos acumulados sobre los ítems disponibles; **no** se convierte en mortalidad. |
| **Índice de shock** | FC / presión sistólica (y FC / PAM). | Normal ≈ 0,5-0,7 · ≥ 0,9 elevado · ≥ 1,0 alto. |

**Sobre el NEWS2 en UTI.** La escala fue diseñada para salas generales; en terapia intensiva los puntajes basales suelen ser más altos (oxígeno suplementario, presión invasiva, pacientes añosos), por eso se lo usa como orden de prioridad entre camas y como tendencia de cada paciente, más que como umbral absoluto.

**Por qué SOFA y APACHE II son parciales.** La base de pruebas no incluye vasopresores, diuresis, pH, sodio, potasio, hematocrito, leucocitos,
PaCO2 ni antecedentes crónicos. Cada indicador indica **qué componentes tiene y cuáles faltan**; con faltantes el resultado es un piso («≥ X»), no el valor
completo. Son herramientas de apoyo a la lectura, no un diagnóstico.
""")

    with st.expander("6. Antigüedad, confianza y datos descartados"):
        st.markdown("""
- **Vigencia**: un dato de monitor se considera «en vivo» hasta 5 minutos; la presión no invasiva, hasta 60 minutos; los otros signos cargados por enfermería (temperatura, Glasgow, FiO2), hasta 4 horas;
  el laboratorio, hasta 24 horas. Más allá, el dato se atenúa y se indica «hace X».
- **Confianza** de un indicador: **alta** (datos vigentes y laboratorio de hasta 24 h), **media** (laboratorio de 24 a 48 h o signos manuales de 4 a 8 h),
  **baja** (laboratorio de 48 a 72 h). Un laboratorio de más de 72 h no se usa.
- **Datos descartados**: valores fuera de rango fisiológico (por ejemplo una temperatura de 98,6 °C por cargarse en °F, o una FiO2 de 0,4 en lugar de 40 %) no entran en los
  cálculos; la vista micro avisa cuáles se descartaron.
- **Conciencia en el NEWS2**: la base registra Glasgow, no ACVPU. Se toma Glasgow 15 como «alerta» y menor como «no alerta»; en pacientes intubados se evalúa con respuesta ocular y motora.
""")

    with st.expander("7. Gestión de camas (ADT) e indicadores de gestión"):
        st.markdown("""
**Gestión de camas (ADT).** Registra **ingresos**, **altas, óbitos y traslados**, y muestra la ocupación. Las órdenes quedan guardadas en la corrida de simulación.
El cuadro **Rotación de camas** sugiere para el próximo ingreso la cama que se desocupó primero (así las camas rotan); es solo una sugerencia: si se ingresa a otra cama libre no se advierte nada y la sugerencia sigue con la que quedó primera.

**Indicadores de gestión.** Ocupación, estancia hasta el momento, alarmas activas y registradas, tiempo medio hasta reconocer una alarma, y el resumen de gravedad clínica de la unidad
(camas con NEWS2 ≥ 5, NEWS2 promedio, qSOFA positivos, SOFA parcial promedio). Con el perfil de **Jefatura** se edita la dotación de personal; la dotación y el control de las relaciones
enfermero-paciente (1:2) y médico-paciente (1:7) los ven también el **Médico de turno** y **Auditoría**, en solo lectura.
Todo lo relativo a equipos está en su propia pestaña, **TRAZABILIDAD DE EQUIPAMIENTO**: **Bioingeniería**, **Soporte** y **Jefatura** registran movimientos, y se consulta la ubicación de cada equipo y su hoja de vida.
La mortalidad, la estancia histórica y los reingresos no salen del banco de 15 camas (no tiene estadías históricas): se calculan con la cohorte de referencia **MIMIC-III Demo (100 pacientes)** en la pestaña
**INDICADORES HISTÓRICOS**, que declara qué indicadores no se pueden calcular y por qué. No se muestran valores inventados.
La pestaña **FICHAS TÉCNICAS** documenta cada indicador (qué mide, fórmula, fuente, frecuencia, dónde se calcula); no fija metas ni rangos de referencia.

**Perfiles y permisos.** Todos los perfiles ven el monitoreo, las vistas y los indicadores. Lo que cambia es lo que pueden modificar:
""")
        _filas = RO.matriz()
        st.dataframe(pd.DataFrame(
            [{"Acción": a, **{RO.ROLES_NOMBRE[r]: ("Sí" if ok else "—") for r, ok in permisos.items()}} for a, permisos in _filas]),
            hide_index=True, use_container_width=True)
        st.caption("Auditoría es de solo lectura: no reconoce alarmas ni emite órdenes. La apertura de la corrida y el registro del inicio y fin "
                   "de las alarmas los hace el sistema solo y no dependen del perfil.")

    with st.expander("8. Origen de los datos: base de datos o emisores virtuales"):
        st.markdown("""
En la barra lateral, **ORIGEN DE LOS DATOS** elige de dónde se alimenta la central:
- **BASE DE DATOS**: lee `benchmark_uti.db` directamente (solo lectura).
- **EMISORES VIRTUALES**: cada cama es un conjunto de **dispositivos** que publican por separado. Los paquetes viajan por un **canal** y los
  recibe un **receptor**, que los valida (rango, duplicados, orden, datos congelados, falta de actualización, pérdida de comunicación),
  los ordena y los guarda **solo en memoria**. Las reglas, los indicadores y las pantallas son las mismas; la base no se modifica.
  - **Monitor (MON)**: periódico, un paquete por minuto simulado (aunque venga vacío: es su latido).
  - **Enfermería (ENF)**: por evento; solo emite cuando hay un registro nuevo. Que pasen horas sin paquetes es normal.
  - **Laboratorio (LAB)**: por evento; emite cuando hay un resultado nuevo. No se supone una demora fija: la pantalla muestra
    **cuánto hace que se actualizó el laboratorio** como indicación para tener en cuenta, no como falla.
  - **Seguimiento por segundo del monitor (MON-nn/1s)**: segunda salida del mismo monitor, un paquete por segundo con la FC (de los latidos del ECG)
    y la presión arterial invasiva (máximo, mínimo y promedio de la onda), derivadas de las ondas que se ven en pantalla. Se activa con la casilla
    «Seguimiento por segundo del monitor» (solo en la reproducción de la base, que tiene las ondas). No reemplaza los números del monitor, que siguen
    siendo uno por minuto, ni cambia los indicadores. SpO2 y FR no se pueden derivar de la señal. Se ve en la vista micro de cada cama.
  - **Respirador (VENT)**: periódico y **condicional**: solo existe en las camas con tubo endotraqueal (en la base, las camas 2 y 7).
    Informa los parámetros programados (FiO2, FR total). Si el paciente se extuba, avisa su baja y deja de vigilarse.
  - **Reproducción de la base**: las 15 camas reales pasan por el canal. Se conserva la señal continua del tramo.
  - **Una sola central para todas las sesiones**: los emisores, el canal y el receptor se arman una vez y se conservan; recargar la página o abrir
    otra pestaña no los reconstruye. El reloj de simulación es compartido: lo que se inicia, pausa o salta en una sesión se ve en las demás.
- **Estado de cada dispositivo** (vista micro y calidad de datos del enlace). Es informativo; lo que es falla ya se avisa como alarma técnica:
  - **EN LÍNEA**: dispositivo periódico que comunica a su ritmo.
  - **SIN COMUNICACIÓN**: dispositivo periódico que lleva más de tres períodos (mínimo 3 min) sin enviar.
  - **POR EVENTO**: enfermería o laboratorio; se indica hace cuánto llegó el último paquete.
  - **SIN FLUJO AÚN**: todavía no envió nada en esta corrida (solo se conoce su historia previa).
  - **DE BAJA**: el dispositivo avisó su retiro (por ejemplo, respirador por extubación).
  - **Paquetes faltantes**: se detectan por el número de secuencia que lleva cada dispositivo.
- El receptor **rechaza los valores imposibles** (por ejemplo SpO2 = 0). Por eso, con emisores, una desconexión de sensor puede verse como «sin señal» o «dato viejo» en lugar de «sensor desconectado».
- Cambiar de origen reinicia la corrida y el reloj al segundo 0.
""")

    with st.expander("9. Registro y trazabilidad"):
        st.markdown("""
El modo **REGISTRO Y TRAZABILIDAD** reúne lo que la plataforma registra, en cinco pestañas. Todos los perfiles pueden consultarlo; es de lectura.
Informa lo que ocurrió, sin interpretarlo, y solo muestra lo ocurrido hasta la hora simulada actual.

- **Bitácora:** un solo registro cronológico con las **alarmas** (activada, reconocida, cerrada), los **eventos técnicos** (pérdida de comunicación,
  hueco de secuencia, baja de dispositivo, falta de actualización), los de **calidad de datos** (valor fuera del rango del sensor, paquete duplicado o
  fuera de orden, lectura congelada) y las **acciones del operador**. Se filtra por categoría, cama, nivel y texto, y se descarga en CSV.
- **Línea de tiempo por cama:** el recorrido de la estadía desde el ingreso: resultados de laboratorio, puntajes clínicos (cada 6 h, hasta 24 h atrás),
  alarmas, eventos técnicos y órdenes. Los resultados anteriores al ingreso a la unidad son de la internación previa.
- **Ciclo de vida de las alarmas:** para cada alarma, cuándo se activó, quién la reconoció y cuándo, y cuándo se cerró, con el tiempo hasta el
  reconocimiento y el tiempo activa; resumen por regla o por cama. Es un recuento, no una calificación.
- **Auditoría de acciones:** quién hizo qué y cuándo (inicio y cierre de sesión, apertura de corrida, reconocimiento de alarmas, ingresos, altas,
  dotación y traslado de equipos). El registro **solo se agrega**: la base impide modificar o borrar filas y cada registro guarda la huella (SHA-256)
  del anterior, de modo que una alteración hecha fuera de la plataforma rompe la cadena y la pantalla lo informa.
- **Procedencia del dato:** de dónde salió el último valor de cada variable: dispositivo, número de secuencia, hora de medición, emisión y recepción,
  y demora. Con el origen BASE DE DATOS solo se informa la fuente (monitor, enfermería, laboratorio, calculado), porque no hay paquetes.

Los eventos técnicos y de calidad de datos los detecta el receptor, así que solo existen con el origen **EMISORES VIRTUALES**. La central los guarda en
`plataforma_uti.db` sin duplicarlos. `benchmark_uti.db` no se modifica.
""")

    with st.expander("10. Cómo leer cada pantalla"):
        st.markdown("""
Las pantallas muestran datos; las explicaciones de qué significa cada cosa están en esta sección.

**Visión general de la unidad**
- **Orden de las camas:** por número de box (por defecto) o por prioridad de alarmas. Con prioridad van primero las camas con alarma crítica, luego
  advertencia, luego falla técnica y al final las que no tienen alarma activa; las camas libres van últimas. Dentro de cada grupo, primero las alarmas
  sin reconocer, después las camas con más alarmas activas y, a igual cantidad, por número de box. Solo cuenta lo activo en ese momento, no el
  historial; una tarjeta puede cambiar de lugar cuando cambia su alarma.

**Vista micro**
- **Seguimiento por segundo del monitor:** se deriva de las ondas; los números del monitor siguen siendo uno por minuto. La FC sale de los latidos de los
  últimos 8 s; la presión, del máximo, el mínimo y el promedio de la onda de los últimos 2 s. SpO2 y FR no se derivan de la señal y siguen por minuto.
  El origen del seguimiento (recibido por el canal o calculado desde las ondas) depende del origen de los datos elegido en la barra lateral.
- **Evolución de la frecuencia cardíaca:** son los valores del monitor, un dato por minuto. Se informan los valores y su cambio, sin interpretarlos:
  la lectura clínica es del profesional.
- **Panel de tendencia (2 h):** la variación compara el último valor con el promedio de los primeros 10 min de la ventana. Se informa el cambio sin
  calificarlo.
- **Indicadores clínicos:** SOFA y APACHE II usan el peor valor de las últimas 24 h y son parciales. «≥» indica valor mínimo: faltan componentes que la base
  no tiene (SOFA: vasopresores y diuresis; APACHE II: pH, Na, K, hematocrito, leucocitos y enfermedad crónica) o datos vigentes. No se estima mortalidad.
  El detalle de cada componente está en la vista micro de la cama.

**Indicadores de gestión**
- **Panel general:** los indicadores de gravedad son los del instante simulado actual; el detalle por cama está en MONITOREO CLINICO > TABLERO DE GRAVEDAD.
  Mortalidad, estancia media histórica y reingresos no salen de las 15 camas (el banco no tiene estadías históricas): se calculan con la cohorte MIMIC-III Demo.
- **Calidad de datos del enlace:** es informativa. Enfermería y laboratorio emiten solo cuando hay un registro nuevo, así que pasar horas sin paquetes es normal.
  La latencia es el tiempo entre la medición y la recepción; los paquetes faltantes salen del número de secuencia de cada dispositivo. «rechazo_rango» es un valor
  imposible que el receptor no guarda (por ejemplo SpO2 = 0); los demás eventos son congelado, sin actualización, pérdida de comunicación, duplicado y fuera de orden.
- **Dotación:** la ocupación considerada es la del instante simulado actual. Las relaciones de referencia (enfermería y médico) se leen de los parámetros de la base y,
  si faltan, se usan los valores indicados.
- **Indicadores históricos:** mortalidad en UTI son los fallecidos en la última estadía de la admisión hasta 1 h después del egreso, sobre estadías; mortalidad
  hospitalaria son los fallecidos durante la internación sobre admisiones con UTI. Los valores salen de la Demo y no representan a la unidad simulada. No se muestran
  valores inventados: cuando la institución entregue ocupación, rotación y dotación por turno, esos indicadores se incorporan con el mismo procedimiento. Se pueden
  reproducir con `kpis_gestion_demo.py`, y la integridad de los archivos de la Demo se verifica contra su `SHA256SUMS.txt`.
- **Fichas técnicas:** cada indicador tiene su ficha con qué mide, cómo se calcula, de dónde salen los datos, con qué frecuencia se mide y dónde se calcula en el
  código. Es documentación: no hay metas, rangos de referencia ni semáforos, y la interpretación de cada valor queda a cargo del profesional. Los elementos de la ficha
  siguen la metodología de diseño de indicadores de gestión (nombre, descripción, unidad, fórmula, frecuencia, fuente y responsables). «Meta» se deja sin definir.
  La lista completa se exporta con `python fichas_kpi.py`.

**Registro y trazabilidad**
- Es un registro: informa lo que pasó y no lo interpreta. Todos los perfiles pueden consultarlo y solo muestra lo ocurrido hasta la hora simulada actual.
- Con el origen BASE DE DATOS no hay receptor: no se generan eventos técnicos ni de calidad de datos, y la procedencia se limita a la fuente de cada dato. Para verlos hay que
  elegir EMISORES VIRTUALES. Las alarmas se registran mientras MONITOREO CLINICO está abierto y la simulación avanza.
- **Bitácora:** del más reciente al más antiguo. Las alarmas y las acciones pertenecen a la corrida del operador; los eventos técnicos y de calidad, a la corrida de la central.
- **Línea de tiempo:** en orden cronológico. Los resultados de laboratorio anteriores al ingreso a la unidad corresponden a la internación previa del paciente.
- **Ciclo de vida de las alarmas:** los tiempos están en minutos del reloj simulado. «Activa» cuenta hasta el cierre o, si sigue activa, hasta el instante actual.
  Es un recuento: no califica cuánto tarda o dura una alarma.
- **Auditoría:** solo se agrega. La base impide modificar o borrar filas y cada registro guarda la huella (SHA-256) del anterior, de modo que una alteración hecha por fuera de la
  plataforma rompe la cadena y se detecta. Los eventos que detecta el motor (alarmas) están en la bitácora; en la auditoría quedan las acciones de las personas.
- **Procedencia:** la demora es el instante de recepción menos el de medición. En los datos de historia previa (se entregan al abrir la corrida) no se informa demora. Los tiempos
  «emitido» y «recibido» son segundos del reloj simulado.

**Configuración**
- El reloj avanza solo mientras está abierto MONITOREO CLINICO; en los otros modos la hora simulada queda detenida.
""")

    with st.expander("11. Alcance y limitaciones"):
        st.markdown("""
- Es una **plataforma de investigación y validación** (proyecto de tesis): los datos son simulados a partir de registros anonimizados y **no es un dispositivo médico**.
- Las lecturas e indicadores **apoyan** la observación clínica; no reemplazan el criterio profesional ni el diagnóstico.
- Las alarmas siguen la especificación `umbrales_validacion.csv`; las adaptaciones de NEWS2 a la UTI están documentadas y en revisión con el asesor.
- SOFA y APACHE II son **parciales** por los datos que no están en la base; se informa siempre su cobertura.
""")

# ==============================================================================
# MODO: MONITOREO CLÍNICO
# ==============================================================================
else:
    cama_foco = _sb_foco.selectbox("PACIENTE EN FOCO (VISTA MICRO)", camas_ocupadas if camas_ocupadas else [None],
                                   format_func=lambda c: "SIN PACIENTES" if c is None else box(c), key="cama_foco")


    def figura_senal(estadia_id, t_s, ventana_s=8.0):
        info = base.info_tramo(estadia_id)
        if info is None:
            return None, "Esta cama no tiene señal continua registrada."
        if t_s < 1.0:
            return None, "Inicie la simulación para ver la señal continua (el tramo comienza en el segundo 0)."
        try:
            tramo = RITMO.tramo(estadia_id, info["ruta"])
            datos = tramo.ventana(max(0.0, t_s - ventana_s), t_s)
        except Exception as error:
            return None, f"No se pudo leer la señal: {error}"
        colores = {"II": PA.COLOR_FC, "ABP": PA.COLOR_PA, "PLETH": PA.COLOR_SPO2}
        NOMBRE_CANAL = {"II": "ECG II", "ABP": "PA invasiva", "PLETH": "Pletismografía"}
        unidad = dict(zip(tramo.canales, tramo.unidades))
        fig = make_subplots(rows=len(datos), cols=1, shared_xaxes=True, vertical_spacing=0.04)
        for i, (canal, (t, y)) in enumerate(datos.items(), start=1):
            fig.add_trace(go.Scatter(x=t, y=y, mode="lines", line=dict(width=1.3, color=colores.get(canal.upper(), "#B4BCC8")),
                                     name=canal, connectgaps=False), row=i, col=1)
            fig.update_yaxes(title_text=f"{NOMBRE_CANAL.get(canal.upper(), canal)} [{unidad.get(canal, '')}]", gridcolor="#2A3342", color="#A3ADBD", row=i, col=1)
        fig.update_xaxes(gridcolor="#2A3342", color="#A3ADBD", title_text="tiempo [s]", row=len(datos), col=1)
        fig.update_layout(plot_bgcolor="#1A202B", paper_bgcolor="#1A202B", height=110 * len(datos) + 60,
                          margin=dict(t=10, b=10, l=10, r=10), showlegend=False)
        return fig, None


    def serie_seguimiento(estadia_id, t_s, ventana_s):
        """Seguimiento por segundo (fc_1s y presión arterial invasiva) de los últimos `ventana_s` s.
        Devuelve (tabla, origen). Con emisores y seguimiento activo viene del receptor (paquetes MON-nn/1s); con lectura directa
        de la base se calcula en el momento desde las mismas ondas, con las mismas funciones. Sin señal continua: (None, aviso)."""
        disp = SG.disponible(base_real, estadia_id)
        if disp is None or not (disp["ecg"] or disp["abp"]):
            return None, "Esta cama no tiene señal continua registrada: no hay seguimiento por segundo."
        t_ini = max(0.0, float(t_s) - ventana_s)
        if enlace is not None:
            if not enlace.seguimiento_s:
                return None, ("El seguimiento por segundo se recibe con EMISORES VIRTUALES > reproducción de la base y la casilla "
                              "«Seguimiento por segundo del monitor» activada.")
            filas = {v: base.serie(estadia_id, v, t_ini, t_s).dropna(subset=["valor"]).set_index("t_s")["valor"] for v in SG.VARIABLES_1S}
            return pd.DataFrame(filas).sort_index().reset_index().rename(columns={"index": "t_s"}), "recibido por el canal (salida MON-nn/1s)"
        segundos = np.arange(np.floor(t_ini) + 1, np.floor(t_s) + 1)
        filas = [dict(t_s=float(x), **SG.valores(RITMO, base_real, estadia_id, float(x))) for x in segundos]
        return pd.DataFrame(filas, columns=["t_s", *SG.VARIABLES_1S]), "calculado en la central desde las ondas (lectura directa de la base)"


    def figura_seguimiento(tabla, t_s, ventana_s):
        tiene_pa = bool(tabla["pa_inv_media_1s"].notna().any())
        fig = make_subplots(rows=2 if tiene_pa else 1, cols=1, shared_xaxes=True, vertical_spacing=0.08)
        fig.add_trace(go.Scatter(x=tabla["t_s"], y=tabla["fc_1s"], mode="lines", line=dict(width=1.5, color="#2ECC71"), name="FC [lpm]"), row=1, col=1)
        fig.update_yaxes(title_text="FC [lpm]", gridcolor="#2A3342", color="#A3ADBD", row=1, col=1)
        if tiene_pa:
            for var, color, nombre in (("pa_inv_sis_1s", PA.COLOR_PA, "sistólica"), ("pa_inv_media_1s", PA.COLOR_PA_SUAVE, "media"),
                                       ("pa_inv_dia_1s", "#922B21", "diastólica")):
                fig.add_trace(go.Scatter(x=tabla["t_s"], y=tabla[var], mode="lines", line=dict(width=1.3, color=color), name=nombre), row=2, col=1)
            fig.update_yaxes(title_text="PA invasiva [mmHg]", gridcolor="#2A3342", color="#A3ADBD", row=2, col=1)
        fig.update_xaxes(gridcolor="#2A3342", color="#A3ADBD", title_text="tiempo de simulación [s]", range=[max(0.0, t_s - ventana_s), max(t_s, 1.0)],
                         row=2 if tiene_pa else 1, col=1)
        fig.update_layout(plot_bgcolor="#1A202B", paper_bgcolor="#1A202B", height=(300 if tiene_pa else 170), margin=dict(t=10, b=10, l=10, r=10),
                          showlegend=tiene_pa, legend=dict(orientation="h", font=dict(color="#A3ADBD", size=10)))
        return fig


    def panel_seguimiento(estadia_id, t_s):
        """Seguimiento por segundo del monitor: último valor de cada segundo y su gráfico. Valores derivados de las ondas."""
        st.markdown("<span style='color:#A3ADBD; font-size:11px; font-weight:bold;'>SEGUIMIENTO POR SEGUNDO DEL MONITOR</span>", unsafe_allow_html=True)
        ventana = int(st.select_slider("Ventana del seguimiento", options=[60, 120, 300, 900], value=120, key="seg_ventana",
                                       format_func=lambda x: f"últimos {x} s" if x < 300 else f"últimos {x // 60} min", label_visibility="collapsed"))
        tabla, origen_seg = serie_seguimiento(estadia_id, t_s, ventana)
        if tabla is None:
            st.caption(origen_seg)
            return
        ult = {v: (tabla.dropna(subset=[v]).iloc[-1] if tabla[v].notna().any() else None) for v in SG.VARIABLES_1S}

        def lectura(var, decimales=0):
            f = ult[var]
            return ("—", "") if f is None else (f"{f[var]:.{decimales}f}", "" if t_s - f["t_s"] < 3 else f"hace {t_s - f['t_s']:.0f} s")
        fc_v, fc_h = lectura("fc_1s")
        ps, ph = lectura("pa_inv_sis_1s"), lectura("pa_inv_dia_1s")
        pm = lectura("pa_inv_media_1s")
        c1, c2 = st.columns(2)
        c1.markdown(f"<div class='metric-box' style='border-color: #2ECC71;'><p class='lcd-lbl'>FC cada segundo [lpm] <span style='color:#A3ADBD;'>{fc_h}</span></p>"
                    f"<p class='lcd-val' style='color:#2ECC71;'>{fc_v}</p></div>", unsafe_allow_html=True)
        pa_txt = f"{ps[0]}/{ph[0]} <span style='font-size:16px;color:#B4BCC8;'>[{pm[0]}]</span>"
        c2.markdown(f"<div class='metric-box' style='border-color: {PA.COLOR_PA};'><p class='lcd-lbl'>PA invasiva cada segundo [media] <span style='color:#A3ADBD;'>{ps[1]}</span></p>"
                    f"<p class='lcd-val' style='color:{PA.COLOR_PA};'>{pa_txt}</p></div>", unsafe_allow_html=True)
        if tabla[list(SG.VARIABLES_1S)].notna().any().any():
            st.plotly_chart(figura_seguimiento(tabla, t_s, ventana), use_container_width=True)
        else:
            st.caption("Todavía no hay valores en esta ventana.")


    def serie_fc(estadia_id, t_s, ventana_s=7200.0):
        """Serie de FC de la ventana (sólo datos hasta t_s). Se prefiere la serie minuto a minuto del monitor."""
        s = base.serie(estadia_id, "fc", t_s - ventana_s, t_s).dropna(subset=["valor"])
        minuto = s[s["fuente"] == "numericos"]
        return minuto if len(minuto) >= 8 else s


    def html_lectura_fc(lectura):
        filas = "".join(
            f"<p style='margin:0 0 7px 0; font-size:12px; color:#C6CDD7;'><span style='color:{c}; font-weight:bold;'>{rot}:</span> {txt}</p>"
            for rot, txt, c in lectura["puntos"])
        return (f"<div class='metric-box' style='border-color:{lectura['color']};'>"
                f"<p class='lcd-lbl'>Frecuencia cardíaca · evolución</p>"
                f"<p style='margin:4px 0 10px 0; font-size:16px; font-weight:bold; color:#EEF1F5;'>{lectura['resumen']}</p>"
                f"{filas}"
                f"</div>")


    def lectura_tendencia(s, t_s):
        """Resume una serie de la ventana: valor actual, valor al inicio (promedio de sus primeros 10 min) y variación."""
        s = s.dropna(subset=["valor"])
        if len(s) < 3:
            return None
        t0 = float(s["t_s"].iloc[0])
        inicio = float(s[s["t_s"] <= t0 + 600.0]["valor"].mean())
        actual = float(s["valor"].iloc[-1])
        return {"actual": actual, "inicio": inicio, "delta": actual - inicio, "vmin": float(s["valor"].min()),
                "vmax": float(s["valor"].max()), "n": len(s), "cobertura_min": (float(s["t_s"].iloc[-1]) - t0) / 60.0,
                "edad_s": t_s - float(s["t_s"].iloc[-1])}

    def panel_tendencias(estadia_id, snap, t_s, horas=2.0):
        """Panel con FC, PAM y SpO2 de las últimas horas: valor actual, valor al inicio de la ventana y variación.
        Solo describe el cambio (sube / baja según el signo); no lo califica."""
        var_pam = "pa_inv_media" if snap["pa_origen"] == "INV" else "pa_ni_media"
        series = [("FC", "lpm", "fc", PA.COLOR_FC), (f"PAM ({snap['pa_origen'] or '—'})", "mmHg", var_pam, PA.COLOR_PA),
                  ("SpO2", "%", "spo2", PA.COLOR_SPO2)]
        cols = st.columns(3)
        for col, (nombre, unidad, var, color) in zip(cols, series):
            lec = lectura_tendencia(base.serie(estadia_id, var, t_s - horas * 3600, t_s), t_s)
            if lec is None:
                col.markdown(f"<div class='metric-box' style='border-color:{color};'><p class='lcd-lbl'>{nombre} [{unidad}]</p>"
                             f"<p class='lcd-val' style='color:#A3ADBD;'>—</p>"
                             f"<p style='margin:4px 0 0 0; font-size:11px; color:#A3ADBD;'>Sin datos suficientes en las últimas {horas:g} h.</p></div>",
                             unsafe_allow_html=True)
                continue
            dif = round(lec["delta"])
            simbolo, texto = ("▲", "Subió") if dif > 0 else (("▼", "Bajó") if dif < 0 else ("►", "Sin variación"))
            unidad_dif = "puntos" if var == "spo2" else unidad
            col.markdown(
                f"<div class='metric-box' style='border-color:{color}; margin-bottom:6px;'>"
                f"<p class='lcd-lbl'>{nombre} [{unidad}]</p>"
                f"<p class='lcd-val' style='color:{color};'>{lec['actual']:.0f} <span style='font-size:20px;'>{simbolo}</span></p>"
                f"<p style='margin:4px 0 0 0; font-size:12px; color:#E2E6EC; font-weight:bold;'>{texto}"
                f"{'' if dif == 0 else f': {dif:+d} {unidad_dif}'}</p>"
                f"<p style='margin:2px 0 0 0; font-size:11px; color:#A3ADBD;'>Al inicio de la ventana: {lec['inicio']:.0f} &nbsp;|&nbsp; "
                f"mínimo {lec['vmin']:.0f} &nbsp;|&nbsp; máximo {lec['vmax']:.0f}</p></div>", unsafe_allow_html=True)


    ORIGEN_DATO = {"labevents": "Laboratorio", "chartevents": "Enfermería", "calculado": "Calculado", "numericos": "Monitor"}
    GRUPOS_CLINICOS = [("OXIGENACIÓN", [("pao2", "PaO2", "mmHg", 0), ("fio2", "FiO2", "%", 0), ("dispositivo_o2", "Dispositivo de O2", "", 0)]),
                       ("ESTADO GENERAL", [("gcs", "Glasgow total", "pts", 0), ("temperatura", "Temperatura", "°C", 1)]),
                       ("LABORATORIO", [("creatinina", "Creatinina", "mg/dL", 1), ("bilirrubina_total", "Bilirrubina total", "mg/dL", 1),
                                        ("plaquetas", "Plaquetas", "K/uL", 0)])]

    def tarjeta_clinica(clave, nombre, unidad, dec, d):
        """Tarjeta de una variable: último valor, su origen y de cuándo es. No lleva rangos de referencia: la interpretación
        queda a criterio de quien la revisa."""
        if d is None:
            return (f"<div class='metric-box' style='border-color:#56627A; opacity:0.55; margin-bottom:10px;'><p class='lcd-lbl'>{nombre}</p>"
                    f"<p class='lcd-val' style='color:#A3ADBD; font-size:22px;'>—</p>"
                    f"<p style='margin:4px 0 0 0; font-size:11px; color:#A3ADBD;'>Sin dato registrado</p></div>")
        es_texto = d.valor is None and d.texto
        valor = html.escape(str(d.texto).strip()) if es_texto else num(d.valor, dec)
        pie = f"{ORIGEN_DATO.get(d.fuente, d.fuente)} · {hace_txt(d.antiguedad_s)}" + ("" if d.vigente else " · dato antiguo")
        tam = "16px" if es_texto else "22px"
        return (f"<div class='metric-box' style='border-color:#6F7A8E; margin-bottom:10px;{'' if d.vigente else ' opacity:0.7;'}'>"
                f"<p class='lcd-lbl'>{nombre}</p>"
                f"<p class='lcd-val' style='color:#EEF1F5; font-size:{tam};'>{valor} <span style='font-size:12px; color:#A3ADBD;'>{unidad}</span></p>"
                f"<p style='margin:4px 0 0 0; font-size:11px; color:#A3ADBD;'>{pie}</p></div>")

    def panel_clinico(snap):
        """Panel de laboratorio y datos clínicos (último valor) agrupado por sistema, con el origen y la antigüedad de cada dato."""
        for titulo, variables in GRUPOS_CLINICOS:
            st.markdown(f"<span style='color:#8A94A6; font-size:10px; font-weight:bold; letter-spacing:1px;'>{titulo}</span>", unsafe_allow_html=True)
            cols = st.columns(3)
            for col, (clave, nombre, unidad, dec) in zip(cols, variables):
                col.markdown(tarjeta_clinica(clave, nombre, unidad, dec, snap["datos"].get(clave)), unsafe_allow_html=True)


    def texto_ultimo_laboratorio(ul):
        """Indicación informativa (no es una alarma): cuánto hace que se actualizó el laboratorio."""
        if ul is None:
            return "Laboratorio: sin resultados registrados en esta estadía."
        return (f"Última actualización de laboratorio: {hace_txt(ul['antiguedad_s'])} ({ul['nombre']}). "
                "Indicación para tener en cuenta al leer los valores de laboratorio.")

    def val_score(sc):
        return "—" if sc["valor"] is None else f"{'≥ ' if sc['minimo'] else ''}{sc['valor']}"


    def tarjeta_score(sc, tendencia=None):
        """Tarjeta de un indicador: valor, nivel, lectura corta, cobertura de componentes y confianza."""
        etiqueta = sc.get("etiqueta", "")
        maximo = f" / {sc['max']}" if sc.get("max") else ""
        return (f"<div class='metric-box' style='border-color:{sc['color']}; margin-bottom:8px; min-height:165px;'>"
                f"<p class='lcd-lbl'>{html.escape(sc['nombre'])}</p>"
                f"<p class='lcd-val' style='color:{sc['color']};'>{val_score(sc)}"
                f"<span style='font-size:11px; color:#A3ADBD; font-weight:normal;'> {html.escape(etiqueta)}{maximo}</span></p>"
                f"<p style='margin:2px 0 4px 0; font-size:11px; font-weight:bold; color:{sc['color']};'>{html.escape(sc['nivel'])}</p>"
                + (f"<p style='margin:0 0 4px 0; font-size:10px; font-weight:bold; color:{tendencia[1]};'>{html.escape(tendencia[0])}</p>"
                   if tendencia else "") +
                f"<p style='margin:0 0 4px 0; font-size:10px; color:#B4BCC8;'>{html.escape(sc['interpretacion'])}</p>"
                f"<p style='margin:0; font-size:9px; color:#8A94A6;'>componentes {sc['cobertura']} · confianza {sc['confianza']}</p></div>")


    CAMBIO_SOFA_S = 6 * 3600          # el SOFA de ahora se compara con el de 6 h antes
    ORDEN_SOFA = ["Respiratorio", "Coagulación", "Hígado", "Cardiovascular", "Neurológico", "Renal"]


    def puntos_sofa(sc):
        """{órgano: puntos o None} de un resultado SOFA (el órgano es lo que está antes del paréntesis)."""
        return {c["item"].split(" (")[0]: c["puntos"] for c in sc["componentes"]}


    def sofa_previo(estadia_id, t_s):
        """Puntos por órgano del SOFA de hace 6 h. Se calcula una vez por minuto simulado y se guarda en la sesión."""
        t0 = t_s - CAMBIO_SOFA_S
        cache = st.session_state.setdefault("cache_sofa_previo", {})
        clave = (estadia_id, int(t0 // 60))
        if clave not in cache:
            if len(cache) > 300:
                cache.clear()
            try:
                cache[clave] = puntos_sofa(SC.calcular(base, estadia_id, float(t0))["sofa"])
            except Exception:
                cache[clave] = None
        return cache[clave]


    def tendencia_sofa(sc, previo):
        """Texto y color de la tendencia del SOFA respecto de 6 h antes, sobre los órganos con puntos en ambos momentos.
        Es informativa: no genera alarma."""
        actual = puntos_sofa(sc)
        difs = {k: actual[k] - previo[k] for k in ORDEN_SOFA
                if previo and actual.get(k) is not None and previo.get(k) is not None}
        if not difs:
            return "sin datos de hace 6 h para comparar", SC.COLORES["gris"]
        delta = sum(difs.values())
        cambios = " · ".join(f"{k} {d:+d}" for k, d in difs.items() if d)
        if delta > 0:
            return f"↗ +{delta} respecto de hace 6 h ({cambios})", SC.COLORES["naranja" if delta >= 2 else "amarillo"]
        if delta < 0:
            return f"↘ {delta} respecto de hace 6 h ({cambios})", SC.COLORES["verde"]
        return "→ sin cambio respecto de hace 6 h", SC.COLORES["gris"]


    def texto_html(texto, color="#A3ADBD", tam=12):
        """Texto plano seguro (sin que Streamlit lo interprete como markdown: $, <, *, _ ...)."""
        return f"<div style='color:{color}; font-size:{tam}px; margin:2px 0;'>{html.escape(str(texto))}</div>"


    def tabla_html(df):
        """Tabla estática en HTML: no usa el componente de grilla de Streamlit, que se redibuja y se desarma
        dentro del fragmento que se actualiza cada segundo."""
        cab = "".join(f"<th style='text-align:left; padding:4px 8px; border-bottom:1px solid #56627A; color:#B4BCC8;'>{html.escape(str(c))}</th>"
                      for c in df.columns)
        cuerpo = "".join("<tr>" + "".join(f"<td style='padding:4px 8px; border-bottom:1px solid #2A3342; color:#E2E6EC; vertical-align:top;'>"
                                          f"{html.escape(str(v))}</td>" for v in fila) + "</tr>"
                         for fila in df.itertuples(index=False))
        return (f"<div style='overflow-x:auto; margin:4px 0 8px 0;'><table style='width:100%; border-collapse:collapse; font-size:12px;'>"
                f"<thead><tr>{cab}</tr></thead><tbody>{cuerpo}</tbody></table></div>")


    def mostrar_detalle(sc, previo=None):
        st.markdown(f"<p style='margin:8px 0 2px 0; font-size:12px; font-weight:bold; color:{sc['color']};'>"
                    f"{html.escape(sc['nombre'])}: {html.escape(val_score(sc))} · {html.escape(sc['nivel'])}</p>", unsafe_allow_html=True)
        st.markdown(texto_html(sc["interpretacion"]), unsafe_allow_html=True)
        con_puntos = any(c["puntos"] is not None for c in sc["componentes"])
        filas = []
        for c in sc["componentes"]:
            fila = {"Componente": c["item"], "Valor": c["valor"]}
            if con_puntos:
                fila["Puntos"] = "—" if c["puntos"] is None else str(c["puntos"])
            if previo is not None and sc["nombre"] == "SOFA parcial":
                antes = previo.get(c["item"].split(" (")[0])
                fila["Cambio (6 h)"] = "—" if c["puntos"] is None or antes is None else (f"{c['puntos'] - antes:+d}" if c["puntos"] != antes else "0")
            fila.update({"Dato": c["edad"], "Ventana": c["ventana"], "Observación": c["nota"]})
            filas.append(fila)
        st.markdown(tabla_html(pd.DataFrame(filas)), unsafe_allow_html=True)
        if sc["limitaciones"]:
            st.markdown(texto_html("Limitaciones: " + " · ".join(sc["limitaciones"])), unsafe_allow_html=True)


    DETALLES = {"NEWS2": ["news2"], "qSOFA": ["qsofa"], "SOFA parcial": ["sofa"], "APACHE II parcial": ["apache"],
                "Índice de shock": ["shock"]}


    def tablero_gravedad(ocupacion, t):
        """Una fila por cama ocupada con todos los indicadores, ordenada por NEWS2 (la más grave arriba)."""
        filas = []
        for cama, est in sorted(ocupacion.items()):
            if est is None:
                continue
            r = SC.calcular(base, est, t)
            filas.append({
                "Box": box(cama), "Paciente": base.descripcion(est)[:34],
                "NEWS2": val_score(r["news2"]), "Nivel NEWS2": r["news2"]["nivel"],
                "qSOFA": val_score(r["qsofa"]), "Índice de shock": val_score(r["shock"]),
                "SOFA ≥": val_score(r["sofa"]).replace("≥ ", ""), "APACHE II ≥": val_score(r["apache"]).replace("≥ ", ""),
                "Confianza": r["sofa"]["confianza"],
                "_n": -1 if r["news2"]["valor"] is None else r["news2"]["valor"], "_r": r})
        if not filas:
            st.info("No hay pacientes ingresados.")
            return
        filas.sort(key=lambda f: -f["_n"])
        validos = [f["_r"] for f in filas]
        news = [r["news2"]["valor"] for r in validos if r["news2"]["valor"] is not None]
        sofa = [r["sofa"]["valor"] for r in validos if r["sofa"]["valor"] is not None]
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("CAMAS CON NEWS2 ≥ 5", sum(1 for n in news if n >= 5))
        k2.metric("NEWS2 PROMEDIO", f"{np.mean(news):.1f}" if news else "—")
        k3.metric("CAMAS CON qSOFA POSITIVO", sum(1 for r in validos if (r["qsofa"]["valor"] or 0) >= 2))
        k4.metric("SOFA PARCIAL PROMEDIO (≥)", f"{np.mean(sofa):.1f}" if sofa else "—")
        tabla = pd.DataFrame([{k: v for k, v in f.items() if not k.startswith("_")} for f in filas])
        st.dataframe(tabla, hide_index=True, use_container_width=True, height=min(60 + 36 * len(tabla), 640))


    def vista_monitoreo():
        r = st.session_state.reloj
        t = CENTRAL.avanzar()               # suma el tiempo real al reloj y emite -> canal -> receptor hasta ese instante
        ocupacion = ocupacion_actual()

        # Se evalúan TODAS las camas en cada paso (aunque se esté mirando una sola), para que el
        # registro de alarmas no dependa de la vista que esté abierta.
        evaluaciones = {}
        for cama_i, est_i in ocupacion.items():
            if est_i is None:
                P.sincronizar_alarmas(corrida, cama_i, t, [])
            else:
                evaluaciones[cama_i] = evaluar_cama(est_i, t, True, cama_i)

        # Alarmas clínicas abiertas y sin reconocer por cama: parpadean hasta que se reconocen
        pendientes = PA.pendientes_por_cama(P.eventos(corrida))
        sonora_activa_vista, nivel_audible = PAS.audio_monitoreo(P, pendientes)   # reproduce el sonido si corresponde

        estado_reloj = "EN CURSO x%s" % r.velocidad if r.corriendo else ("FINALIZADA" if t >= r.t_max else "EN PAUSA (se inicia en CONFIGURACION)")
        st.markdown(EV.cabecera_reloj_html(st.session_state.get('hora_inicio_real', datetime.now().replace(microsecond=0)) + timedelta(seconds=float(t)),
                                       t, r.t_max, estado_reloj, origen), unsafe_allow_html=True)   # [visual] misma información, otro formato
        if not hasattr(st, "fragment") and r.corriendo:
            st.warning("Esta versión de Streamlit no actualiza sola la pantalla: actualice con F5 o use IR.")

        PAS.estado_en_monitoreo(sonora_activa_vista, nivel_audible)
        vista = st.radio("VISTA", [VISTA_GENERAL, VISTA_MICRO, VISTA_TABLERO],
                         horizontal=True, key="vista_mon", label_visibility="collapsed")

        # ---------------- Vista macro ----------------
        if vista == VISTA_GENERAL:
            cajas = sorted(ocupacion.items())
            orden_vista = st.radio("ORDEN DE LAS CAMAS", ["Por número de box", "Por prioridad de alarmas"], horizontal=True, key="orden_camas")
            if orden_vista == "Por prioridad de alarmas":
                info_orden = {}
                for cama_o, est_o in cajas:
                    if est_o is None:
                        info_orden[cama_o] = {"ocupada": False}
                        continue
                    _snap_o, alarmas_o, estado_o = evaluaciones[cama_o]
                    clin_o = reglas.principal_clinica(alarmas_o)
                    info_orden[cama_o] = {"ocupada": True, "estado": estado_o, "n_activas": len(alarmas_o),
                                          "sin_reconocer": clin_o is not None and pendientes.get(int(cama_o)) == clin_o["nivel"]}
                cajas = [(c, ocupacion[c]) for c in PA.orden_por_prioridad(info_orden)]
            for fila in range(3):
                cols = st.columns(5)
                for col_idx in range(5):
                    idx = fila * 5 + col_idx
                    if idx >= len(cajas):
                        continue
                    cama, estadia = cajas[idx]
                    if estadia is None:
                        cols[col_idx].markdown(f"""
                        <div style="background-color: #11151C; border: 1px dashed #3B465A; padding: 12px; border-radius: 4px; height: 120px; display: flex; align-items: center; justify-content: center;">
                            <span style="color:#56627A; font-size:12px; font-weight:bold;">{box(cama)} - DESOCUPADA</span>
                        </div>""", unsafe_allow_html=True)
                        continue
                    snap, alarmas, estado = evaluaciones[cama]
                    # [integración] La alarma clínica y la técnica se muestran por separado
                    clinica = reglas.principal_clinica(alarmas)
                    tec = reglas.tecnicas(alarmas)
                    ev = reglas.estado_valores(snap, base)
                    color = COLOR_ESTADO[estado]
                    trazo = "dashed" if estado == "REQUIERE REVISION" else "solid"
                    # Parpadea solo la alarma clínica que sigue sin reconocer; reconocida, el contorno queda fijo
                    reconocida = not (clinica is not None and pendientes.get(int(cama)) == clinica["nivel"])
                    pie = (f"<div style='color:{COLOR_ESTADO[clinica['nivel']]};'>{PA.marca_html(clinica['nivel'], reconocida)}{clinica['mensaje']}</div>" if clinica else "")
                    pie += etiqueta_tecnica(tec)
                    if not pie:
                        pie = f"<div style='color:#A3ADBD;'>{ETIQUETA_ESTADO['ESTABLE']}</div>"
                    d = snap["datos"]
                    sufijo_pa = f" {snap['pa_origen']}" if snap["pa_origen"] else ""
                    s_hr = serie_fc(estadia, t, VENTANA_TEND_S)
                    flecha_hr = " " + AF.flecha(AF.tendencia(s_hr["t_s"], s_hr["valor"], t)) if d['fc'] is not None and d['fc'].vigente else ""
                    n2 = SC.calcular(base, estadia, t, completo=False)["news2"]
                    linea_n2 = (f"NEWS2 {val_score(n2)} · {n2['nivel'].lower()}" if n2["valor"] is not None else "NEWS2 sin datos vigentes")
                    cols[col_idx].markdown(f"""
                    <div class="{PA.clase_parpadeo(clinica['nivel'], reconocida) if clinica else ''}" style="background-color: #1A202B; border: 1px {trazo} {color}; border-top: 3px {trazo} {color}; padding: 10px; border-radius: 2px;">
                        <div style="display: flex; justify-content: space-between; border-bottom: 1px solid #2A3342; padding-bottom: 5px;">
                            <span style="font-weight:bold; color:#EEF1F5; font-size:11px;">{box(cama)}</span>
                            <span style="color:#A3ADBD; font-size:9px;">{snap['diagnostico'][:22]}</span>
                        </div>
                        <div style="margin-top: 8px; display: grid; grid-template-columns: 1fr 1fr; gap: 4px;">
                            {valor_html('FC', mostrar(snap['fc'], ev['fc']), '#2ECC71', d['fc'], flecha_hr)}
                            {valor_html('PAM', mostrar(snap['pam'], ev['pam']), PA.COLOR_PA, d['pa'], sufijo_pa)}
                            {valor_html('SpO2', mostrar(snap['spo2'], ev['spo2']), '#3498DB', d['spo2'])}
                            {valor_html('FR', mostrar(snap['fr'], ev['fr']), PA.COLOR_FR, d['fr'])}
                        </div>
                        <div style="margin-top: 6px; font-size: 9px; font-weight: bold; text-align: center;">{pie}</div>
                        <div style="margin-top: 3px; font-size: 9px; color: {n2['color']}; text-align: center;">{linea_n2}</div>
                    </div>""", unsafe_allow_html=True)
            return

        # ---------------- Tablero de gravedad ----------------
        if vista == VISTA_TABLERO:
            st.markdown("<span style='color:#A3ADBD; font-size:11px; font-weight:bold;'>INDICADORES CLÍNICOS DE TODAS LAS CAMAS (ordenado por NEWS2)</span>",
                        unsafe_allow_html=True)
            tablero_gravedad(ocupacion, t)
            return

        # ---------------- Vista micro ----------------
        cama = st.session_state.get("cama_foco")
        estadia = ocupacion.get(cama) if cama is not None else None
        if estadia is None:
            st.info("Seleccione un paciente en la barra lateral.")
            return
        snap, alarmas, estado = evaluaciones[cama]
        st.markdown(f"<h3 style='color:#FFF; font-weight:300; font-size: 16px;'>MONITOR INDIVIDUAL | "
                    f"<span style='color:#3498DB;'>{box(cama)}</span> | {snap['diagnostico']} | "
                    f"<span style='color:{COLOR_ESTADO[estado] if estado != 'ESTABLE' else '#2ECC71'};'>{estado}</span></h3>",
                    unsafe_allow_html=True)
        d = snap["datos"]
        ev = reglas.estado_valores(snap, base)
        # [integración] Lista de avisos activos: alarmas clínicas (color de su nivel) y fallas técnicas (cian)
        avisos = "".join(f"<span style='color:{COLOR_ESTADO[a['nivel']]}; font-weight:bold; margin-right:12px;'>{a['mensaje']}</span>"
                         for a in alarmas if not reglas.es_tecnica(a))
        avisos += "".join(f"<span style='background-color:{COLOR_TECNICO}; color:#000; font-weight:bold; padding:2px 6px; "
                          f"border-radius:2px; margin-right:8px;'>{a['mensaje'].replace('[REVISAR] ', '')}</span>"
                          for a in reglas.tecnicas(alarmas))
        if avisos:
            st.markdown(f"<div style='font-size:11px; margin-bottom:10px;'>{avisos}</div>", unsafe_allow_html=True)
        if enlace is not None:
            est_disp = base.estado_dispositivos(t, cama)
            if not est_disp.empty:
                st.markdown("<div style='margin-bottom:8px;'><span style='color:#A3ADBD; font-size:10px; font-weight:bold; margin-right:8px;'>"
                            f"DISPOSITIVOS DE LA CAMA</span>{chips_dispositivos(est_disp)}</div>", unsafe_allow_html=True)
        desc = snap.get("peor_descartados", {})
        nota = lambda k: f" ({desc[k]} desc.)" if desc.get(k) else ""
        s_fc = serie_fc(estadia, t)
        tend_fc = AF.tendencia(s_fc["t_s"], s_fc["valor"], t)
        if tend_fc is not None and d["fc"] is not None and d["fc"].vigente and ev["fc"] == reglas.VALIDO:
            linea_tend = (f"<p style='margin:2px 0 0 0; font-size:11px; color:#B4BCC8;'>{AF.flecha(tend_fc)} "
                          f"{tend_fc['pendiente_h']:+.0f} lpm/h (1 h)</p>")
        else:
            linea_tend = ""
        c1, c2, c3, c4 = st.columns(4)
        pa_txt = (f"{mostrar(snap['pas'], ev['pas'])}/{mostrar(snap['pad'], ev['pad'])} "
                  f"<span style='font-size:16px;color:#B4BCC8;'>[{mostrar(snap['pam'], ev['pam'])}]</span>")
        c1.markdown(f"<div class='metric-box' style='border-color: #2ECC71;'><p class='lcd-lbl'>Frecuencia cardíaca [lpm]</p><p class='lcd-val' style='color:#2ECC71;'>{mostrar(snap['fc'], ev['fc'])}</p><p style='margin:0; font-size:9px; color:#A3ADBD;'>Máx 8 h: {num(snap['peor_fc'])}{nota('fc')} {hace(d['fc'].antiguedad_s) if d['fc'] else ''}</p>{linea_tend}</div>", unsafe_allow_html=True)
        c2.markdown(f"<div class='metric-box' style='border-color: {PA.COLOR_PA};'><p class='lcd-lbl'>Presión arterial [media] {snap['pa_origen'] or ''}</p><p class='lcd-val' style='color:{PA.COLOR_PA};'>{pa_txt}</p><p style='margin:0; font-size:9px; color:#A3ADBD;'>Mín 8 h: {num(snap['peor_pam'])}{nota('pam')} {hace(d['pa'].antiguedad_s) if d['pa'] else ''}</p></div>", unsafe_allow_html=True)
        c3.markdown(f"<div class='metric-box' style='border-color: #3498DB;'><p class='lcd-lbl'>SpO2 [%]</p><p class='lcd-val' style='color:#3498DB;'>{mostrar(snap['spo2'], ev['spo2'])}</p><p style='margin:0; font-size:9px; color:#A3ADBD;'>Mín 8 h: {num(snap['peor_spo2'])}{nota('spo2')} {hace(d['spo2'].antiguedad_s) if d['spo2'] else ''}</p></div>", unsafe_allow_html=True)
        c4.markdown(f"<div class='metric-box' style='border-color: {PA.COLOR_FR};'><p class='lcd-lbl'>Frecuencia respiratoria [rpm]</p><p class='lcd-val' style='color:{PA.COLOR_FR};'>{mostrar(snap['fr'], ev['fr'])}</p><p style='margin:0; font-size:9px; color:#A3ADBD;'>{hace(d['fr'].antiguedad_s) if d['fr'] else ''}</p></div>", unsafe_allow_html=True)

        # ---- Seguimiento por segundo del monitor
        panel_seguimiento(estadia, t)

        # ---- Lectura de la FC (izquierda) y señal continua del tramo (derecha)
        # [integración] La lectura solo recibe valores válidos: un 0 o un valor imposible no se interpreta como clínico.
        valido = lambda k: ev.get(k) == reglas.VALIDO
        lectura = AF.leer_fc(
            snap["fc"] if valido("fc") else None, bool(d["fc"] and d["fc"].vigente and valido("fc")),
            hace(d["fc"].antiguedad_s) if d["fc"] else "", tend_fc if valido("fc") else None)
        col_lect, col_ondas = st.columns([2, 3])
        with col_lect:
            st.markdown(html_lectura_fc(lectura), unsafe_allow_html=True)
        with col_ondas:
            st.markdown("<span style='color:#A3ADBD; font-size:11px; font-weight:bold;'>SEÑAL CONTINUA (125 Hz) · ÚLTIMOS 8 s</span>", unsafe_allow_html=True)
            fig, aviso = figura_senal(estadia, t)
            if fig:
                st.plotly_chart(fig, use_container_width=True)
            else:
                st.caption(aviso)

        # ---- Indicadores clínicos
        st.markdown("<hr style='border-color: #2A3342;'>", unsafe_allow_html=True)
        st.markdown("<span style='color:#A3ADBD; font-size:11px; font-weight:bold;'>INDICADORES CLÍNICOS</span>",
                    unsafe_allow_html=True)
        res = SC.calcular(base, estadia, t)
        orden = ["news2", "qsofa", "shock", "sofa", "apache"]
        # Cada bloque está protegido: si un indicador falla se avisa en pantalla y el resto de la vista sigue armada.
        previo_sofa = sofa_previo(estadia, t)
        for fila in (orden[:3], orden[3:]):
            for col, clave in zip(st.columns(3), fila):
                try:
                    tend = tendencia_sofa(res["sofa"], previo_sofa) if clave == "sofa" else None
                    col.markdown(tarjeta_score(res[clave], tend), unsafe_allow_html=True)
                except Exception as error:
                    col.warning(f"No se pudo mostrar «{clave}»: {error}")
        detalle = st.radio("Detalle del indicador", list(DETALLES), horizontal=True, key="detalle_score",
                           label_visibility="collapsed")
        for clave in DETALLES[detalle]:
            try:
                mostrar_detalle(res[clave], previo_sofa)
            except Exception as error:
                st.warning(f"No se pudo mostrar el detalle de «{clave}»: {error}")
        if res["descartes"]:
            st.markdown(texto_html("Datos descartados por estar fuera de rango fisiológico (posible error de carga o de unidad): "
                                   + "; ".join(res["descartes"])), unsafe_allow_html=True)
        st.markdown("<hr style='border-color: #2A3342;'>", unsafe_allow_html=True)

        st.markdown("<span style='color:#A3ADBD; font-size:11px; font-weight:bold;'>TENDENCIA (ÚLTIMAS 2 h)</span>", unsafe_allow_html=True)
        panel_tendencias(estadia, snap, t)

        st.markdown("<span style='color:#A3ADBD; font-size:11px; font-weight:bold;'>LABORATORIO Y DATOS CLÍNICOS (ÚLTIMO VALOR)</span>", unsafe_allow_html=True)
        panel_clinico(snap)
        st.caption(texto_ultimo_laboratorio(base.ultimo_laboratorio(estadia, t)))
        st.markdown("<hr style='border-color: #2A3342;'>", unsafe_allow_html=True)

        with st.container():
            st.markdown("<span style='color:#A3ADBD; font-size:11px; font-weight:bold;'>ALARMAS DE LA CAMA</span>", unsafe_allow_html=True)
            ev = P.eventos(corrida, cama)
            if ev.empty:
                st.caption("Sin alarmas registradas en esta simulación.")
            else:
                vista_ev = ev.assign(inicio=pd.to_numeric(ev["t_inicio_s"], errors="coerce").round(0),
                                     fin=pd.to_numeric(ev["t_fin_s"], errors="coerce").round(0))[
                    ["evento_id", "nivel", "regla", "inicio", "fin", "reconocido_por"]]
                st.dataframe(vista_ev, hide_index=True, use_container_width=True)
                pendientes = ev[ev["reconocido_por"].isna()]
                if not pendientes.empty and not puede_ack:
                    st.caption(RO.mensaje_negado(operador, "reconocer_alarma"))
                elif not pendientes.empty:
                    with st.form("form_ack"):
                        sel = st.selectbox("Alarma a reconocer", pendientes["evento_id"].tolist(),
                                           format_func=lambda i: f"#{i} {pendientes.set_index('evento_id').loc[i, 'regla']}")
                        if st.form_submit_button("RECONOCER ALARMA"):
                            P.reconocer(int(sel), operador, t)
                            st.rerun()


    if hasattr(st, "fragment"):
        # Frecuencia constante: si cambia entre ejecuciones (pausa/inicio) Streamlit recrea el fragmento
        # y la pantalla parpadea. Con el reloj en pausa el ciclo sólo vuelve a dibujar el mismo instante.
        st.fragment(run_every=1.0)(vista_monitoreo)()
    else:
        vista_monitoreo()
