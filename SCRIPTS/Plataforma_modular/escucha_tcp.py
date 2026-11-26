# -*- coding: utf-8 -*-
"""
escucha_tcp.py — Puerta de entrada de paquetes desde otro proceso (prueba de concepto, sin dependencias externas).

Escucha en un puerto TCP local y recibe paquetes del contrato (emisores/contrato.py) como JSON, uno por línea. Cada paquete
se entrega a la Central (Central.ingresar_paquete), que lo valida y lo pasa al receptor. Responde una línea por paquete:
    OK <medidas almacenadas>        o        ERROR <motivo>

Muestra que el contrato alcanza para que un emisor viva en OTRO proceso (o en otra máquina) sin tocar la central. Un equipo
real necesitaría, además, un adaptador que traduzca su protocolo (por ejemplo HL7 v2) a este paquete.

Uso desde Python:
    escucha = EscuchaTCP(central, puerto=0)     # 0 = un puerto libre
    escucha.iniciar()
    print(escucha.puerto)
    ...
    escucha.detener()

Cliente de ejemplo: emisor_externo_demo.py. Solo escucha en 127.0.0.1: no es un servicio de red seguro ni autenticado.
"""
import json
import socket
import socketserver
import threading


class _Manejador(socketserver.StreamRequestHandler):
    def handle(self):
        central = self.server.central
        for linea in self.rfile:
            linea = linea.strip()
            if not linea:
                continue
            try:
                paquete = json.loads(linea.decode("utf-8"))
                n = central.ingresar_paquete(paquete, paquete.pop("t_recepcion", None))
                respuesta = f"OK {n}"
            except Exception as error:                    # contrato incumplido, JSON mal formado, emisores sin activar, ...
                respuesta = f"ERROR {error}"
            self.wfile.write((respuesta + "\n").encode("utf-8"))


class _Servidor(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


class EscuchaTCP:
    def __init__(self, central, puerto=0, host="127.0.0.1"):
        self.central, self.host = central, host
        self._servidor = _Servidor((host, int(puerto)), _Manejador)
        self._servidor.central = central
        self.puerto = self._servidor.server_address[1]
        self._hilo = None

    def iniciar(self):
        self._hilo = threading.Thread(target=self._servidor.serve_forever, name="escucha-tcp", daemon=True)
        self._hilo.start()
        return self

    def detener(self):
        self._servidor.shutdown()
        self._servidor.server_close()


def enviar_paquetes(paquetes, puerto, host="127.0.0.1", timeout=5.0):
    """Cliente mínimo: envía una lista de paquetes (dict) y devuelve las respuestas de la central."""
    respuestas = []
    with socket.create_connection((host, int(puerto)), timeout=timeout) as s:
        f = s.makefile("rwb")
        for p in paquetes:
            f.write((json.dumps(p) + "\n").encode("utf-8"))
            f.flush()
            respuestas.append(f.readline().decode("utf-8").strip())
    return respuestas
