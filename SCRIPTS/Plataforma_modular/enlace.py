# -*- coding: utf-8 -*-
"""
enlace.py — Une emisores, canal y receptor (emisores -> canal -> receptor).

La interfaz puede alimentarse de dos orígenes:
  BASE DE DATOS         lectura directa de benchmark_uti.db (datos_db.BaseUTI, solo lectura).
  EMISORES VIRTUALES    un emisor por cama (reproducción de la base) publica paquetes cada `dt` s; viajan por el canal y los
                        recibe el Receptor, que los valida y los guarda en memoria. El Receptor tiene la misma interfaz que
                        BaseUTI, así que reglas, puntajes y pantallas no cambian.

Un Enlace acompaña al reloj de simulación: `avanzar(t)` emite y entrega todo lo que corresponde hasta t.
Si el reloj retrocede (IR a un instante anterior o REINICIAR) el enlace se reconstruye desde cero.
Nada de esto escribe en la base: los emisores de reproducción la leen con `?mode=ro` a través de BaseUTI.

Otras fuentes: `agregar_emisor(e)` suma cualquier objeto que cumpla la interfaz Emisor (emisores/contrato.py); sus paquetes
recorren el mismo canal y el mismo receptor. Los paquetes que llegan de afuera (un adaptador de equipo real) no pasan por
el enlace: entran por Central.ingresar_paquete (servicio_central.py).
"""
import canal as CN
import emisores as EMI
import receptor as RC

TIPO = "replay"
DESCRIPCION = "REPRODUCCION DE LA BASE (las 15 camas por el canal)"


class Enlace:
    def __init__(self, base_real, dt_s=60.0, dispositivos=EMI.CODIGOS_COMPLETO, seguimiento_s=None, camas=None):
        self.base_real = base_real
        self.camas = None if camas is None else tuple(int(c) for c in camas)
        self.dt = float(dt_s)
        self.dispositivos = tuple(dispositivos)
        # seguimiento por segundo del monitor (segunda salida del MON): solo con la reproducción de la base, que tiene las ondas
        self.seguimiento_s = float(seguimiento_s) if seguimiento_s else None
        self.tipo = TIPO
        self._extra = []                           # emisores sumados con agregar_emisor (se conservan al reconstruir)
        self._construir()

    # ------------------------------------------------------------------------------------------
    def _construir(self):
        b = self.base_real
        rec = RC.Receptor(rangos=b.rangos, anclaje=b.anclaje, duracion_s=b.duracion_s, total_camas=b.total_camas)
        rec.parametros = dict(b.parametros)
        rec.unidades = dict(b.unidades)
        rec.tramos = b.tramos.copy()          # la señal continua (ECG/ABP/PLETH) se sigue leyendo del tramo registrado
        self.receptor = rec
        self.emisores = EMI.crear_emisores(b, self.dt, self.dispositivos, self.seguimiento_s, self.camas)
        for e in self.emisores + self._extra:
            self._registrar(e)
        self.canal = CN.Canal()
        self._proximo = 0.0                         # próximo instante de emisión
        self._proximo_seg = self.seguimiento_s or 0.0   # próximo instante del seguimiento por segundo
        self._t = 0.0

    def _registrar(self, e):
        self.receptor.registrar_paciente(e.cama, **e.datos_paciente())
        for h in e.historias(0.0):
            self.receptor.ingest(h, -self.dt)

    def agregar_emisor(self, emisor):
        """Suma un emisor (interfaz Emisor). Se registra su paciente y se entrega su historia al receptor."""
        self._extra.append(emisor)
        self._registrar(emisor)

    def reiniciar(self):
        self._construir()

    # ------------------------------------------------------------------------------------------
    def avanzar(self, t):
        """Emite y entrega todos los paquetes con instante de emisión <= t."""
        t = float(t)
        if t < self._t - 1e-9:                      # el reloj retrocedió: se reconstruye
            self._construir()
        self._t = t
        emisores = self.emisores + self._extra
        if not self.seguimiento_s:
            while self._proximo <= t + 1e-9:
                tk = self._proximo
                for e in emisores:
                    for p in e.paquetes(tk):
                        self.canal.enviar(p, tk)
                for _, p in self.canal.entregar(tk):
                    self.receptor.ingest(p, tk)
                self.receptor.revisar(tk)
                self._proximo += self.dt
            return self.receptor
        # con seguimiento por segundo: un solo reloj de eventos (el minuto y el segundo); la vigilancia por tiempo sigue siendo por minuto
        while True:
            tm, ts = self._proximo, self._proximo_seg
            tk = min(tm, ts)
            if tk > t + 1e-9:
                break
            es_minuto = abs(tk - tm) < 1e-9
            if es_minuto:
                for e in emisores:
                    for p in e.paquetes(tk):
                        self.canal.enviar(p, tk)
            if abs(tk - ts) < 1e-9:
                for e in emisores:
                    for p in e.paquetes_segundo(tk):
                        self.canal.enviar(p, tk)
                self._proximo_seg += self.seguimiento_s
            for _, p in self.canal.entregar(tk):
                self.receptor.ingest(p, tk)
            if es_minuto:
                self.receptor.revisar(tk)
                self._proximo += self.dt
        return self.receptor

    # ------------------------------------------------------------------------------------------
    def descripcion(self):
        extra = " | canal sin alteraciones"
        if self.seguimiento_s:
            extra += " | monitor con seguimiento por segundo"
        return DESCRIPCION + extra

    def resumen(self):
        r = self.receptor
        return {"paquetes_recibidos": r.n_recibidos, "medidas_aceptadas": r.n_medidas_aceptadas,
                "medidas_rechazadas": r.n_medidas_rechazadas, "eventos_de_calidad": len(r.eventos_calidad)}
