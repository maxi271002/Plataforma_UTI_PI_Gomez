# -*- coding: utf-8 -*-
"""
servicio_central.py — La central como servicio único y duradero (sin dependencias de Streamlit).

Problema que resuelve: Streamlit vuelve a ejecutar TODO el script en cada interacción, en cada recarga del navegador y en cada
sesión nueva. Si los emisores, el canal y el receptor se arman dentro del script, se reconstruyen una y otra vez y cada pestaña
tiene su propia simulación.

Solución: la Central se crea UNA sola vez por proceso (la interfaz la obtiene con st.cache_resource) y conserva el reloj de
simulación, el enlace (emisores -> canal -> receptor) y el receptor. Cada ejecución del script solo LEE su estado y, si
corresponde, la hace avanzar:

    central = Central(base)                  # una vez
    central.activar_emisores()               # origen EMISORES VIRTUALES (reproducción de la base)
    t = central.avanzar()                    # lo que hace cada ciclo de la pantalla: suma el tiempo real y emite hasta t
    central.receptor                         # mismo interfaz que la base: snapshot, serie, ultimo, ...

Hay dos formas de avance (la elige quien crea la Central):
  bajo demanda (por defecto)   avanza cuando alguien llama a avanzar(); determinista y simple; es la que usa la interfaz.
  autónoma (autonomo=True)     un hilo propio avanza el reloj y emite aunque nadie mire la pantalla; es el modo que hará falta
                               con equipos reales. Quien lee el estado desde otro hilo debe hacerlo dentro de `with central.bloqueo:`.

ENTRADA PARA OTRAS FUENTES. ingresar_paquete(paquete) recibe un paquete del contrato (emisores/contrato.py) producido por
cualquier cosa que no sea el enlace: un adaptador de equipo real, un simulador externo (ver escucha_tcp.py). El paquete se
valida contra el contrato y entra al mismo receptor, que hace los controles de calidad (duplicados, orden, huecos, rangos, ...).
"""
import threading
import time

import emisores as EMI
import enlace as EL
import reloj as RL


class RelojCompartido(RL.RelojSim):
    """RelojSim protegido con un candado: lo pueden tocar la pantalla y el hilo autónomo sin pisarse."""

    def __init__(self, bloqueo, *args, **kwargs):
        self._bloqueo = bloqueo
        super().__init__(*args, **kwargs)

    def iniciar(self, ahora=None):
        with self._bloqueo:
            super().iniciar(ahora)

    def pausar(self):
        with self._bloqueo:
            super().pausar()

    def ir_a(self, t_s):
        with self._bloqueo:
            super().ir_a(t_s)

    def reiniciar(self):
        with self._bloqueo:
            super().reiniciar()

    def avanzar(self, ahora=None, paso_max_real=5.0):
        with self._bloqueo:
            return super().avanzar(ahora, paso_max_real)


class Central:
    def __init__(self, base, dt_s=60.0, autonomo=False, periodo_s=0.5, registro=None):
        self.base = base                              # BaseUTI de solo lectura
        self.registro = registro                      # registro.Registro (opcional): la central vuelca ahí la calidad de datos
        self.corrida_central = None                   # corrida de plataforma_uti.db a la que van los eventos del receptor
        self._receptor_visto = None                   # receptor al que corresponde corrida_central
        self.dt = float(dt_s)
        self.bloqueo = threading.RLock()
        self.reloj = RelojCompartido(self.bloqueo, t_max=base.duracion_s)
        self.enlace = None                            # None = la pantalla lee la base directamente
        self.seguimiento_s = None
        self.periodo_s = float(periodo_s)
        self._hilo, self._parar = None, threading.Event()
        self._nueva_corrida_central()
        if autonomo:
            self.iniciar_autonomo()

    # ------------------------------------------------------------------ origen de los datos
    def activar_emisores(self, seguimiento_s=None, camas=None):
        """Arma emisores, canal y receptor (reproducción de la base) si hace falta. Si ya están armados con la misma
        configuración no se hace nada: es lo que evita reconstruirlos en cada ejecución del script.
        `camas` limita las camas que se reproducen desde la base (por defecto todas)."""
        seguimiento_s = float(seguimiento_s) if seguimiento_s else None
        camas = None if camas is None else tuple(sorted(int(c) for c in camas))
        with self.bloqueo:
            if self.enlace is not None and self.seguimiento_s == seguimiento_s and self.enlace.camas == camas:
                return self.enlace
            self.enlace = EL.Enlace(self.base, self.dt, EMI.CODIGOS_COMPLETO, seguimiento_s, camas)
            self.seguimiento_s = seguimiento_s
            self._nueva_corrida_central()                 # receptor nuevo = registro de calidad nuevo
            return self.enlace

    def _nueva_corrida_central(self):
        """Abre la corrida donde se guardan los eventos de calidad de este receptor (solo si hay registro)."""
        if self.registro is not None:
            self.corrida_central = self.registro.pers.nueva_corrida("CENTRAL", t_s=self.reloj.t_s)

    def _volcar_calidad(self):
        """Pasa los eventos de calidad del receptor a la base (sin duplicar). Lo hace la central, no la pantalla.
        Si el enlace reconstruyó el receptor (el reloj retrocedió), los eventos nuevos van a una corrida nueva: así no se mezclan
        con los de la línea de tiempo anterior."""
        if self.registro is None or self.enlace is None:
            return
        if self._receptor_visto is not None and self._receptor_visto is not self.enlace.receptor:
            self._nueva_corrida_central()
        self._receptor_visto = self.enlace.receptor
        self.registro.volcar_calidad(self.enlace.receptor, self.corrida_central)

    def desactivar_emisores(self):
        with self.bloqueo:
            self.enlace = None
            self.seguimiento_s = None

    @property
    def receptor(self):
        return self.enlace.receptor if self.enlace is not None else None

    @property
    def datos(self):
        """Lo que lee el motor de reglas: el receptor si hay emisores, la base si no."""
        return self.receptor if self.enlace is not None else self.base

    # ------------------------------------------------------------------ avance
    def avanzar(self):
        """Suma el tiempo real transcurrido (x velocidad) al reloj y emite/recibe hasta ese instante. Devuelve t (s)."""
        with self.bloqueo:
            t = self.reloj.avanzar()
            if self.enlace is not None:
                self.enlace.avanzar(t)
                self._volcar_calidad()
            return t

    def sincronizar(self):
        """Lleva los emisores al instante actual del reloj sin sumarle tiempo (después de un salto o un reinicio)."""
        with self.bloqueo:
            if self.enlace is not None:
                self.enlace.avanzar(self.reloj.t_s)
                self._volcar_calidad()
            return self.reloj.t_s

    def reiniciar(self):
        with self.bloqueo:
            self.reloj.reiniciar()
            if self.enlace is not None:
                self.enlace.reiniciar()
                self._nueva_corrida_central()

    # ------------------------------------------------------------------ entrada de paquetes de otras fuentes
    def registrar_paciente(self, cama, **ficha):
        """Da de alta una cama en el receptor (necesario antes de recibir paquetes de una cama que no es de la base)."""
        with self.bloqueo:
            self._exigir_receptor().registrar_paciente(cama, **ficha)

    def ingresar_paquete(self, paquete, t_rec=None):
        """Entrega al receptor un paquete que no salió del enlace. Se valida contra el contrato y se normaliza.
        `t_rec` es el instante de recepción en segundos del reloj común (si falta, el instante actual del reloj).
        Devuelve la cantidad de medidas almacenadas. Lanza ValueError si el paquete no cumple el contrato."""
        p = EMI.normalizar_paquete(paquete)
        with self.bloqueo:
            rec = self._exigir_receptor()
            return rec.ingest(p, self.reloj.t_s if t_rec is None else float(t_rec))

    def _exigir_receptor(self):
        if self.enlace is None:
            raise RuntimeError("Los emisores no están activados: llamar a activar_emisores() antes de recibir paquetes.")
        return self.enlace.receptor

    # ------------------------------------------------------------------ modo autónomo
    def iniciar_autonomo(self):
        """Un hilo avanza el reloj y emite cada `periodo_s` segundos reales, sin depender de que alguien mire la pantalla."""
        if self._hilo is not None and self._hilo.is_alive():
            return
        self._parar.clear()
        self._hilo = threading.Thread(target=self._bucle, name="central-autonoma", daemon=True)
        self._hilo.start()

    def detener_autonomo(self):
        self._parar.set()
        if self._hilo is not None:
            self._hilo.join(timeout=5.0)
        self._hilo = None

    @property
    def autonomo(self):
        return self._hilo is not None and self._hilo.is_alive()

    def _bucle(self):
        while not self._parar.is_set():
            try:
                self.avanzar()
            except Exception as error:                 # un error no debe matar el servicio: se guarda y se sigue
                self.ultimo_error = error
            self._parar.wait(self.periodo_s)

    # ------------------------------------------------------------------ estado
    def estado(self):
        with self.bloqueo:
            e = {"corrida_central": self.corrida_central, "t_s": self.reloj.t_s, "corriendo": self.reloj.corriendo, "velocidad": self.reloj.velocidad,
                 "origen": "EMISORES VIRTUALES" if self.enlace is not None else "BASE DE DATOS",
                 "autonomo": self.autonomo, "seguimiento_s": self.seguimiento_s}
            if self.enlace is not None:
                e.update(self.enlace.resumen())
            return e
