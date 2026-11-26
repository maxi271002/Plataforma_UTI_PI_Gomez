# -*- coding: utf-8 -*-
"""
canal.py — Cola entre los emisores y el receptor.

En esta versión el canal transporta los paquetes sin alterarlos: entrega cada paquete en el mismo instante en que se envía.
Es el punto donde, en el futuro, se enchufaría un transporte real (un socket, una cola de mensajes) o donde se podrían
reintroducir fallas de transmisión. Su interfaz (enviar, entregar) no cambia.
"""
import heapq


class Canal:
    def __init__(self):
        self._cola = []                # heap de (t_entrega, orden, paquete)
        self._orden = 0

    def enviar(self, paquete, t):
        """Entra un paquete emitido en t y se encola para entregarse en t."""
        heapq.heappush(self._cola, (float(t), self._orden, paquete))
        self._orden += 1

    def entregar(self, t):
        """Paquetes cuya entrega es <= t, en orden de entrega: lista de (t_entrega, paquete)."""
        salida = []
        while self._cola and self._cola[0][0] <= t + 1e-9:
            t_ent, _, p = heapq.heappop(self._cola)
            salida.append((t_ent, p))
        return salida
