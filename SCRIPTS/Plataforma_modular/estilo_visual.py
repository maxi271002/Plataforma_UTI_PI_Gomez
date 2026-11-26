# -*- coding: utf-8 -*-
"""
estilo_visual.py — Aspecto de la central (paleta, tipografía, navegación y pantalla de ingreso).

Por qué existe: concentra en un solo lugar lo que es SOLO apariencia, para que el rediseño visual no toque la lógica de
Interfaz_uti_db.py. Acá no se lee la base, no se evalúan reglas, no se registran eventos y no se cambia el estado de la sesión:
solo se devuelven textos (hoja de estilo y fragmentos HTML) que la interfaz dibuja.

Qué NO cambia:
  * Los colores de las alarmas (rojo, amarillo y cian) y su parpadeo siguen en presentacion_alarmas.py (IEC 60601-1-8).
  * Los controles son los mismos (mismas claves, mismas opciones, mismo orden): la hoja de estilo solo cambia cómo se ven.
    El selector de modo de la barra lateral se ve como un menú y el selector de vista del monitoreo como pestañas, pero
    siguen siendo los mismos st.radio de antes.
"""
import math

# ----------------------------------------------------------------- paleta (fondos y textos neutros; sin rojo, amarillo ni cian)
FONDO = "#11151C"            # fondo general
SUPERFICIE = "#1A202B"       # tarjetas, gráficos y paneles
SUPERFICIE_2 = "#151A23"     # bloques secundarios
BORDE = "#2A3342"            # bordes suaves y grillas
BORDE_FUERTE = "#3B465A"     # bordes de controles
TEXTO = "#EEF1F5"            # texto principal
TEXTO_SUAVE = "#A3ADBD"      # rótulos y texto secundario
ACENTO = "#8E9BE0"           # selección, foco y botón principal (índigo; no es color de alarma)
LATERAL = "#0C0F14"          # barra lateral
LATERAL_TEXTO = "#9AA4B5"
LATERAL_ACTIVO = "#1F2633"
LATERAL_BORDE = "#313B4D"

FUENTE = "'IBM Plex Sans', 'Segoe UI', system-ui, sans-serif"

# Equivalencias de los grises anteriores (fondo negro) con la paleta nueva. Las usa la interfaz solo dentro de estilos.
EQUIVALENCIAS = {
    "#0A0A0A": FONDO, "#0F0F0F": LATERAL, "#121212": SUPERFICIE, "#1A1A1A": SUPERFICIE_2, "#222": BORDE, "#2A2A2A": BORDE,
    "#333": BORDE_FUERTE, "#444": "#56627A", "#555": "#6F7A8E", "#666": "#8A94A6", "#777": TEXTO_SUAVE, "#888": TEXTO_SUAVE,
    "#A0A0A0": "#B4BCC8", "#AAA": "#B4BCC8", "#BBB": "#C6CDD7", "#D4D4D4": TEXTO, "#DDD": "#E2E6EC", "#EEE": TEXTO,
}


def css_tema():
    """Hoja de estilo del tema. Se agrega DESPUÉS de la hoja original, así que solo pisa apariencia."""
    # Streamlit arma el st.radio de forma distinta según la versión (cambia el anidamiento y los atributos). Lo único que se
    # mantiene en todas es: cada opción es un <label> dentro de [role=radiogroup], tiene un <input type=radio> y el texto va en
    # un stMarkdownContainer. Los selectores se apoyan solo en eso, así valen para cualquier versión.
    OPT = '[role="radiogroup"] label'                                                  # una opción del st.radio
    SEL = '[role="radiogroup"] label:has(input:checked)'                               # la opción elegida
    CIRC = ('[role="radiogroup"] label div:not([data-testid="stMarkdownContainer"])'   # el círculo: lo que no es texto
            ':not(:has([data-testid="stMarkdownContainer"])):not([data-testid="stMarkdownContainer"] *)')
    MENU = '[data-testid="stSidebar"] .stElementContainer:not(.st-key-origen_datos)'    # menú de modos de la barra lateral
    SEG = '[data-testid="stMain"] .stElementContainer:not(.st-key-vista_mon)'                # todo st.radio horizontal del área principal
    return f"""
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@300;400;500;600&display=swap');
html, body, .stApp, [data-testid="stAppViewContainer"], [data-testid="stHeader"], [data-testid="stMain"], .main {{
    background-color: {FONDO} !important; }}
.stApp {{ color: {TEXTO}; font-family: {FUENTE}; }}
.stApp p, .stApp label, .stApp li, .stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp button, .stApp input, .stApp textarea,
.stApp [data-baseweb="select"] {{ font-family: {FUENTE}; }}
.stApp h1, .stApp h2, .stApp h3 {{ color: {TEXTO}; letter-spacing: 0; }}
.stApp .lcd-val, .stApp .lcd-text, .stApp .lcd-val * {{ font-family: 'Consolas', 'IBM Plex Mono', monospace; }}
.block-container {{ padding-top: 2.2rem; }}

/* ---------- barra lateral ---------- */
/* Botón para volver a desplegar la barra lateral si se pliega. En las versiones recientes de Streamlit vive dentro de la barra
   superior (stToolbar), que la hoja original oculta entera: se muestra SOLO ese botón; el menú y Deploy siguen ocultos. */
[data-testid="stHeader"] [data-testid="stToolbar"]:has([data-testid="stExpandSidebarButton"]) {{ display: flex !important; }}
[data-testid="stHeader"] [data-testid="stToolbar"] > :not(:has([data-testid="stExpandSidebarButton"])):not([data-testid="stExpandSidebarButton"]) {{
    display: none !important; }}
[data-testid="stExpandSidebarButton"], [data-testid="stSidebarCollapsedControl"] {{ display: flex !important; visibility: visible !important; }}
[data-testid="stExpandSidebarButton"] button, [data-testid="stSidebarCollapsedControl"] button, button[data-testid="stExpandSidebarButton"] {{
    background: {SUPERFICIE} !important; border: 1px solid {BORDE_FUERTE} !important; border-radius: 4px; min-width: 40px; min-height: 40px; color: {TEXTO}; }}
[data-testid="stSidebar"] {{ background-color: {LATERAL} !important; border-right: 1px solid {LATERAL_BORDE}; }}
[data-testid="stSidebar"] p, [data-testid="stSidebar"] label {{ color: {LATERAL_TEXTO}; }}
[data-testid="stSidebar"] hr {{ border-color: {LATERAL_BORDE} !important; }}
[data-testid="stSidebar"] [data-testid="stAlert"] {{ background: {LATERAL_ACTIVO}; border: 1px solid {LATERAL_BORDE}; }}
[data-testid="stSidebar"] [data-testid="stAlert"] p {{ color: #F4F5F7; font-weight: 600; font-size: 13px; }}
/* Selector de MODO DE OPERACION como menú (mismo st.radio; el origen de datos queda como estaba) */
{MENU} [data-testid="stWidgetLabel"] p {{ font-size: 11px; font-weight: 600; letter-spacing: .08em; color: {LATERAL_TEXTO}; }}
{MENU} [role="radiogroup"] {{ gap: 2px !important; flex-direction: column; width: 100%; }}
[data-testid="stSidebar"] .stElementContainer:has([data-testid="stRadio"]) {{ width: 100% !important; }}
[data-testid="stSidebar"] [data-testid="stRadio"], [data-testid="stSidebar"] [data-testid="stRadioGroup"] {{ width: 100%; }}
[data-testid="stSidebar"] {OPT} {{ display: flex !important; }}
{MENU} [role="radiogroup"] > :is(div, label) {{ width: 100%; }}
{MENU} {OPT} {{ margin: 0 !important; padding: 9px 12px; min-height: 40px; width: 100%; box-sizing: border-box; border-radius: 4px;
    border-left: 3px solid transparent; cursor: pointer; align-items: center; }}
{MENU} {CIRC} {{ display: none !important; }}
{MENU} {OPT} p {{ font-size: 13px; letter-spacing: .02em; color: {LATERAL_TEXTO}; }}
{MENU} {OPT}:hover {{ background: {LATERAL_ACTIVO}; }}
{MENU} {SEL} {{ background: {LATERAL_ACTIVO}; border-left-color: {ACENTO}; }}
{MENU} {SEL} p {{ color: #F4F5F7; font-weight: 600; }}

/* ---------- selector de VISTA del monitoreo como pestañas (mismo st.radio, clave vista_mon) ---------- */
.st-key-vista_mon [role="radiogroup"] {{ gap: 0 !important; border-bottom: 1px solid {BORDE}; flex-wrap: wrap; }}
.st-key-vista_mon {OPT} {{ margin: 0 0 -1px 0 !important; padding: 12px 18px; min-height: 44px; cursor: pointer;
    border-bottom: 2px solid transparent; align-items: center; }}
.st-key-vista_mon {CIRC} {{ display: none !important; }}
.st-key-vista_mon {OPT} p {{ font-size: 13px; font-weight: 500; letter-spacing: .04em; color: {TEXTO_SUAVE}; }}
.st-key-vista_mon {OPT}:hover p {{ color: {TEXTO}; }}
.st-key-vista_mon {SEL} {{ border-bottom-color: {ACENTO}; }}
.st-key-vista_mon {SEL} p {{ color: {TEXTO}; font-weight: 600; }}

/* ---------- selectores cortos como control segmentado (mismos st.radio) ---------- */
{SEG} [role="radiogroup"] {{ gap: 0 !important; border: 1px solid {BORDE_FUERTE}; border-radius: 4px; overflow: hidden; width: fit-content; }}
{SEG} [role="radiogroup"] > :is(div, label) + :is(div, label) {{ border-left: 1px solid {BORDE_FUERTE}; }}
{SEG} {OPT} {{ margin: 0 !important; padding: 8px 14px; min-height: 36px; cursor: pointer; align-items: center; }}
{SEG} {CIRC} {{ display: none !important; }}
{SEG} {OPT} p {{ font-size: 12px; color: {TEXTO_SUAVE}; }}
{SEG} {SEL} {{ background: {LATERAL_ACTIVO}; }}
{SEG} {SEL} p {{ color: {TEXTO}; font-weight: 600; }}

/* ---------- ORIGEN DE LOS DATOS como control segmentado (mismo st.radio, clave origen_datos) ---------- */
.st-key-origen_datos [role="radiogroup"] {{ gap: 0 !important; flex-direction: row !important; align-items: stretch !important; border: 1px solid {LATERAL_BORDE};
    border-radius: 4px; overflow: hidden; }}
.st-key-origen_datos [role="radiogroup"] > :is(div, label) {{ flex: 1 1 0; display: flex; }}
.st-key-origen_datos [data-testid="stRadio"], .st-key-origen_datos [data-testid="stRadio"] > div {{ width: 100%; }}
.st-key-origen_datos [role="radiogroup"] > :is(div, label) + :is(div, label) {{ border-left: 1px solid {LATERAL_BORDE}; }}
.st-key-origen_datos {OPT} {{ margin: 0 !important; align-items: center; padding: 10px 6px; min-height: 40px; width: 100%; height: 100%; box-sizing: border-box;
    justify-content: center; text-align: center; cursor: pointer; }}
.st-key-origen_datos {CIRC} {{ display: none !important; }}
.st-key-origen_datos {OPT} p {{ font-size: 11px; font-weight: 500; color: {LATERAL_TEXTO}; }}
.st-key-origen_datos {SEL} {{ background: {LATERAL_ACTIVO}; }}
.st-key-origen_datos {SEL} p {{ color: #F4F5F7; font-weight: 600; }}

/* ---------- cabecera del reloj de simulación ---------- */
.cab-reloj {{ display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between; gap: 10px 32px; margin: 0 0 6px; }}
.cab-reloj .rot {{ font-size: 11px; font-weight: 500; letter-spacing: .08em; text-transform: uppercase; color: {TEXTO_SUAVE}; }}
.cab-reloj .hora {{ font-size: 24px; font-weight: 500; color: {TEXTO}; font-variant-numeric: tabular-nums; }}
.cab-reloj .barra {{ height: 4px; background: {BORDE}; border-radius: 2px; overflow: hidden; margin: 8px 0 6px; }}
.cab-reloj .barra > div {{ height: 100%; background: {ACENTO}; }}
.cab-reloj .pie {{ display: flex; justify-content: space-between; gap: 16px; font-size: 12px; color: {TEXTO_SUAVE}; }}

/* ---------- pestañas (st.tabs) con subrayado ---------- */
.stTabs [data-baseweb="tab-list"] {{ background-color: transparent !important; border-bottom: 1px solid {BORDE} !important; gap: 0; }}
.stTabs [data-baseweb="tab"] {{ background-color: transparent !important; border: none !important; padding: 12px 18px !important;
    min-height: 44px; }}
.stTabs [aria-selected="true"] {{ background-color: transparent !important; border-top: none !important; }}
.stTabs [data-baseweb="tab-highlight"] {{ background-color: {ACENTO} !important; height: 2px; }}
.stTabs [data-baseweb="tab-border"] {{ background-color: transparent !important; }}
.stTabs [data-baseweb="tab-list"] button p {{ font-size: 13px !important; font-weight: 500 !important; color: {TEXTO_SUAVE} !important;
    letter-spacing: .04em !important; }}
.stTabs [aria-selected="true"] p {{ color: {TEXTO} !important; font-weight: 600 !important; }}

/* ---------- controles ---------- */
.stButton > button, .stDownloadButton > button, [data-testid="stFormSubmitButton"] > button {{
    min-height: 44px; border-radius: 4px; border: 1px solid {BORDE_FUERTE}; background: {SUPERFICIE}; color: {TEXTO};
    font-weight: 500; }}
.stButton > button:hover, .stDownloadButton > button:hover {{ border-color: {ACENTO}; color: {TEXTO}; }}
[data-testid="stFormSubmitButton"] > button {{ background: {ACENTO}; border-color: {ACENTO}; color: {LATERAL}; font-weight: 600; }}
[data-testid="stFormSubmitButton"] > button:hover {{ filter: brightness(1.08); color: {LATERAL}; }}
[data-testid="stForm"] {{ border: 1px solid {BORDE}; border-radius: 6px; background: {SUPERFICIE}; padding: 20px 22px; }}
[data-baseweb="select"] > div, [data-baseweb="input"], [data-baseweb="input"] > div, .stTextInput input, .stNumberInput input,
.stTextArea textarea {{ background-color: {FONDO} !important; border-color: {BORDE_FUERTE} !important; color: {TEXTO}; }}
*:focus-visible {{ outline: 2px solid {ACENTO} !important; outline-offset: 2px; }}
.metric-box {{ background-color: {SUPERFICIE}; border-radius: 4px; }}
[data-testid="stMetric"] {{ background: {SUPERFICIE}; border: 1px solid {BORDE}; border-radius: 6px; padding: 14px 16px; }}
[data-testid="stMetricLabel"] p {{ color: {TEXTO_SUAVE}; font-size: 12px; }}
[data-testid="stExpander"] details {{ border: 1px solid {BORDE}; border-radius: 6px; background: {SUPERFICIE}; }}
[data-testid="stDataFrame"] {{ border: 1px solid {BORDE}; border-radius: 6px; }}
hr {{ border-color: {BORDE} !important; }}

/* ---------- pantalla de ingreso ---------- */
.ingreso-panel {{ background: {LATERAL}; border: 1px solid {LATERAL_BORDE}; border-radius: 6px; min-height: 72vh; box-sizing: border-box;
    padding: 56px; display: flex; flex-direction: column; justify-content: space-between; gap: 40px; color: #F4F5F7; }}
.ingreso-panel .sup {{ font-size: 13px; font-weight: 500; letter-spacing: .08em; text-transform: uppercase; color: {LATERAL_TEXTO}; }}
.ingreso-panel h1 {{ margin: 0; padding: 0; font-size: 52px; line-height: 1.06; font-weight: 600; color: #F4F5F7 !important;
    max-width: 560px; letter-spacing: -0.01em; }}
.ingreso-cab {{ margin: 12vh 0 18px; }}
.ingreso-cab h2 {{ margin: 0 0 6px; padding: 0; font-size: 22px; font-weight: 600; color: {TEXTO} !important; }}
.ingreso-cab p {{ margin: 0; font-size: 14px; color: {TEXTO_SUAVE}; }}
@media (max-width: 900px) {{ .ingreso-panel {{ min-height: 0; padding: 32px; }} .ingreso-panel h1 {{ font-size: 36px; }}
    .ingreso-cab {{ margin-top: 24px; }} }}
"""


def _traza_ecg(ancho=800, alto=90, segundos=6.4, fs=125, paso=2, fc=72):
    """Trazo decorativo de ECG (no son datos de ningún paciente)."""
    periodo = 60.0 / fc
    g = lambda x, m, s: math.exp(-((x - m) / s) ** 2)
    pts = []
    for i in range(0, int(segundos * fs) + 1, paso):
        t = i / fs
        ph = (t % periodo) / periodo
        v = (0.12 * g(ph, 0.14, 0.035) - 0.14 * g(ph, 0.27, 0.010) + 1.0 * g(ph, 0.30, 0.012)
             - 0.22 * g(ph, 0.33, 0.012) + 0.26 * g(ph, 0.58, 0.060))
        pts.append(f"{t / segundos * ancho:.1f},{alto * 0.68 - v * alto * 0.55:.1f}")
    return " ".join(pts)


def panel_ingreso_html():
    """Panel izquierdo de la pantalla de ingreso (solo texto y un trazo decorativo)."""
    return (f"<div class='ingreso-panel'><div class='sup'>Terapia intensiva</div>"
            f"<h1>Sistema Central de Monitoreo</h1>"
            f"<svg viewBox='0 0 800 90' preserveAspectRatio='none' style='width:100%; height:90px; display:block;' aria-hidden='true'>"
            f"<polyline points='{_traza_ecg()}' fill='none' stroke='{ACENTO}' stroke-width='1.5' stroke-linejoin='round' opacity='0.75'/>"
            f"</svg></div>")


def encabezado_ingreso_html():
    """Título del formulario de ingreso."""
    return ("<div class='ingreso-cab'><h2>Ingresar</h2><p>Acceso restringido a personal autorizado</p></div>")


def cabecera_reloj_html(hora, t, t_max, estado, origen):
    """Hora simulada, avance de la corrida, estado del reloj y origen de los datos (los mismos datos que la línea anterior)."""
    pct = 0.0 if not t_max else max(0.0, min(100.0, 100.0 * float(t) / float(t_max)))
    return (f"<div class='cab-reloj'><div><span class='rot'>Hora simulada</span><br><span class='hora lcd-text'>{hora:%d/%m/%Y %H:%M:%S}</span></div>"
            f"<div style='flex:0 1 520px; min-width:280px;'><div class='pie'><span>t = {t:.0f} s de {t_max:.0f} s</span><span>{estado}</span></div>"
            f"<div class='barra'><div style='width:{pct:.1f}%;'></div></div>"
            f"<div class='pie'><span></span><span>ORIGEN: {origen}</span></div></div></div>")


def titulo_lateral_html():
    """Cabecera de la barra lateral."""
    return (f"<div style='margin:4px 0 10px;'><div style='font-size:11px; font-weight:500; letter-spacing:.08em; text-transform:uppercase; "
            f"color:{LATERAL_TEXTO};'>Terapia intensiva</div><div style='font-size:20px; font-weight:600; line-height:1.2; color:#F4F5F7;'>"
            f"Sistema Central de Monitoreo</div></div>")
