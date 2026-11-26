# -*- coding: utf-8 -*-
"""
emisores — Todo lo que publica paquetes para la central.

  contrato.py      formato del paquete, validador e interfaz Emisor (lo que cumpliría un equipo real)
  replay.py        EmisorReplay: reproduce una cama de benchmark_uti.db (solo lectura)
  dispositivos.py  reparte los datos de cada cama en dispositivos: monitor, enfermería, laboratorio y respirador

Esta versión de la plataforma tiene una sola fuente: la base de datos. Para sumar otra (un equipo real, un simulador externo)
se escribe un adaptador que produzca paquetes del contrato y se entrega a la central (servicio_central.Central.ingresar_paquete).
"""
from .contrato import (CAMPOS_OBLIGATORIOS, CAMPOS_OPCIONALES, TIPOS_DISPOSITIVO, Emisor,  # noqa: F401
                       normalizar_paquete, validar_paquete)
from .dispositivos import CODIGOS, CODIGOS_COMPLETO, Cama, envolver  # noqa: F401
from .replay import EmisorReplay  # noqa: F401


def crear_emisores(base, dt_s=60.0, dispositivos=CODIGOS_COMPLETO, seguimiento_s=None, camas=None):
    """Un emisor por cama con estadía en la base: EmisorReplay repartido en dispositivos.
    `camas` limita las camas que se reproducen (por defecto, todas); las demás pueden recibir paquetes de otra fuente."""
    camas = [int(c) for c in base.camas["cama_id"] if base.estadia_de_cama(int(c)) and (camas is None or int(c) in camas)]
    fuentes = [EmisorReplay(base, c, dt_s) for c in camas]
    return envolver(fuentes, dispositivos, dt_s, 0.0, None, 0.0, seguimiento_s)
