# -*- coding: utf-8 -*-
"""
dispositivos.py — Emisores virtuales POR DISPOSITIVO (monitor, enfermería/HCE, laboratorio).

Hasta ahora cada cama tenía un único emisor que publicaba todo en un mismo paquete. Acá cada cama es un conjunto de
dispositivos independientes, como en una unidad real:

  Monitor      (MON)  periódico: un paquete por período (aunque venga vacío = latido); variables de `numericos`.
  Enfermería   (ENF)  por evento: solo emite si hay un registro nuevo; variables de `chartevents` y `calculado`.
  Laboratorio  (LAB)  por evento: emite el resultado `demora_lab_s` después de la extracción; conserva el instante
                      de la extracción como instante de medición.
  Respirador   (VENT) periódico y CONDICIONAL: solo existe en las camas cuyo estado de ingreso exige ventilación
                      mecánica (Respirador.requerido). Emite los parámetros programados vigentes (fio2, fr_total) y,
                      si el paciente se extuba, un último paquete de baja. En esas camas fio2 y fr_total dejan de salir
                      por enfermería mientras el respirador está activo (un solo origen por variable).

  Seguimiento  (MON-nn/1s) segunda salida del mismo monitor, opcional: un paquete por segundo con la FC y la presión derivadas
                      de sus ondas (seguimiento.py). Solo en camas con señal continua.

Cada dispositivo tiene su identificador, su cadencia nominal, su propio contador de secuencia (solo avanza cuando el
dispositivo realmente emite) y, opcionalmente, un desfase de reloj. Los datos salen de un emisor de datos
(EmisorReplay, emisores/replay.py), que no se modifica: acá solo se reparten por origen.

Formato del paquete (compatible hacia atrás: sin "dispositivo" el receptor lo trata como monitor):
  {"cama", "dispositivo", "tipo_dispositivo", "cadencia_s", "seq", "t_emision", "origen", "medidas"}

La clase Cama agrupa los dispositivos de una cama y se usa igual que un emisor: datos_paciente(), historias(t),
paquetes(t) (más cama, estadia y los atributos del emisor de datos).
"""

from .contrato import Emisor

TIPO_DE_FUENTE = {"numericos": "monitor", "chartevents": "enfermeria", "calculado": "enfermeria", "labevents": "laboratorio",
                  "senal": "monitor"}
TIPO_DEFAULT = "enfermeria"            # fuente desconocida: se considera un registro manual

CODIGOS = ("MON", "ENF", "LAB")                  # dispositivos que toda cama tiene
CODIGOS_COMPLETO = ("MON", "ENF", "LAB", "VENT")   # + respirador, que se crea solo si la cama lo requiere
# No se adopta una demora fija de laboratorio: el laboratorio emite cuando el resultado está disponible (demora_lab_s = 0) y la
# interfaz muestra cuánto hace que llegó el último resultado (BaseUTI.ultimo_laboratorio), como dato informativo.
# El parámetro demora_lab_s queda solo como herramienta de sensibilidad (no se usa en la plataforma).
VARS_VENT = ("fio2", "fr_total")                 # parámetros del respirador
VENTANA_FR_TOTAL_S = 12 * 3600.0                 # sin dispositivo registrado, fr_total de las últimas 12 h indica ventilación


def tipo_de_medida(m):
    return TIPO_DE_FUENTE.get(m[4], TIPO_DEFAULT)


def medidas_de_fuente(fuente, t0, t1):
    """Medidas del emisor de datos con t0 < t <= t1 (tuplas variable, t, valor, texto, fuente)."""
    return fuente.medidas(t0, t1)


class Dispositivo:
    tipo = None
    prefijo = None
    periodico = False

    def __init__(self, fuente, dt_s=60.0, desfase_s=0.0):
        self.fuente = fuente
        self.cama = int(fuente.cama)
        self.dt = float(dt_s)
        self.desfase_s = float(desfase_s)
        self.id = f"{self.prefijo}-{self.cama:02d}"
        self.seq = 0

    @property
    def cadencia_s(self):
        return self.dt if self.periodico else None

    def _mias(self, medidas):
        return [m for m in medidas if tipo_de_medida(m) == self.tipo]

    def _paquete(self, seq, t, medidas, origen, **extra):
        p = {"cama": self.cama, "dispositivo": self.id, "tipo_dispositivo": self.tipo, "cadencia_s": self.cadencia_s,
             "seq": int(seq), "t_emision": float(t) + self.desfase_s, "origen": origen, "medidas": medidas}
        p.update(extra)
        return p

    # --- historia previa a la simulación (seq 0, no cuenta como flujo)
    def historia(self, t_ini):
        h = self.fuente.historia(t_ini)
        return self._paquete(0, t_ini - self.dt, self._mias(h["medidas"]), "historia")

    def _origen(self):
        return getattr(self.fuente, "origen", "replay")

    def emitir(self, t):
        raise NotImplementedError


class Monitor(Dispositivo):
    tipo, prefijo, periodico = "monitor", "MON", True

    def emitir(self, t):
        med = self._mias(medidas_de_fuente(self.fuente, t - self.dt, t))
        self.seq += 1
        return self._paquete(self.seq, t, med, self._origen())          # vacío = latido


class Enfermeria(Dispositivo):
    tipo, prefijo = "enfermeria", "ENF"
    respirador = None                    # si la cama tiene respirador activo, fio2 y fr_total salen por él

    def _mias(self, medidas):
        med = super()._mias(medidas)
        if self.respirador is not None and self.respirador.activo:
            med = [m for m in med if m[0] not in VARS_VENT]
        return med

    def emitir(self, t):
        med = self._mias(medidas_de_fuente(self.fuente, t - self.dt, t))
        if not med:
            return None                                                  # sin registro nuevo no hay paquete
        self.seq += 1
        return self._paquete(self.seq, t, med, self._origen())


class Laboratorio(Dispositivo):
    tipo, prefijo = "laboratorio", "LAB"

    def __init__(self, fuente, dt_s=60.0, desfase_s=0.0, demora_s=0.0):
        super().__init__(fuente, dt_s, desfase_s)
        self.demora_s = float(demora_s)

    def historia(self, t_ini):
        h = self.fuente.historia(t_ini)
        corte = t_ini - self.dt - self.demora_s            # los resultados más recientes llegan por el flujo
        med = [m for m in self._mias(h["medidas"]) if m[1] <= corte + 1e-9]
        return self._paquete(0, t_ini - self.dt, med, "historia")

    def emitir(self, t):
        d = self.demora_s
        med = self._mias(medidas_de_fuente(self.fuente, t - self.dt - d, t - d))
        if not med:
            return None
        self.seq += 1
        return self._paquete(self.seq, t, med, self._origen())


def _es_tubo(texto):
    return isinstance(texto, str) and "endotrach" in texto.lower()


class Respirador(Dispositivo):
    """Respirador mecánico (VENT): periódico, condicional y con baja.

    Emite cada `dt` s los parámetros programados vigentes (fio2, fr_total), sosteniendo el último valor cargado; si en el
    flujo aparece una carga nueva de esas variables, toma el valor nuevo. No son mediciones nuevas: es el estado del equipo.
    Si aparece un dispositivo de oxígeno que no es tubo endotraqueal (extubación) emite un último paquete con
    estado = "baja" y deja de existir para el receptor."""
    tipo, prefijo, periodico = "respirador", "VENT", True

    @staticmethod
    def requerido(fuente, t_ini=0.0):
        """Regla de activación (se evalúa una sola vez, con la historia previa a t_ini):
        el último dispositivo de oxígeno registrado es un tubo endotraqueal; o, sin dispositivo registrado,
        hay fr_total (frecuencia del respirador) cargada en las 12 h previas."""
        med = fuente.historia(t_ini)["medidas"]
        disp = sorted((m for m in med if m[0] == "dispositivo_o2" and isinstance(m[3], str)), key=lambda m: m[1])
        if disp:
            return _es_tubo(disp[-1][3])
        return any(m[0] == "fr_total" and m[2] is not None and t_ini - VENTANA_FR_TOTAL_S <= m[1] <= t_ini for m in med)

    def __init__(self, fuente, dt_s=60.0, desfase_s=0.0, t_ini=0.0):
        super().__init__(fuente, dt_s, desfase_s)
        self.activo = True
        self._programado = {}
        for m in sorted(self._propias(fuente.historia(t_ini)["medidas"]), key=lambda m: m[1]):
            if m[2] is not None:
                self._programado[m[0]] = float(m[2])

    @staticmethod
    def _propias(medidas):
        return [m for m in medidas if m[0] in VARS_VENT]

    def historia(self, t_ini):
        h = self.fuente.historia(t_ini)
        return self._paquete(0, t_ini - self.dt, self._propias(h["medidas"]), "historia")

    def emitir(self, t):
        if not self.activo:
            return None
        ventana = sorted(medidas_de_fuente(self.fuente, t - self.dt, t), key=lambda m: m[1])
        for m in self._propias(ventana):
            if m[2] is not None:
                self._programado[m[0]] = float(m[2])
        if any(m[0] == "dispositivo_o2" and isinstance(m[3], str) and not _es_tubo(m[3]) for m in ventana):
            self.activo = False                                           # extubación: último paquete, de baja
            self.seq += 1
            return self._paquete(self.seq, t, [], self._origen(), estado="baja")
        self.seq += 1
        med = [(v, float(t), self._programado[v], None, "chartevents") for v in VARS_VENT if v in self._programado]
        return self._paquete(self.seq, t, med, self._origen())


_RITMO = None


def _ritmo_compartido():
    """Caché de latidos compartido por los seguimientos por segundo (se detectan una sola vez por tramo)."""
    global _RITMO
    if _RITMO is None:
        import senales
        _RITMO = senales.RitmoCache()
    return _RITMO


class SeguimientoMonitor(Dispositivo):
    """Segunda salida del MISMO monitor: un paquete por segundo con los valores derivados de sus ondas (seguimiento.py).

    Identificador MON-nn/1s, tipo "monitor" (una falla dirigida al monitor corta las dos salidas), cadencia 1 s y secuencia propia.
    Solo existe en las camas con señal continua (reproducción de la base). Variables nuevas (fc_1s, pa_inv_*_1s): no tocan las
    series por minuto ni los indicadores."""
    tipo, prefijo, periodico = "monitor", "MON", True

    def __init__(self, fuente, dt_s=1.0, desfase_s=0.0):
        super().__init__(fuente, dt_s, desfase_s)
        self.id = f"MON-{self.cama:02d}/1s"
        self.base, self.estadia = fuente.base, fuente.estadia

    @staticmethod
    def posible(fuente):
        import seguimiento
        if not hasattr(fuente, "base"):
            return False
        d = seguimiento.disponible(fuente.base, fuente.estadia)
        return bool(d and (d["ecg"] or d["abp"]))

    def historia(self, t_ini):
        return self._paquete(0, t_ini - self.dt, [], "historia")

    def emitir(self, t):
        import seguimiento
        v = seguimiento.valores(_ritmo_compartido(), self.base, self.estadia, float(t))
        med = [(var, float(t), v[var], None, "senal") for var in seguimiento.VARIABLES_1S if var in v]
        self.seq += 1
        return self._paquete(self.seq, t, med, self._origen())          # vacío = latido


_CLASES = {"MON": Monitor, "ENF": Enfermeria, "LAB": Laboratorio, "VENT": Respirador}


class Cama(Emisor):
    """Conjunto de dispositivos de una cama. Cumple la interfaz Emisor (emisores/contrato.py).
    El respirador (VENT) es condicional: si se pide pero la cama no lo requiere, simplemente no se crea."""

    def __init__(self, fuente, dispositivos=CODIGOS, dt_s=60.0, demora_lab_s=0.0, desfases=None, t_ini=0.0, seguimiento_s=None):
        self.fuente = fuente
        self.cama = int(fuente.cama)
        self.estadia = fuente.estadia
        self.dt = float(dt_s)
        desfases = desfases or {}
        for c in dispositivos:
            if c not in _CLASES:
                raise ValueError(f"dispositivo desconocido: {c} (disponibles: {', '.join(_CLASES)})")
        self.dispositivos = []
        for c in dispositivos:
            if c == "VENT" and not Respirador.requerido(fuente, t_ini):
                continue
            if c == "LAB":
                d = Laboratorio(fuente, dt_s, desfases.get(c, 0.0), demora_s=demora_lab_s)
            elif c == "VENT":
                d = Respirador(fuente, dt_s, desfases.get(c, 0.0), t_ini=t_ini)
            else:
                d = _CLASES[c](fuente, dt_s, desfases.get(c, 0.0))
            self.dispositivos.append(d)
        vent = next((d for d in self.dispositivos if isinstance(d, Respirador)), None)
        for d in self.dispositivos:
            if isinstance(d, Enfermeria):
                d.respirador = vent
        # orden de emisión: el respirador primero, para que al extubarse enfermería ya publique fio2 / fr_total ese mismo instante
        self._orden = sorted(self.dispositivos, key=lambda d: 0 if isinstance(d, Respirador) else 1)
        # seguimiento por segundo del monitor (segunda salida del MON): solo si se pide y la cama tiene señal continua
        self.seguimiento = None
        if seguimiento_s and "MON" in dispositivos and SeguimientoMonitor.posible(fuente):
            self.seguimiento = SeguimientoMonitor(fuente, seguimiento_s, desfases.get("MON", 0.0))

    def __getattr__(self, nombre):                         # lo demás (meta, eventos_esperados, origen...) viene del emisor de datos
        if nombre in ("fuente", "dispositivos", "_orden", "seguimiento"):
            raise AttributeError(nombre)
        return getattr(self.fuente, nombre)

    def datos_paciente(self):
        return self.fuente.datos_paciente()

    def historias(self, t_ini=0.0):
        h = [d.historia(t_ini) for d in self.dispositivos]
        if self.seguimiento is not None:
            h.append(self.seguimiento.historia(t_ini))
        return h

    def paquetes(self, t):
        return [p for p in (d.emitir(t) for d in self._orden) if p is not None]

    def paquetes_segundo(self, t):
        """Paquete del seguimiento por segundo del monitor en el instante t (lista vacía si la cama no lo tiene)."""
        return [self.seguimiento.emitir(t)] if self.seguimiento is not None else []

    def ids(self):
        return [d.id for d in self.dispositivos] + ([self.seguimiento.id] if self.seguimiento is not None else [])


def envolver(fuentes, dispositivos=CODIGOS, dt_s=60.0, demora_lab_s=0.0, desfases=None, t_ini=0.0, seguimiento_s=None):
    return [Cama(f, dispositivos, dt_s, demora_lab_s, desfases, t_ini, seguimiento_s) for f in fuentes]
