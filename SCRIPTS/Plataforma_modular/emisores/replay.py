# -*- coding: utf-8 -*-
"""
emisores/replay.py — Emisor de reproducción: lee una cama de la base de referencia y publica sus datos como paquetes.

Es la única fuente de datos de esta versión de la plataforma. Lee benchmark_uti.db en SOLO LECTURA, a través de las vistas
(datos_db.BaseUTI), y nunca entrega datos posteriores al instante pedido. No escribe en la base.
"""
from .contrato import Emisor


def _paquete(cama, seq, t, medidas, origen):
    return {"cama": int(cama), "seq": int(seq), "t_emision": float(t), "origen": origen, "medidas": medidas}


class EmisorReplay(Emisor):
    origen = "replay"

    def __init__(self, base, cama, dt_s=60.0):
        self.base, self.cama, self.dt = base, int(cama), float(dt_s)
        self.estadia = base.estadia_de_cama(self.cama)
        if self.estadia is None:
            raise ValueError(f"La cama {cama} no tiene estadía en la base")
        self.seq = 0

    def datos_paciente(self):
        f = self.base.ficha(self.estadia)
        e = self.base.estadias.loc[self.estadia]
        return {"estadia_id": self.estadia, "subject_id": f["subject_id"], "unidad": f["unidad"],
                "tipo_internacion": f["tipo_internacion"], "sexo": f["sexo"],
                "edad": None if f["edad"] == "" else (89 if f["edad"] == "89+" else f["edad"]),
                "edad_anonimizada": int(e.get("edad_anonimizada") == 1), "t_ingreso_s": f["t_ingreso_s"]}

    def medidas(self, t0, t1):
        """Mediciones con t0 < t <= t1 (tuplas variable, t, valor, texto, fuente). Es lo único que lee de la base."""
        return self.base.medidas(self.estadia, t0, t1)

    def historia(self, t_ini=0.0):
        """Todo lo medido hasta t_ini - dt (historia previa y laboratorio), en un paquete de secuencia 0."""
        return _paquete(self.cama, 0, t_ini - self.dt, self.medidas(-1e12, t_ini - self.dt), "historia")

    def paquete(self, t):
        self.seq += 1
        return _paquete(self.cama, self.seq, t, self.medidas(t - self.dt, t), "replay")

    # --- interfaz Emisor (sin dispositivos: un solo paquete por cama)
    def historias(self, t_ini=0.0):
        return [self.historia(t_ini)]

    def paquetes(self, t):
        return [self.paquete(t)]
