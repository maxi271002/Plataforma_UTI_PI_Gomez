# ============================================================
# persistencia.py - Base propia de la plataforma (plataforma_uti.db)
#
# Guarda lo que GENERA la plataforma (eventos de alarma, reconocimientos, movimientos de
# cama, dotación, inventario). Es independiente de benchmark_uti.db, que queda intacta.
# Cada "corrida" (una simulación) tiene su propio id: los eventos de una corrida no se
# mezclan con los de otra.
# Sin dependencias de Streamlit.
# ============================================================

import hashlib
import json
import os
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

import pandas as pd

from datos_db import RUTA_BASE

# La base propia queda junto a benchmark_uti.db. Para usar otra (p. ej. las pruebas automáticas, que no deben tocar la real):
#     PowerShell:  $env:UTI_PLATAFORMA_DB = "C:\ruta\prueba.db"
RUTA_PLATAFORMA = Path(os.environ["UTI_PLATAFORMA_DB"]) if os.environ.get("UTI_PLATAFORMA_DB") else RUTA_BASE.with_name("plataforma_uti.db")

ESQUEMA = """
CREATE TABLE IF NOT EXISTS corridas (
    corrida_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    inicio_real  TEXT NOT NULL,
    operador     TEXT
);
CREATE TABLE IF NOT EXISTS eventos (
    evento_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    corrida_id       INTEGER NOT NULL REFERENCES corridas(corrida_id),
    cama_id          INTEGER NOT NULL,
    regla            TEXT NOT NULL,
    nivel            TEXT NOT NULL,          -- CRITICA / ADVERTENCIA / REQUIERE REVISION
    mensaje          TEXT,
    valores          TEXT,                   -- JSON con los valores que dispararon la regla
    t_inicio_s       REAL NOT NULL,
    t_fin_s          REAL,
    reconocido_por   TEXT,
    t_reconocido_s   REAL
);
CREATE INDEX IF NOT EXISTS idx_eventos ON eventos (corrida_id, cama_id, regla);
CREATE TABLE IF NOT EXISTS ocupacion (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    corrida_id   INTEGER NOT NULL REFERENCES corridas(corrida_id),
    t_s          REAL,
    cama_id      INTEGER NOT NULL,
    estadia_id   INTEGER,                    -- NULL = cama liberada
    operador     TEXT,
    motivo       TEXT
);
CREATE TABLE IF NOT EXISTS dotacion (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    registrado   TEXT NOT NULL,
    enfermeros   INTEGER, medicos INTEGER, kinesiologos INTEGER, horas_turno REAL,
    operador     TEXT
);
CREATE TABLE IF NOT EXISTS equipos (
    equipo_id  TEXT PRIMARY KEY,
    tipo TEXT, marca TEXT, modelo TEXT, sn TEXT, ubicacion TEXT
);
CREATE TABLE IF NOT EXISTS equipos_historial (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    equipo_id  TEXT NOT NULL REFERENCES equipos(equipo_id),
    registrado TEXT NOT NULL,
    accion     TEXT,
    detalle    TEXT,
    operador   TEXT
);
-- Eventos de calidad de datos y técnicos que detecta el receptor (se vuelcan desde la central; sin duplicados por corrida).
CREATE TABLE IF NOT EXISTS eventos_calidad (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    corrida_id   INTEGER NOT NULL REFERENCES corridas(corrida_id),
    clave        TEXT NOT NULL,
    tipo         TEXT NOT NULL,
    cama_id      INTEGER,
    variable     TEXT,
    dispositivo  TEXT,
    t_inicio_s   REAL,
    t_fin_s      REAL,
    detalle      TEXT,
    UNIQUE (corrida_id, clave)
);
-- Auditoría de las acciones del operador. Solo se agrega: los disparadores impiden modificar o borrar filas, y cada fila lleva
-- la huella (SHA-256) de la anterior, de modo que cualquier alteración posterior rompe la cadena y se detecta (verificar_auditoria).
CREATE TABLE IF NOT EXISTS auditoria (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    registrado  TEXT NOT NULL,                -- hora real del registro
    corrida_id  INTEGER,
    t_s         REAL,                         -- instante simulado (reloj común)
    operador    TEXT,
    rol         TEXT,
    accion      TEXT NOT NULL,
    cama_id     INTEGER,
    detalle     TEXT,
    hash_prev   TEXT NOT NULL,
    hash        TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS auditoria_sin_modificar BEFORE UPDATE ON auditoria
BEGIN SELECT RAISE(ABORT, 'auditoria: el registro solo se agrega, no se modifica'); END;
CREATE TRIGGER IF NOT EXISTS auditoria_sin_borrar BEFORE DELETE ON auditoria
BEGIN SELECT RAISE(ABORT, 'auditoria: el registro solo se agrega, no se borra'); END;
"""

HUELLA_INICIAL = "0" * 64                    # huella «anterior» de la primera fila de la auditoría

# Acciones del operador que quedan en la auditoría (código -> descripción corta).
ACCIONES_AUDITORIA = {
    "SESION_INICIO": "Inicio de sesión", "SESION_FIN": "Cierre de sesión", "CORRIDA_NUEVA": "Apertura de corrida",
    "RECONOCER_ALARMA": "Reconocimiento de alarma", "ORDEN_INGRESO": "Orden de ingreso a cama",
    "ORDEN_EGRESO": "Orden de alta, traslado u óbito", "DOTACION": "Actualización de dotación",
    "TRASLADO_EQUIPO": "Traslado de equipo",
    "ALARMA_SONORA_ACTIVAR": "Alarma audible activada", "ALARMA_SONORA_DESACTIVAR": "Alarma audible desactivada",
}


def _huella(hash_prev, registrado, corrida_id, t_s, operador, rol, accion, cama_id, detalle):
    """SHA-256 de la fila (sin su id) encadenado con la huella de la fila anterior."""
    campos = [hash_prev, registrado, corrida_id, "" if t_s is None else repr(float(t_s)), operador, rol, accion, cama_id, detalle]
    return hashlib.sha256("\x1f".join("" if c is None else str(c) for c in campos).encode("utf-8")).hexdigest()

DOTACION_INICIAL = (8, 2, 2, 8.5)   # enfermeros, médicos, kinesiólogos, horas del turno (declarada)


def _ahora():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class Persistencia:
    def __init__(self, ruta=None):
        self.ruta = ruta or RUTA_PLATAFORMA
        self._lock = threading.RLock()
        self.con = sqlite3.connect(str(self.ruta), check_same_thread=False)
        self.con.execute("PRAGMA foreign_keys = ON")
        with self._lock:
            self.con.executescript(ESQUEMA)
            self.con.commit()
        self._inventario_inicial()

    # ---------------- corridas ----------------
    def nueva_corrida(self, operador, t_s=None):
        with self._lock:
            cur = self.con.execute("INSERT INTO corridas (inicio_real, operador) VALUES (?, ?)",
                                   (_ahora(), operador))
            self.con.commit()
            self.auditar("CORRIDA_NUEVA", operador, corrida_id=cur.lastrowid, t_s=t_s, detalle=f"corrida {cur.lastrowid}")
            return cur.lastrowid

    # ---------------- eventos de alarma ----------------
    def sincronizar_alarmas(self, corrida_id, cama_id, t_s, activas):
        """activas = [{'regla','nivel','mensaje','valores'}]. Abre las nuevas y cierra las que dejaron de cumplirse."""
        with self._lock:
            abiertas = {r[1]: (r[0], r[2]) for r in self.con.execute(
                "SELECT evento_id, regla, nivel FROM eventos "
                "WHERE corrida_id=? AND cama_id=? AND t_fin_s IS NULL", (corrida_id, cama_id))}
            reglas_activas = {a["regla"] for a in activas}
            cambios = 0
            for a in activas:
                if a["regla"] not in abiertas:
                    self.con.execute(
                        "INSERT INTO eventos (corrida_id, cama_id, regla, nivel, mensaje, valores, t_inicio_s) "
                        "VALUES (?,?,?,?,?,?,?)",
                        (corrida_id, cama_id, a["regla"], a["nivel"], a["mensaje"],
                         json.dumps(a.get("valores", {}), default=float), float(t_s)))
                    cambios += 1
                elif abiertas[a["regla"]][1] != a["nivel"]:
                    self.con.execute("UPDATE eventos SET nivel=? WHERE evento_id=?",
                                     (a["nivel"], abiertas[a["regla"]][0]))
                    cambios += 1
            for regla, (eid, _) in abiertas.items():
                if regla not in reglas_activas:
                    self.con.execute("UPDATE eventos SET t_fin_s=? WHERE evento_id=?", (float(t_s), eid))
                    cambios += 1
            if cambios:           # solo se escribe en disco cuando hay algo nuevo
                self.con.commit()

    def cerrar_todas(self, corrida_id, t_s):
        with self._lock:
            self.con.execute("UPDATE eventos SET t_fin_s=? WHERE corrida_id=? AND t_fin_s IS NULL",
                             (float(t_s), corrida_id))
            self.con.commit()

    def reconocer(self, evento_id, operador, t_s):
        with self._lock:
            cur = self.con.execute("UPDATE eventos SET reconocido_por=?, t_reconocido_s=? "
                                   "WHERE evento_id=? AND reconocido_por IS NULL", (operador, float(t_s), evento_id))
            self.con.commit()
            if cur.rowcount:
                e = self.con.execute("SELECT corrida_id, cama_id, regla, nivel FROM eventos WHERE evento_id=?", (evento_id,)).fetchone()
                self.auditar("RECONOCER_ALARMA", operador, corrida_id=e[0], t_s=t_s, cama_id=e[1],
                             detalle=f"alarma #{evento_id} {e[2]} ({e[3]})")

    def eventos(self, corrida_id, cama_id=None):
        sql = "SELECT * FROM eventos WHERE corrida_id=?"
        par = [corrida_id]
        if cama_id is not None:
            sql += " AND cama_id=?"
            par.append(cama_id)
        with self._lock:
            return pd.read_sql(sql + " ORDER BY t_inicio_s DESC, evento_id DESC", self.con, params=par)

    # ---------------- ocupación de camas (órdenes ADT) ----------------
    def ocupacion(self, corrida_id, base_camas):
        """{cama_id: estadia_id | None}. base_camas = {cama_id: estadia_id} de la base; las órdenes ADT lo modifican."""
        estado = dict(base_camas)
        with self._lock:
            for cama, est in self.con.execute(
                    "SELECT cama_id, estadia_id FROM ocupacion WHERE corrida_id=? ORDER BY id", (corrida_id,)):
                estado[cama] = est
        return estado

    def registrar_orden_adt(self, corrida_id, t_s, cama_id, estadia_id, operador, motivo=""):
        with self._lock:
            self.con.execute("INSERT INTO ocupacion (corrida_id, t_s, cama_id, estadia_id, operador, motivo) "
                             "VALUES (?,?,?,?,?,?)", (corrida_id, float(t_s), cama_id, estadia_id, operador, motivo))
            self.con.commit()
            if estadia_id is not None:
                self.auditar("ORDEN_INGRESO", operador, corrida_id=corrida_id, t_s=t_s, cama_id=cama_id,
                             detalle=f"ingreso de la estadía {estadia_id}" + (f" ({motivo})" if motivo else ""))
            else:
                self.auditar("ORDEN_EGRESO", operador, corrida_id=corrida_id, t_s=t_s, cama_id=cama_id,
                             detalle=f"cama liberada: {motivo or 'sin motivo'}")

    def ordenes_adt(self, corrida_id):
        with self._lock:
            return pd.read_sql("SELECT t_s, cama_id, estadia_id, operador, motivo FROM ocupacion "
                               "WHERE corrida_id=? ORDER BY id DESC", self.con, params=[corrida_id])

    # ---------------- dotación ----------------
    def dotacion(self):
        with self._lock:
            fila = self.con.execute("SELECT enfermeros, medicos, kinesiologos, horas_turno FROM dotacion "
                                    "ORDER BY id DESC LIMIT 1").fetchone()
        enf, med, kin, hs = fila or DOTACION_INICIAL
        return {"enfermeros": enf, "medicos": med, "kinesiologos": kin, "horas_turno": hs}

    def guardar_dotacion(self, enf, med, kin, hs, operador, corrida_id=None, t_s=None):
        with self._lock:
            self.con.execute("INSERT INTO dotacion (registrado, enfermeros, medicos, kinesiologos, horas_turno, operador) "
                             "VALUES (?,?,?,?,?,?)", (_ahora(), enf, med, kin, hs, operador))
            self.con.commit()
            self.auditar("DOTACION", operador, corrida_id=corrida_id, t_s=t_s,
                         detalle=f"enfermeros {enf}, médicos {med}, kinesiólogos {kin}, horas de turno {hs}")

    # ---------------- inventario de equipos ----------------
    def _inventario_inicial(self):
        with self._lock:
            if self.con.execute("SELECT COUNT(*) FROM equipos").fetchone()[0]:
                return
            ahora = _ahora()
            filas = []
            for i in range(1, 16):
                box = f"BOX-{i:02d}"
                filas.append((f"Ventilador-{i:02d}-UTI1", "Ventilador Mecánico", "TECME", "Neumovent Advance", f"TM-{1000 + i}", box))
                filas.append((f"Monitor-{i:02d}-UTI1", "Monitor Multiparamétrico", "Mindray", "BeneVision N15", f"MD-{5000 + i}", box))
            for i in range(1, 4):
                filas.append((f"Ventilador-SOPORTE{i}-UTI1", "Ventilador Mecánico", "TECME", "Neumovent Advance", f"TM-SOP{i}", "DEPOSITO"))
                filas.append((f"Monitor-SOPORTE{i}-UTI1", "Monitor Multiparamétrico", "Mindray", "BeneVision N15", f"MD-SOP{i}", "DEPOSITO"))
            self.con.executemany("INSERT INTO equipos VALUES (?,?,?,?,?,?)", filas)
            self.con.executemany(
                "INSERT INTO equipos_historial (equipo_id, registrado, accion, detalle, operador) VALUES (?,?,?,?,?)",
                [(f[0], ahora, "ALTA INICIAL", f"Asignado a {f[5]}", "sistema") for f in filas])
            self.con.commit()

    def equipos(self):
        with self._lock:
            return pd.read_sql("SELECT * FROM equipos ORDER BY equipo_id", self.con)

    def mover_equipo(self, equipo_id, destino, observacion, operador, corrida_id=None, t_s=None):
        with self._lock:
            ant = self.con.execute("SELECT ubicacion FROM equipos WHERE equipo_id=?", (equipo_id,)).fetchone()[0]
            self.con.execute("UPDATE equipos SET ubicacion=? WHERE equipo_id=?", (destino, equipo_id))
            self.con.execute("INSERT INTO equipos_historial (equipo_id, registrado, accion, detalle, operador) "
                             "VALUES (?,?,?,?,?)",
                             (equipo_id, _ahora(), "TRASLADO",
                              f"De {ant} a {destino}. Obs: {observacion or 'Reasignación operativa'}", operador))
            self.con.commit()
            cama = int(destino[4:]) if str(destino).startswith("BOX-") and str(destino)[4:].isdigit() else None
            self.auditar("TRASLADO_EQUIPO", operador, corrida_id=corrida_id, t_s=t_s, cama_id=cama,
                         detalle=f"{equipo_id}: de {ant} a {destino}. {observacion or 'Reasignación operativa'}")

    def historial_equipo(self, equipo_id):
        with self._lock:
            return pd.read_sql("SELECT registrado, accion, detalle, operador FROM equipos_historial "
                               "WHERE equipo_id=? ORDER BY id DESC", self.con, params=[equipo_id])

    # ---------------- eventos de calidad de datos (los detecta el receptor) ----------------
    def guardar_eventos_calidad(self, corrida_id, filas):
        """Alta o actualización de varios eventos en una sola escritura. Cada fila es (clave, tipo, cama_id, variable, dispositivo,
        t_inicio_s, t_fin_s, detalle). Por corrida y clave no hay duplicados: si el evento ya estaba, solo se actualizan su cierre
        y su detalle."""
        if not filas:
            return
        with self._lock:
            self.con.executemany(
                "INSERT INTO eventos_calidad (corrida_id, clave, tipo, cama_id, variable, dispositivo, t_inicio_s, t_fin_s, detalle) "
                "VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(corrida_id, clave) DO UPDATE SET "
                "t_fin_s=excluded.t_fin_s, detalle=excluded.detalle",
                [(corrida_id, c, t, cama, v or "", d or "", ti, tf, det) for c, t, cama, v, d, ti, tf, det in filas])
            self.con.commit()

    def guardar_evento_calidad(self, corrida_id, clave, tipo, cama_id, variable, dispositivo, t_inicio_s, t_fin_s, detalle):
        self.guardar_eventos_calidad(corrida_id, [(clave, tipo, cama_id, variable, dispositivo, t_inicio_s, t_fin_s, detalle)])

    def eventos_calidad(self, corrida_id, cama_id=None):
        sql = "SELECT * FROM eventos_calidad WHERE corrida_id=?"
        par = [corrida_id]
        if cama_id is not None:
            sql += " AND cama_id=?"
            par.append(cama_id)
        with self._lock:
            return pd.read_sql(sql + " ORDER BY t_inicio_s, id", self.con, params=par)

    # ---------------- auditoría de acciones del operador (solo se agrega, con huella encadenada) ----------------
    def auditar(self, accion, operador, corrida_id=None, t_s=None, cama_id=None, detalle=""):
        """Agrega una fila a la auditoría y devuelve su id. La fila no se puede modificar ni borrar después."""
        import roles as RO
        rol = RO.ROLES_NOMBRE.get(RO.rol_de(operador), "Sistema" if operador in (None, "", "CENTRAL", "sistema") else "Desconocido")
        with self._lock:
            ultima = self.con.execute("SELECT hash FROM auditoria ORDER BY id DESC LIMIT 1").fetchone()
            previa = ultima[0] if ultima else HUELLA_INICIAL
            registrado = _ahora()
            huella = _huella(previa, registrado, corrida_id, t_s, operador, rol, accion, cama_id, detalle)
            cur = self.con.execute(
                "INSERT INTO auditoria (registrado, corrida_id, t_s, operador, rol, accion, cama_id, detalle, hash_prev, hash) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (registrado, corrida_id, None if t_s is None else float(t_s), operador, rol, accion, cama_id, detalle, previa, huella))
            self.con.commit()
            return cur.lastrowid

    # ---------------- alarma audible (estado = última acción registrada en la auditoría) ----------------
    def alarma_sonora_activa(self):
        """True si la última acción de la alarma audible fue activarla. Sin ninguna acción registrada está desactivada."""
        with self._lock:
            fila = self.con.execute(
                "SELECT accion FROM auditoria WHERE accion IN ('ALARMA_SONORA_ACTIVAR','ALARMA_SONORA_DESACTIVAR') "
                "ORDER BY id DESC LIMIT 1").fetchone()
        return bool(fila) and fila[0] == "ALARMA_SONORA_ACTIVAR"

    def cambiar_alarma_sonora(self, activa, operador, corrida_id=None, t_s=None):
        """Activa o desactiva la alarma audible y lo deja en la auditoría (quién, perfil, cuándo). Si ya estaba en ese
        estado no registra nada y devuelve None; si cambió, devuelve el id de la fila de auditoría."""
        activa = bool(activa)
        with self._lock:
            if self.alarma_sonora_activa() == activa:
                return None
            return self.auditar("ALARMA_SONORA_ACTIVAR" if activa else "ALARMA_SONORA_DESACTIVAR", operador,
                                corrida_id=corrida_id, t_s=t_s,
                                detalle="alarma audible ACTIVADA" if activa else "alarma audible DESACTIVADA")

    def auditoria(self, corrida_id=None):
        sql = "SELECT id, registrado, corrida_id, t_s, operador, rol, accion, cama_id, detalle, hash FROM auditoria"
        par = []
        if corrida_id is not None:
            sql += " WHERE corrida_id=?"
            par.append(corrida_id)
        with self._lock:
            return pd.read_sql(sql + " ORDER BY id", self.con, params=par)

    def verificar_auditoria(self):
        """Recorre toda la cadena y recalcula cada huella. Devuelve dict(ok, filas, primer_error, motivo)."""
        with self._lock:
            filas = self.con.execute(
                "SELECT id, registrado, corrida_id, t_s, operador, rol, accion, cama_id, detalle, hash_prev, hash "
                "FROM auditoria ORDER BY id").fetchall()
        previa = HUELLA_INICIAL
        for f in filas:
            if f[9] != previa:
                return {"ok": False, "filas": len(filas), "primer_error": f[0],
                        "motivo": "la huella anterior no coincide: falta o se modificó una fila previa"}
            if _huella(f[9], f[1], f[2], f[3], f[4], f[5], f[6], f[7], f[8]) != f[10]:
                return {"ok": False, "filas": len(filas), "primer_error": f[0], "motivo": "el contenido de la fila no coincide con su huella"}
            previa = f[10]
        return {"ok": True, "filas": len(filas), "primer_error": None, "motivo": "cadena íntegra"}
