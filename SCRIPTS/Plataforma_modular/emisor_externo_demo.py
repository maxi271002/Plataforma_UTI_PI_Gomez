# -*- coding: utf-8 -*-
"""
emisor_externo_demo.py — Emisor que vive en OTRO proceso y publica una cama de la base por TCP (prueba de concepto).

Sirve para comprobar el camino de adaptación a equipos reales: este script no importa ninguna parte de la central, solo conoce
el contrato del paquete (emisores/contrato.py) y el formato JSON por línea de escucha_tcp.py.

    1) En la central, con los emisores activados:   escucha = EscuchaTCP(central, puerto=5055).iniciar()
    2) En otra ventana de Anaconda Prompt:          python emisor_externo_demo.py --cama 3 --puerto 5055 --hasta 600

Lee la cama de benchmark_uti.db en SOLO LECTURA (como cualquier emisor de reproducción) y envía un paquete de monitor cada 60 s
con un número de secuencia propio (dispositivo EXT-<cama>), hasta el instante pedido.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import datos_db as ddb                          # noqa: E402
import escucha_tcp as ET                        # noqa: E402
from emisores import EmisorReplay               # noqa: E402


def paquetes_de_cama(base, cama, hasta_s, dt_s=60.0):
    """Paquetes de monitor de la cama, uno por período, con identificador y secuencia propios."""
    e = EmisorReplay(base, cama, dt_s)
    salida, seq, t = [], 0, 0.0
    while t <= hasta_s + 1e-9:
        seq += 1
        p = e.paquete(t)
        medidas = [m for m in p["medidas"] if m[4] == "numericos"]
        salida.append({"cama": cama, "dispositivo": f"EXT-{cama:02d}", "tipo_dispositivo": "monitor", "cadencia_s": dt_s,
                       "seq": seq, "t_emision": t, "origen": "equipo", "medidas": medidas, "t_recepcion": t})
        t += dt_s
    return salida


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cama", type=int, required=True)
    ap.add_argument("--puerto", type=int, required=True)
    ap.add_argument("--hasta", type=float, default=600.0, help="último instante a publicar (s del reloj común)")
    a = ap.parse_args()
    paquetes = paquetes_de_cama(ddb.BaseUTI(), a.cama, a.hasta)
    respuestas = ET.enviar_paquetes(paquetes, a.puerto)
    ok = sum(r.startswith("OK") for r in respuestas)
    print(f"Enviados {len(paquetes)} paquetes de la cama {a.cama}: {ok} aceptados, {len(paquetes) - ok} con error.")
