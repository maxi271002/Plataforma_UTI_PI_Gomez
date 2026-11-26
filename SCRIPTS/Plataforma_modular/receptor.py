# -*- coding: utf-8 -*-
"""
receptor.py — Módulo receptor de la central (RECIBIR · VALIDAR · ORDENAR · ALMACENAR TEMPORALMENTE).

Recibe los paquetes que publican los emisores (paquete emisores) a través del canal (canal.py), los valida, los ordena
por instante de medición y los guarda en un búfer en memoria. Nunca escribe en benchmark_uti.db ni en ninguna base.

El Receptor HEREDA de datos_db.BaseUTI: expone la misma interfaz (snapshot, ultimo, serie, ficha, ...), de modo que
las reglas (reglas_basicas.evaluar) y los indicadores (scores_clinicos.calcular) funcionan igual leyendo del
receptor que leyendo de la base. Así la fuente de datos de la plataforma puede ser "base" o "receptor" sin tocar el resto.

Qué valida (cada hallazgo queda en `eventos_calidad` con su instante):
  rechazo_rango          valor imposible (fuera del rango del sensor): NO se almacena
  duplicado              paquete con un número de secuencia ya recibido: se descarta
  fuera_de_orden         paquete que llega después de uno más nuevo: se almacena en su lugar cronológico
  congelado              la misma lectura repetida N veces seguidas en una variable que debería variar (FC, PAM invasiva)
  sin_actualizacion      una variable que llegaba a ritmo normal dejó de llegar (sensor caído)
  perdida_comunicacion   un dispositivo periódico (monitor, respirador) dejó de enviar paquetes
  baja_dispositivo       un dispositivo periódico avisó que se retira (p. ej. respirador por extubación): deja de vigilarse
  hueco_secuencia        el número de secuencia de un dispositivo saltó: faltan paquetes. Se cierra si los paquetes
                         faltantes llegan después (retraso); queda abierto si se perdieron
Los eventos con duración (congelado, sin_actualizacion, perdida_comunicacion) se abren al detectarlos y se cierran
cuando el dato vuelve a ser normal.
"""
import bisect
import math
from collections import defaultdict, deque

import numpy as np
import pandas as pd

import datos_db as ddb

# Rangos de sensor (mismos de la tabla `variables` de la base) + laboratorio (límites de plausibilidad)
RANGOS_DEFAULT = {
    "fc": (20, 300), "pulso": (20, 300), "spo2": (50, 100), "fr": (0, 80), "fr_total": (0, 80),
    "pa_inv_sis": (30, 300), "pa_inv_dia": (10, 200), "pa_inv_media": (20, 250),
    "pa_ni_sis": (30, 300), "pa_ni_dia": (10, 200), "pa_ni_media": (20, 250), "pvc": (-5, 40),
    "temperatura": (30, 45), "fio2": (21, 100), "gcs_total": (3, 15), "gcs_ocular": (1, 4), "gcs_motor": (1, 6),
    "gcs_verbal": (1, 5), "pao2": (20, 700), "creatinina": (0.1, 25), "bilirrubina_total": (0.1, 60),
    "plaquetas": (1, 1500),
    "fc_1s": (20, 300), "pa_inv_sis_1s": (30, 300), "pa_inv_dia_1s": (10, 200), "pa_inv_media_1s": (20, 250),   # seguimiento por segundo
}
CONGELABLES = ("fc", "pa_inv_media")           # variables que no deberían repetir exactamente el mismo valor
TIPOS_PERIODICOS = ("monitor", "respirador")   # dispositivos que deben emitir a ritmo fijo (su silencio es una falla)
MONITOR_SEGUIDAS = ("fc", "spo2", "fr", "pa_inv_media", "pa_inv_sis")   # variables de monitor cuya llegada se vigila
RESPIRADOR_SEGUIDAS = ("fio2", "fr_total")                              # parámetros del respirador cuya llegada se vigila


class Receptor(ddb.BaseUTI):
    def __init__(self, rangos=None, anclaje=None, duracion_s=1800.0, total_camas=15,
                 stale_s=None, perdida_s=None, congelado_n=10, min_recepciones=3):
        # No se abre ninguna base: el estado es el búfer.
        from pathlib import Path
        from datetime import datetime
        self.ruta = Path("receptor_buffer_en_memoria")
        self.parametros = {}
        self.anclaje = anclaje or datetime(2026, 3, 15, 10, 0, 0)
        self.duracion_s = float(duracion_s)
        self.total_camas = int(total_camas)
        self.rangos = dict(RANGOS_DEFAULT)
        for var, (mn, mx) in (rangos or {}).items():          # los rangos sin límite en la base (laboratorio) conservan el valor por defecto
            d = self.rangos.get(var, (-math.inf, math.inf))
            self.rangos[var] = (d[0] if mn is None else mn, d[1] if mx is None else mx)
        self.unidades = {}
        self._series = {}
        self.tramos = pd.DataFrame(columns=["ruta_archivo", "fs", "canales", "duracion_s"]).rename_axis("estadia_id")

        # Los tiempos salen de parametros_validacion.csv (la misma especificación del motor): falta de actualización = vigencia de un
        # dato de monitor (300 s); silencio de un dispositivo = cama sin comunicación (120 s; con período de 60 s manda 3 períodos = 180 s).
        # Si el CSV no está, valen los valores de antes (300 y 180 s). Un valor pasado por argumento tiene prioridad (estudio de sensibilidad).
        stale_s = float(ddb.PARAMETROS.get("vigencia_monitor_s", 300.0)) if stale_s is None else stale_s
        perdida_s = float(ddb.PARAMETROS.get("sin_comunicacion_s", 180.0)) if perdida_s is None else perdida_s
        self.stale_s, self.perdida_s, self.congelado_n, self.min_recepciones = stale_s, perdida_s, congelado_n, min_recepciones
        self._raw = {}                      # (estadia, variable) -> listas ordenadas por t
        self._dirty = set()
        self._est_de_cama = {}
        self._filas_est, self._filas_cama = {}, {}
        self._seq_vistos = set()            # (cama, dispositivo, seq)
        self._max_emision = {}              # (cama, dispositivo) -> mayor t_emision recibido
        self._last_rx = {}                  # cama -> último instante de recepción (cualquier dispositivo)
        self._last_rx_disp = {}             # (cama, dispositivo) -> último instante de recepción
        self.dispositivos = {}              # (cama, dispositivo) -> {"tipo", "cadencia_s"} (se registra con el primer paquete)
        self._seq_max = {}                  # (cama, dispositivo) -> mayor seq recibido en el flujo
        self._huecos = defaultdict(list)    # (cama, dispositivo) -> [{"ev": evento, "faltan": set(seq)}]
        self._n_paquetes = defaultdict(int)  # (cama, dispositivo) -> paquetes de flujo recibidos
        self._lat = {}                      # (cama, dispositivo) -> [n, suma_s, max_s] de t_recepcion - t_medicion
        self.resultados_recibidos = []      # detalle de lo recibido de dispositivos por evento (enfermería, laboratorio)
        self._last_var = {}                 # (cama, variable) -> último instante de recepción de esa variable
        self._n_stream = defaultdict(int)   # (cama, variable) -> recepciones desde que empezó el flujo
        self._recientes = defaultdict(lambda: deque(maxlen=self.congelado_n))
        self._abiertos = {}                 # (tipo, cama, variable) -> evento abierto
        self.eventos_calidad = []           # lista de dicts
        self.n_recibidos = 0
        self.n_medidas_aceptadas = 0
        self.n_medidas_rechazadas = 0
        self.flujo_iniciado = False
        self._refrescar()

    # ------------------------------------------------------------------ pacientes / camas
    def registrar_paciente(self, cama, estadia_id, edad=None, sexo="", unidad="", tipo_internacion="",
                           subject_id=None, t_ingreso_s=0.0, edad_anonimizada=0):
        eid = int(estadia_id)
        self._est_de_cama[int(cama)] = eid
        self._filas_est[eid] = {"estadia_id": eid, "subject_id": int(subject_id if subject_id is not None else eid),
                                "unidad": unidad, "tipo_internacion": tipo_internacion, "edad": edad, "sexo": sexo,
                                "edad_anonimizada": edad_anonimizada, "t_ingreso_s": t_ingreso_s}
        self._filas_cama[int(cama)] = {"cama_id": int(cama), "perfil_canales": None, "equipamiento": None,
                                       "estadia_actual": eid}
        self._refrescar()

    def _refrescar(self):
        cols_e = ["estadia_id", "subject_id", "unidad", "tipo_internacion", "edad", "sexo", "edad_anonimizada", "t_ingreso_s"]
        self.estadias = (pd.DataFrame(list(self._filas_est.values()), columns=cols_e)
                         .set_index("estadia_id", drop=False))
        self.camas = pd.DataFrame(list(self._filas_cama.values()),
                                  columns=["cama_id", "perfil_canales", "equipamiento", "estadia_actual"]).sort_values("cama_id")

    # ------------------------------------------------------------------ búfer ordenado
    def _insertar(self, eid, var, t, valor, texto, fuente, calidad=None, prov=None):
        """`prov` = procedencia de la medida: (dispositivo, tipo, seq, t_emision, t_recepcion, origen del paquete)."""
        k = (eid, var)
        r = self._raw.get(k)
        if r is None:
            r = self._raw[k] = {"t": [], "v": [], "fuente": [], "texto": [], "calidad": [], "prov": []}
        i = bisect.bisect_right(r["t"], t)
        r["t"].insert(i, t)
        r["v"].insert(i, float("nan") if valor is None else float(valor))
        r["fuente"].insert(i, fuente)
        r["texto"].insert(i, texto)
        r["calidad"].insert(i, calidad)
        r["prov"].insert(i, prov)
        self._dirty.add(k)

    def _sync(self, eid, var):
        k = (int(eid), var)
        if k in self._dirty:
            r = self._raw[k]
            prio = np.array([ddb._PRIORIDAD_FUENTE.get(f, 0) for f in r["fuente"]])
            t = np.array(r["t"], float)
            orden = np.lexsort((prio, t))
            self._series[k] = {"t": t[orden], "v": np.array(r["v"], float)[orden],
                               "fuente": np.array(r["fuente"], dtype=object)[orden],
                               "texto": np.array(r["texto"], dtype=object)[orden],
                               "calidad": np.array(r["calidad"], dtype=object)[orden],
                               "prov": np.array(r["prov"] + [None], dtype=object)[:-1][orden]}
            self._dirty.discard(k)

    def ultimo(self, estadia_id, variable, t_s):
        self._sync(estadia_id, variable)
        return super().ultimo(estadia_id, variable, t_s)

    def serie(self, estadia_id, variable, t_ini, t_fin, fuente=None):
        self._sync(estadia_id, variable)
        return super().serie(estadia_id, variable, t_ini, t_fin, fuente)

    def procedencia(self, estadia_id, variable, t_s):
        """Procedencia del último valor de `variable` con t <= t_s: dispositivo, número de secuencia, instante de emisión y de
        recepción, demora (recepción - medición, solo para paquetes del flujo) y origen. Es lo que permite responder «de dónde salió este número»."""
        d = super().procedencia(estadia_id, variable, t_s)
        if d is None:
            return None
        s = self._series[(int(estadia_id), variable)]
        i = int(np.searchsorted(s["t"], t_s, side="right")) - 1
        prov = s["prov"][i]
        if prov is None:
            return d
        disp, tipo, seq, t_em, t_rec, origen = prov
        d.update({"dispositivo": disp, "tipo_dispositivo": tipo, "seq": seq, "t_emision": t_em, "t_recepcion": t_rec,
                  "demora_s": None if origen == "historia" else max(0.0, float(t_rec) - float(d["t_medicion"])),
                  "origen": "historia previa" if origen == "historia" else "paquete del emisor"})
        return d

    # ------------------------------------------------------------------ eventos de calidad
    def _evento(self, tipo, cama, variable, t, detalle="", abierto=False, dispositivo=""):
        ev = {"tipo": tipo, "cama": int(cama), "variable": variable or "", "dispositivo": dispositivo or "",
              "t_inicio": float(t), "t_fin": None if abierto else float(t), "detalle": detalle}
        self.eventos_calidad.append(ev)
        return ev

    def _abrir(self, tipo, cama, variable, t, detalle="", dispositivo=""):
        k = (tipo, cama, variable, dispositivo)
        if k not in self._abiertos:
            self._abiertos[k] = self._evento(tipo, cama, variable, t, detalle, abierto=True, dispositivo=dispositivo)

    def _cerrar(self, tipo, cama, variable, t, dispositivo=""):
        ev = self._abiertos.pop((tipo, cama, variable, dispositivo), None)
        if ev is not None:
            ev["t_fin"] = float(t)

    def cerrar_todo(self, t):
        """Cierra los eventos que quedaron abiertos al terminar la simulación (t_fin = None se informa como abierto)."""
        for ev in list(self._abiertos.values()):
            ev["abierto_al_final"] = True
        for hs in self._huecos.values():
            for h in hs:
                if h["faltan"]:
                    h["ev"]["abierto_al_final"] = True

    def tabla_eventos(self):
        cols = ["tipo", "cama", "variable", "dispositivo", "t_inicio", "t_fin", "detalle"]
        return pd.DataFrame(self.eventos_calidad, columns=cols + ["abierto_al_final"]) if self.eventos_calidad \
            else pd.DataFrame(columns=cols + ["abierto_al_final"])

    def _controlar_secuencia(self, kd, seq, t_rec):
        """Detecta saltos en el número de secuencia del dispositivo y cierra los huecos que se completan tarde."""
        cama, disp = kd
        ultimo = self._seq_max.get(kd)
        if ultimo is None:
            ultimo = 0                                  # el flujo de cada dispositivo empieza en seq 1
        if seq > ultimo + 1:
            faltan = set(range(ultimo + 1, seq))
            ev = self._evento("hueco_secuencia", cama, "", t_rec,
                              f"faltan {len(faltan)} paquete(s): seq {min(faltan)}..{max(faltan)}", abierto=True, dispositivo=disp)
            self._huecos[kd].append({"ev": ev, "faltan": faltan})
        elif seq <= ultimo:
            for h in self._huecos.get(kd, []):
                if seq in h["faltan"]:
                    h["faltan"].discard(seq)
                    if not h["faltan"] and h["ev"]["t_fin"] is None:
                        h["ev"]["t_fin"] = float(t_rec)
                        h["ev"]["detalle"] += " (llegaron con retraso)"
        self._seq_max[kd] = max(ultimo, seq)

    def tabla_integridad(self):
        """Por dispositivo: paquetes recibidos y paquetes que faltan (huecos de secuencia sin completar)."""
        filas = []
        for (c, d), info in sorted(self.dispositivos.items()):
            n = self._n_paquetes.get((c, d), 0)
            if not n:
                continue
            falt = sum(len(h["faltan"]) for h in self._huecos.get((c, d), []))
            filas.append({"cama": c, "dispositivo": d, "tipo": info["tipo"], "paquetes_recibidos": n, "paquetes_faltantes": falt,
                          "huecos": len(self._huecos.get((c, d), [])), "perdida_%": round(100.0 * falt / (n + falt), 2)})
        return pd.DataFrame(filas, columns=["cama", "dispositivo", "tipo", "paquetes_recibidos", "paquetes_faltantes", "huecos", "perdida_%"])

    def _umbral_silencio(self, cad):
        """Silencio que declara perdida de comunicación: el mayor entre perdida_s y 3 períodos. Una salida rápida (período menor a
        60 s, como el seguimiento por segundo del monitor) usa 10 s o 3 períodos, porque 3 minutos de silencio sería demasiado."""
        if not cad:
            return self.perdida_s
        cad = float(cad)
        return max(10.0, 3.0 * cad) if cad < 60.0 else max(self.perdida_s, 3.0 * cad)

    def estado_dispositivos(self, t, cama=None):
        """Estado de cada dispositivo al instante t (informativo; lo que es falla ya está en eventos_calidad).
        EN LINEA            periódico (monitor, respirador) que comunica a ritmo normal
        SIN COMUNICACION    periódico que lleva más de max(perdida_s, 3 cadencias) sin enviar
        POR EVENTO          enfermería / laboratorio: solo envían cuando hay un registro nuevo; su silencio es normal
        DE BAJA             el dispositivo avisó su retiro (p. ej. respirador por extubación)
        SIN FLUJO AUN       solo llegó su historia previa; todavía no envió nada en esta corrida"""
        filas = []
        for (c, d), info in sorted(self.dispositivos.items()):
            if cama is not None and c != cama:
                continue
            ult = self._last_rx_disp.get((c, d))
            cad = info.get("cadencia_s")
            if info.get("baja") is not None:
                estado = "DE BAJA"
            elif ult is None:
                estado = "SIN FLUJO AUN"
            elif info["tipo"] in TIPOS_PERIODICOS:
                umbral = self._umbral_silencio(cad)
                estado = "SIN COMUNICACION" if t - ult > umbral else "EN LINEA"
            else:
                estado = "POR EVENTO"
            n = self._n_paquetes.get((c, d), 0)
            falt = sum(len(h["faltan"]) for h in self._huecos.get((c, d), []))
            lat = self._lat.get((c, d))
            filas.append({"cama": c, "dispositivo": d, "tipo": info["tipo"],
                          "modo": f"periódico, cada {float(cad):.0f} s" if cad else "por evento", "estado": estado,
                          "ultimo_paquete_hace_s": None if ult is None else max(0.0, float(t) - ult),
                          "paquetes_recibidos": n, "paquetes_faltantes": falt,
                          "latencia_media_s": (lat[1] / lat[0]) if lat and lat[0] else None})
        return pd.DataFrame(filas, columns=["cama", "dispositivo", "tipo", "modo", "estado", "ultimo_paquete_hace_s",
                                            "paquetes_recibidos", "paquetes_faltantes", "latencia_media_s"])

    def tabla_latencias(self):
        """Latencia de cada dispositivo = instante de recepción menos instante de medición (s)."""
        filas = [{"cama": c, "dispositivo": d, "tipo": self.dispositivos[(c, d)]["tipo"], "medidas": a[0],
                  "latencia_media_s": a[1] / a[0], "latencia_max_s": a[2]} for (c, d), a in sorted(self._lat.items()) if a[0]]
        return pd.DataFrame(filas, columns=["cama", "dispositivo", "tipo", "medidas", "latencia_media_s", "latencia_max_s"])

    def tabla_resultados(self):
        cols = ["cama", "dispositivo", "variable", "t_medicion", "t_recepcion", "latencia_s"]
        return pd.DataFrame(self.resultados_recibidos, columns=cols)

    # ------------------------------------------------------------------ recepción
    def ingest(self, paquete, t_rec):
        """Recibe un paquete en el instante t_rec. Devuelve cuántas medidas se almacenaron."""
        cama = int(paquete["cama"])
        eid = self._est_de_cama.get(cama)
        if eid is None:
            self._evento("cama_desconocida", cama, "", t_rec, "paquete de una cama no registrada")
            return 0
        self.n_recibidos += 1
        disp = paquete.get("dispositivo") or f"MON-{cama:02d}"          # sin identificador = monitor (formato anterior)
        kd = (cama, disp)
        if kd not in self.dispositivos:
            self.dispositivos[kd] = {"tipo": paquete.get("tipo_dispositivo", "monitor"),
                                     "cadencia_s": paquete.get("cadencia_s")}
        clave = (cama, disp, paquete["seq"])
        if clave in self._seq_vistos:
            self._evento("duplicado", cama, "", t_rec, f"seq {paquete['seq']} repetido", dispositivo=disp)
            return 0
        self._seq_vistos.add(clave)
        t_em = float(paquete["t_emision"])
        if t_em < self._max_emision.get(kd, -math.inf) - 1e-9:
            self._evento("fuera_de_orden", cama, "", t_rec,
                         f"emitido en t={t_em:.0f} y recibido en t={t_rec:.0f} (ya había datos más nuevos)", dispositivo=disp)
        self._max_emision[kd] = max(self._max_emision.get(kd, -math.inf), t_em)
        en_flujo = paquete.get("origen") != "historia"
        if en_flujo:
            self._n_paquetes[kd] += 1
            self._controlar_secuencia(kd, int(paquete["seq"]), t_rec)
            self.flujo_iniciado = True
            self._last_rx[cama] = max(self._last_rx.get(cama, -math.inf), t_rec)
            self._last_rx_disp[kd] = max(self._last_rx_disp.get(kd, -math.inf), t_rec)
            self._cerrar("perdida_comunicacion", cama, "", t_rec, dispositivo=disp)
            if paquete.get("estado") == "baja" and self.dispositivos[kd].get("baja") is None:
                self.dispositivos[kd]["baja"] = float(t_rec)
                self._evento("baja_dispositivo", cama, "", t_rec, f"{disp} avisó su retiro (deja de vigilarse)", dispositivo=disp)
                if self.dispositivos[kd]["tipo"] == "respirador":
                    for v in RESPIRADOR_SEGUIDAS:
                        self._cerrar("sin_actualizacion", cama, v, t_rec)

        n_ok = 0
        for var, t_med, valor, texto, fuente in paquete["medidas"]:
            rng = self.rangos.get(var)
            if valor is not None and not (isinstance(valor, float) and math.isnan(valor)) and rng is not None \
                    and not (rng[0] <= valor <= rng[1]):
                self.n_medidas_rechazadas += 1
                self._evento("rechazo_rango", cama, var, t_rec, f"{var} = {valor:g} fuera de [{rng[0]}, {rng[1]}]", dispositivo=disp)
                continue
            self._insertar(eid, var, float(t_med), valor, texto, fuente,
                           prov=(disp, self.dispositivos[kd]["tipo"], int(paquete["seq"]), t_em, float(t_rec), paquete.get("origen")))
            self.n_medidas_aceptadas += 1
            n_ok += 1
            if en_flujo:
                lat = max(0.0, float(t_rec) - float(t_med))
                a = self._lat.setdefault(kd, [0, 0.0, 0.0])
                a[0] += 1
                a[1] += lat
                a[2] = max(a[2], lat)
                if self.dispositivos[kd]["tipo"] not in TIPOS_PERIODICOS:
                    self.resultados_recibidos.append({"cama": cama, "dispositivo": disp, "variable": var,
                                                      "t_medicion": float(t_med), "t_recepcion": float(t_rec), "latencia_s": lat})
            if en_flujo and valor is not None:
                self._last_var[(cama, var)] = max(self._last_var.get((cama, var), -math.inf), t_rec)
                self._n_stream[(cama, var)] += 1
                self._cerrar("sin_actualizacion", cama, var, t_rec)
                if var in CONGELABLES:
                    cola = self._recientes[(cama, var)]
                    cola.append(float(valor))
                    if len(cola) == self.congelado_n and max(cola) - min(cola) < 1e-9:
                        self._abrir("congelado", cama, var, t_rec, f"{self.congelado_n} lecturas idénticas = {valor:g}")
                    elif len(cola) == self.congelado_n:
                        self._cerrar("congelado", cama, var, t_rec)
        return n_ok

    # ------------------------------------------------------------------ vigilancia por tiempo
    def revisar(self, t):
        """Detecta lo que NO llegó: dispositivos periódicos que dejaron de comunicar y variables del monitor o del
        respirador que dejaron de actualizarse. Los dispositivos por evento (enfermería, laboratorio) no se vigilan por
        silencio, y un dispositivo dado de baja deja de vigilarse."""
        for cama in list(self._est_de_cama):
            perdido_por_tipo = {}
            for (c, disp), info in self.dispositivos.items():
                if c != cama or info["tipo"] not in TIPOS_PERIODICOS or info.get("baja") is not None:
                    continue
                ult = self._last_rx_disp.get((c, disp))
                if ult is None:
                    continue
                cad = info.get("cadencia_s")
                umbral = self._umbral_silencio(cad)
                perdido = t - ult > umbral
                if perdido:
                    self._abrir("perdida_comunicacion", cama, "", t, f"sin paquetes desde t={ult:.0f}", dispositivo=disp)
                if "/" not in disp:                  # las salidas secundarias (MON-nn/1s) no condicionan la vigilancia de variables
                    perdido_por_tipo[info["tipo"]] = perdido
            for tipo, seguidas in (("monitor", MONITOR_SEGUIDAS), ("respirador", RESPIRADOR_SEGUIDAS)):
                if tipo not in perdido_por_tipo or perdido_por_tipo[tipo]:
                    continue                        # sin ese dispositivo, o sin comunicación (ya se informó como tal)
                for var in seguidas:
                    if self._n_stream.get((cama, var), 0) < self.min_recepciones:
                        continue                    # la variable nunca estuvo "en servicio" en esta cama
                    lv = self._last_var.get((cama, var))
                    if lv is not None and t - lv > self.stale_s:
                        self._abrir("sin_actualizacion", cama, var, t, f"sin datos de {var} desde t={lv:.0f}")
