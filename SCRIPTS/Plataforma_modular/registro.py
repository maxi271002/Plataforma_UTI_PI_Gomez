# -*- coding: utf-8 -*-
"""
registro.py — Registro y trazabilidad de la central (sin dependencias de Streamlit).

Reúne lo que la plataforma registra y lo presenta de cinco maneras:

  1. bitacora(...)           registro cronológico único de la unidad: alarmas, eventos técnicos y de calidad de datos, y acciones
                             del operador (ingresos, egresos, reconocimientos, dotación, equipos, sesiones).
  2. linea_de_tiempo(...)    recorrido de una cama desde el ingreso hasta el instante actual: ingreso, laboratorio, puntajes,
                             alarmas, eventos de calidad y órdenes.
  3. ciclo_alarmas(...)      cada alarma con su instante de activación, reconocimiento y cierre, y los tiempos que de ahí salen;
                             resumen_alarmas(...) los agrupa por regla o por cama.
  4. auditoría               la guarda Persistencia (tabla `auditoria`, solo se agrega, con huella encadenada);
                             Registro.verificar_auditoria() comprueba la cadena.
  5. procedencia(...)        de dónde salió el último valor de cada variable (dispositivo, secuencia, emisión, recepción, demora).

Qué NO hace: no interpreta ni califica lo que registra (no hay rangos de referencia ni causas), y no escribe en benchmark_uti.db.
Las funciones de armado reciben DataFrames, de modo que se prueban sin base ni interfaz (test_registro.py).

Escritura de la calidad de datos: el receptor detecta los eventos en memoria; Registro.volcar_calidad() los pasa a
plataforma_uti.db sin duplicarlos (clave única por corrida), así sobreviven al reinicio. Lo llama la central, no la pantalla.
"""
from datetime import timedelta

import numpy as np
import pandas as pd

import scores_clinicos as SC

# Categorías de la bitácora
CAT_ALARMA, CAT_TECNICO, CAT_CALIDAD, CAT_OPERADOR = "ALARMA", "TÉCNICO", "CALIDAD DE DATOS", "OPERADOR"
CATEGORIAS = (CAT_ALARMA, CAT_TECNICO, CAT_CALIDAD, CAT_OPERADOR)

# Tipo de evento del receptor -> (categoría, texto corto)
TIPOS_CALIDAD = {
    "perdida_comunicacion": (CAT_TECNICO, "Pérdida de comunicación"),
    "baja_dispositivo": (CAT_TECNICO, "Baja de dispositivo"),
    "hueco_secuencia": (CAT_TECNICO, "Hueco de secuencia"),
    "sin_actualizacion": (CAT_TECNICO, "Sin actualización"),
    "rechazo_rango": (CAT_CALIDAD, "Valor fuera del rango del sensor"),
    "duplicado": (CAT_CALIDAD, "Paquete duplicado"),
    "fuera_de_orden": (CAT_CALIDAD, "Paquete fuera de orden"),
    "congelado": (CAT_CALIDAD, "Lectura congelada"),
    "cama_desconocida": (CAT_CALIDAD, "Paquete de cama no registrada"),
}

COLUMNAS_BITACORA = ["t_s", "hora_simulada", "categoria", "nivel", "cama", "evento", "detalle", "operador", "hora_real"]
VARIABLES_PROCEDENCIA = [
    ("fc", "Frecuencia cardíaca", "lpm"), ("pa_inv_sis", "PA invasiva sistólica", "mmHg"), ("pa_inv_dia", "PA invasiva diastólica", "mmHg"),
    ("pa_inv_media", "PA invasiva media", "mmHg"), ("pa_ni_sis", "PA no invasiva sistólica", "mmHg"),
    ("pa_ni_dia", "PA no invasiva diastólica", "mmHg"), ("pa_ni_media", "PA no invasiva media", "mmHg"),
    ("spo2", "SpO2", "%"), ("fr", "Frecuencia respiratoria", "rpm"), ("fr_total", "FR total (respirador)", "rpm"),
    ("pvc", "Presión venosa central", "mmHg"), ("temperatura", "Temperatura", "°C"), ("fio2", "FiO2", "%"),
    ("dispositivo_o2", "Dispositivo de O2", ""), ("gcs_total", "Glasgow total", "pts"), ("pao2", "PaO2", "mmHg"),
    ("creatinina", "Creatinina", "mg/dL"), ("bilirrubina_total", "Bilirrubina total", "mg/dL"), ("plaquetas", "Plaquetas", "K/uL"),
]
ORIGEN_FUENTE = {"labevents": "Laboratorio", "chartevents": "Enfermería", "calculado": "Calculado", "numericos": "Monitor"}


def hora_simulada(t_s, inicio):
    """Texto de la hora simulada (dd/mm/aaaa HH:MM:SS) para un instante t_s, con `inicio` = hora que corresponde a t = 0."""
    if inicio is None or t_s is None or (isinstance(t_s, float) and np.isnan(t_s)):
        return ""
    return (inicio + timedelta(seconds=float(t_s))).strftime("%d/%m/%Y %H:%M:%S")


def _vacia():
    return pd.DataFrame(columns=COLUMNAS_BITACORA)


def _fila(t_s, inicio, categoria, nivel, cama, evento, detalle="", operador="", hora_real=""):
    return {"t_s": None if t_s is None else float(t_s), "hora_simulada": hora_simulada(t_s, inicio), "categoria": categoria,
            "nivel": nivel or "", "cama": None if cama is None or (isinstance(cama, float) and np.isnan(cama)) else int(cama),
            "evento": evento, "detalle": detalle or "", "operador": operador or "", "hora_real": hora_real or ""}


def _ordenar(filas):
    df = pd.DataFrame(filas, columns=COLUMNAS_BITACORA)
    if df.empty:
        return df
    df["_orden"] = np.arange(len(df))
    df = df.sort_values(["t_s", "_orden"], kind="stable").drop(columns="_orden").reset_index(drop=True)
    df["t_s"] = pd.to_numeric(df["t_s"], errors="coerce")
    df["cama"] = pd.to_numeric(df["cama"], errors="coerce")           # número (NaN si no corresponde a una cama); sin tipos mixtos
    return df


# ----------------------------------------------------------------------------------------------- bitácora
def filas_alarmas(eventos, t_max=None, inicio=None):
    """Tres filas por alarma como máximo: activada, reconocida y cerrada (solo las que ya ocurrieron hasta t_max)."""
    filas = []
    for e in eventos.itertuples(index=False):
        ok = lambda t: t is not None and not pd.isna(t) and (t_max is None or float(t) <= t_max + 1e-9)
        base = f"#{e.evento_id} {e.regla}"
        if ok(e.t_inicio_s):
            filas.append(_fila(e.t_inicio_s, inicio, CAT_ALARMA, e.nivel, e.cama_id, f"Alarma activada: {e.regla}",
                               f"{base}. {e.mensaje or ''}".strip()))
        if ok(e.t_reconocido_s):
            filas.append(_fila(e.t_reconocido_s, inicio, CAT_ALARMA, e.nivel, e.cama_id, f"Alarma reconocida: {e.regla}", base,
                               operador=e.reconocido_por))
        if ok(e.t_fin_s):
            filas.append(_fila(e.t_fin_s, inicio, CAT_ALARMA, e.nivel, e.cama_id, f"Alarma cerrada: {e.regla}",
                               f"{base}. Dejó de cumplirse la condición."))
    return filas


def filas_calidad(calidad, t_max=None, inicio=None):
    """Un evento de calidad o técnico y, si tuvo duración, una segunda fila con su cierre. Los eventos del mismo tipo, cama,
    dispositivo, variable e instante se agrupan en una fila con su cantidad (p. ej. los valores que el receptor rechazó en un
    mismo paquete)."""
    if calidad.empty:
        return []
    claves = ["tipo", "cama_id", "dispositivo", "variable", "t_inicio_s", "t_fin_s"]
    calidad = calidad.copy()
    for c in ("cama_id", "t_inicio_s", "t_fin_s"):                    # una columna sin valores llega como «object»: se fuerza numérica
        calidad[c] = pd.to_numeric(calidad[c], errors="coerce")
    g = calidad.fillna({"t_fin_s": -1e18}).groupby(claves, sort=False, dropna=False).agg(n=("id", "size"), detalle=("detalle", "first")).reset_index()
    filas = []
    for e in g.itertuples(index=False):
        cat, texto = TIPOS_CALIDAD.get(e.tipo, (CAT_CALIDAD, e.tipo))
        donde = " · ".join(x for x in (e.dispositivo, e.variable) if x)
        det = f"{donde}. {e.detalle}".strip(". ") if donde else (e.detalle or "")
        if e.n > 1:
            det += f" (× {e.n})"
        fin = None if e.t_fin_s == -1e18 else float(e.t_fin_s)
        if t_max is None or float(e.t_inicio_s) <= t_max + 1e-9:
            filas.append(_fila(e.t_inicio_s, inicio, cat, "", e.cama_id, texto, det))
        if fin is not None and abs(fin - float(e.t_inicio_s)) > 1e-9 and (t_max is None or fin <= t_max + 1e-9):
            filas.append(_fila(fin, inicio, cat, "", e.cama_id, f"{texto}: resuelto", donde))
    return filas


def filas_auditoria(auditoria, t_max=None, inicio=None, nombres=None):
    """Acciones del operador. `nombres` traduce el código de la acción a un texto (persistencia.ACCIONES_AUDITORIA)."""
    nombres = nombres or {}
    filas = []
    for a in auditoria.itertuples(index=False):
        t = None if pd.isna(a.t_s) else float(a.t_s)
        if t_max is not None and t is not None and t > t_max + 1e-9:
            continue
        filas.append(_fila(t, inicio, CAT_OPERADOR, "", a.cama_id, nombres.get(a.accion, a.accion), a.detalle,
                           operador=a.operador, hora_real=a.registrado))
    return filas


def bitacora(eventos, calidad, auditoria, t_max=None, inicio=None, nombres_acciones=None):
    """Bitácora cronológica única. Recibe los DataFrames de Persistencia.eventos / eventos_calidad / auditoria."""
    filas = (filas_alarmas(eventos, t_max, inicio) + filas_calidad(calidad, t_max, inicio)
             + filas_auditoria(auditoria, t_max, inicio, nombres_acciones))
    return _ordenar(filas) if filas else _vacia()


def filtrar_bitacora(df, categorias=None, cama=None, nivel=None, texto=None):
    """Filtros de la pantalla: categorías, cama, nivel de alarma y texto libre (en evento, detalle y operador)."""
    if df.empty:
        return df
    m = pd.Series(True, index=df.index)
    if categorias:
        m &= df["categoria"].isin(categorias)
    if cama is not None:
        m &= df["cama"] == cama
    if nivel:
        m &= df["nivel"] == nivel
    if texto:
        t = str(texto).lower()
        m &= (df["evento"].str.lower().str.contains(t, regex=False) | df["detalle"].str.lower().str.contains(t, regex=False)
              | df["operador"].str.lower().str.contains(t, regex=False))
    return df[m].reset_index(drop=True)


# ----------------------------------------------------------------------------------------------- ciclo de vida de las alarmas
def ciclo_alarmas(eventos, t_s, t_min=None):
    """Una fila por alarma con sus tiempos. Todos los instantes son segundos del reloj simulado y solo cuenta lo que ya ocurrió
    hasta t_s (una alarma activada después de t_s no existe todavía; un cierre o reconocimiento posterior se considera pendiente)."""
    columnas = ["evento_id", "cama", "regla", "nivel", "activada_s", "reconocida_s", "cerrada_s", "reconocida_por",
                "hasta_reconocer_s", "activa_s", "estado"]
    filas = []
    for e in eventos.itertuples(index=False):
        if pd.isna(e.t_inicio_s) or float(e.t_inicio_s) > t_s + 1e-9:
            continue
        rec = None if pd.isna(e.t_reconocido_s) or float(e.t_reconocido_s) > t_s + 1e-9 else float(e.t_reconocido_s)
        fin = None if pd.isna(e.t_fin_s) or float(e.t_fin_s) > t_s + 1e-9 else float(e.t_fin_s)
        ini = float(e.t_inicio_s)
        if fin is None and rec is None:
            estado = "ACTIVA SIN RECONOCER"
        elif fin is None:
            estado = "ACTIVA RECONOCIDA"
        elif rec is None:
            estado = "CERRADA SIN RECONOCER"
        else:
            estado = "CERRADA RECONOCIDA"
        filas.append({"evento_id": int(e.evento_id), "cama": int(e.cama_id), "regla": e.regla, "nivel": e.nivel, "activada_s": ini,
                      "reconocida_s": rec, "cerrada_s": fin, "reconocida_por": e.reconocido_por if rec is not None else None,
                      "hasta_reconocer_s": None if rec is None else max(0.0, rec - ini),
                      "activa_s": max(0.0, (fin if fin is not None else float(t_s)) - ini), "estado": estado})
    df = pd.DataFrame(filas, columns=columnas)
    for c in ("activada_s", "reconocida_s", "cerrada_s", "hasta_reconocer_s", "activa_s"):
        df[c] = pd.to_numeric(df[c], errors="coerce")                 # None -> NaN, siempre dtype numérico
    return df.sort_values(["activada_s", "evento_id"], ascending=[False, False]).reset_index(drop=True) if not df.empty else df


def resumen_alarmas(ciclo, por="regla"):
    """Resumen por regla o por cama: cantidad, críticas, reconocidas (%), mediana del tiempo hasta reconocer y de la duración
    (min), y alarmas todavía activas. Solo cuenta; no califica."""
    cols = [por, "alarmas", "criticas", "reconocidas", "reconocidas_%", "mediana_hasta_reconocer_min", "mediana_duracion_min", "activas"]
    if ciclo.empty:
        return pd.DataFrame(columns=cols)
    clave = "regla" if por == "regla" else "cama"
    filas = []
    for k, g in ciclo.groupby(clave):
        rec = g["reconocida_s"].notna()
        cerradas = g[g["cerrada_s"].notna()]
        filas.append({por: k, "alarmas": len(g), "criticas": int((g["nivel"] == "CRITICA").sum()), "reconocidas": int(rec.sum()),
                      "reconocidas_%": round(100.0 * rec.mean(), 0),
                      "mediana_hasta_reconocer_min": None if not rec.any() else round(float(g.loc[rec, "hasta_reconocer_s"].median()) / 60.0, 1),
                      "mediana_duracion_min": None if cerradas.empty else round(float(cerradas["activa_s"].median()) / 60.0, 1),
                      "activas": int(g["cerrada_s"].isna().sum())})
    return pd.DataFrame(filas, columns=cols).sort_values(["alarmas", por], ascending=[False, True]).reset_index(drop=True)


def totales_alarmas(ciclo):
    """Cifras de cabecera del ciclo de vida: total, reconocidas, activas y mediana del tiempo hasta reconocer (min)."""
    if ciclo.empty:
        return {"alarmas": 0, "reconocidas": 0, "activas": 0, "sin_reconocer": 0, "mediana_hasta_reconocer_min": None}
    rec = ciclo["reconocida_s"].notna()
    return {"alarmas": len(ciclo), "reconocidas": int(rec.sum()), "activas": int(ciclo["cerrada_s"].isna().sum()),
            "sin_reconocer": int((~rec).sum()),
            "mediana_hasta_reconocer_min": None if not rec.any() else round(float(ciclo.loc[rec, "hasta_reconocer_s"].median()) / 60.0, 1)}


# ----------------------------------------------------------------------------------------------- línea de tiempo por cama
ANALITOS = (("pao2", "PaO2", "mmHg"), ("creatinina", "Creatinina", "mg/dL"), ("bilirrubina_total", "Bilirrubina total", "mg/dL"),
            ("plaquetas", "Plaquetas", "K/uL"))
PASO_PUNTAJES_S = 6 * 3600.0          # los puntajes se calculan cada 6 h hacia atrás desde el instante actual
VENTANA_PUNTAJES_S = 24 * 3600.0      # y no más atrás de 24 h (la plataforma solo conserva esa historia de signos vitales)


def linea_de_tiempo(datos, cama, estadia, t_s, eventos, calidad, auditoria, inicio=None, con_puntajes=True, nombres_acciones=None):
    """Recorrido de la cama: ingreso, resultados de laboratorio, puntajes, alarmas, eventos técnicos y de calidad, y órdenes del
    operador. `datos` es la base o el receptor (misma interfaz). Solo incluye lo ocurrido hasta t_s. Mismo formato que la bitácora."""
    ficha = datos.ficha(estadia)
    filas = [_fila(ficha["t_ingreso_s"], inicio, "INGRESO", "", cama, "Ingreso a la unidad",
                   f"{ficha['unidad']} · {ficha['tipo_internacion']} · {ficha['edad']} años · sexo {ficha['sexo']}")]
    for var, nombre, unidad in ANALITOS:
        s = datos.serie(estadia, var, -1e12, t_s).dropna(subset=["valor"])
        for r in s.itertuples(index=False):
            filas.append(_fila(r.t_s, inicio, "LABORATORIO", "", cama, f"Resultado de {nombre}", f"{r.valor:g} {unidad}"))
    if con_puntajes:
        t = float(t_s)
        instantes = [t]
        while instantes[-1] - PASO_PUNTAJES_S >= max(t - VENTANA_PUNTAJES_S, ficha["t_ingreso_s"]):
            instantes.append(instantes[-1] - PASO_PUNTAJES_S)
        for ti in reversed(instantes):
            try:
                sc = SC.calcular(datos, estadia, ti)
            except Exception:                      # un instante sin datos suficientes no frena el recorrido
                continue
            partes = []
            for clave, nombre in (("news2", "NEWS2"), ("qsofa", "qSOFA"), ("sofa", "SOFA parcial")):
                v = sc[clave].get("valor")
                if v is not None:
                    partes.append(f"{nombre} {'≥ ' if sc[clave].get('minimo') else ''}{v}")
            if partes:
                filas.append(_fila(ti, inicio, "PUNTAJES", "", cama, "Puntajes clínicos", " · ".join(partes)))
    filas += filas_alarmas(eventos[eventos["cama_id"] == cama], t_s, inicio) if not eventos.empty else []
    filas += filas_calidad(calidad[calidad["cama_id"] == cama], t_s, inicio) if not calidad.empty else []
    filas += filas_auditoria(auditoria[auditoria["cama_id"] == cama], t_s, inicio, nombres_acciones) if not auditoria.empty else []
    return _ordenar(filas)


# ----------------------------------------------------------------------------------------------- procedencia del dato
def tabla_procedencia(datos, estadia, t_s, inicio=None):
    """Una fila por variable con dato: de dónde salió el último valor. Con lectura directa de la base no hay paquete (dispositivo,
    secuencia y tiempos quedan vacíos y el origen lo dice)."""
    filas = []
    for var, nombre, unidad in VARIABLES_PROCEDENCIA:
        p = datos.procedencia(estadia, var, t_s)
        if p is None:
            continue
        if p["valor"] is None or pd.isna(p["valor"]):
            valor = "" if p["texto"] is None or pd.isna(p["texto"]) else str(p["texto"]).strip()
        else:
            valor = f"{round(float(p['valor']), 2):g}"                       # texto: la columna mezcla números y descripciones (p. ej. «Nasal Cannula»)
        filas.append({"variable": nombre, "valor": valor, "unidad": unidad, "medido": hora_simulada(p["t_medicion"], inicio),
                      "fuente": ORIGEN_FUENTE.get(p["fuente"], p["fuente"]), "dispositivo": p["dispositivo"] or "—",
                      "secuencia": p["seq"], "emitido_s": p["t_emision"], "recibido_s": p["t_recepcion"],
                      "demora_s": p["demora_s"], "origen": p["origen"], "calidad": p.get("calidad") or ""})
    df = pd.DataFrame(filas, columns=["variable", "valor", "unidad", "medido", "fuente", "dispositivo", "secuencia",
                                      "emitido_s", "recibido_s", "demora_s", "origen", "calidad"])
    for c in ("secuencia", "emitido_s", "recibido_s", "demora_s"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


# ----------------------------------------------------------------------------------------------- servicio sobre Persistencia
class Registro:
    """Une Persistencia (donde se guarda) con las funciones de arriba. La central usa volcar_calidad(); la pantalla, el resto."""

    def __init__(self, pers):
        self.pers = pers
        self._vistos = {}            # id(receptor) -> (cantidad ya recorrida, [eventos abiertos pendientes de cierre])

    # --- escritura de la calidad de datos (idempotente)
    # Cada evento se identifica por (generación del receptor, posición en su lista de eventos): así dos eventos parecidos del mismo
    # instante (p. ej. varios valores rechazados en un mismo paquete) no se confunden, y volver a llamar no duplica nada. La generación
    # cambia cuando el enlace reconstruye el receptor (el reloj retrocedió), para que los índices nuevos no pisen a los anteriores.
    @staticmethod
    def _fila_bd(clave, ev):
        return (clave, ev["tipo"], ev["cama"], ev["variable"], ev["dispositivo"], ev["t_inicio"], ev["t_fin"], ev["detalle"])

    def volcar_calidad(self, receptor, corrida_id):
        """Pasa a la base los eventos del receptor que todavía no se guardaron y actualiza el cierre de los que estaban abiertos.
        Devuelve cuántos eventos nuevos se guardaron. Llamarla todas las veces que se quiera no duplica nada."""
        if receptor is None or corrida_id is None:
            return 0
        ident, gen, n_visto, abiertos = self._vistos.get(corrida_id, (None, -1, 0, []))
        if ident != id(receptor):                              # receptor nuevo para esta corrida: empieza otra generación
            gen, n_visto, abiertos = gen + 1, 0, []
        eventos = receptor.eventos_calidad
        filas, pendientes = [], []
        for idx, ev in abiertos:                               # los que estaban abiertos: ¿ya se cerraron?
            if ev["t_fin"] is not None:
                filas.append(self._fila_bd(f"{gen}|{idx}", ev))
            else:
                pendientes.append((idx, ev))
        for idx in range(n_visto, len(eventos)):
            ev = eventos[idx]
            filas.append(self._fila_bd(f"{gen}|{idx}", ev))
            if ev["t_fin"] is None:
                pendientes.append((idx, ev))
        self.pers.guardar_eventos_calidad(corrida_id, filas)
        self._vistos[corrida_id] = (id(receptor), gen, len(eventos), pendientes)
        return len(eventos) - n_visto

    # --- lectura
    def bitacora(self, corrida_ops, corrida_central=None, t_max=None, inicio=None):
        ev = self.pers.eventos(corrida_ops)
        cal = self.pers.eventos_calidad(corrida_central) if corrida_central is not None else self.pers.eventos_calidad(-1)
        aud = self.pers.auditoria(corrida_ops)
        return bitacora(ev, cal, aud, t_max, inicio, _nombres())

    def ciclo_alarmas(self, corrida_ops, t_s):
        return ciclo_alarmas(self.pers.eventos(corrida_ops), t_s)

    def linea_de_tiempo(self, datos, corrida_ops, corrida_central, cama, estadia, t_s, inicio=None, con_puntajes=True):
        cal = self.pers.eventos_calidad(corrida_central) if corrida_central is not None else self.pers.eventos_calidad(-1)
        return linea_de_tiempo(datos, cama, estadia, t_s, self.pers.eventos(corrida_ops), cal, self.pers.auditoria(corrida_ops),
                               inicio, con_puntajes, _nombres())

    def auditoria(self, corrida_ops=None):
        return self.pers.auditoria(corrida_ops)

    def verificar_auditoria(self):
        return self.pers.verificar_auditoria()


def _nombres():
    import persistencia
    return persistencia.ACCIONES_AUDITORIA
