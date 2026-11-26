# -*- coding: utf-8 -*-
"""
emisores/contrato.py — Contrato entre los emisores y la central.

La central (receptor, motor de reglas, interfaz) solo conoce PAQUETES. Cualquier cosa que produzca paquetes con este
formato puede alimentarla: la reproducción de la base de datos (esta versión) o, en el futuro, un adaptador que traduzca
el protocolo de un equipo real (por ejemplo HL7 v2) a este mismo formato.

PAQUETE (diccionario)
    cama              int     número de cama (1 a 15)
    seq               int     número de secuencia propio del dispositivo (0 = historia previa, no cuenta como flujo)
    t_emision         float   instante de emisión, en segundos del reloj común
    origen            str     procedencia: "historia" (paquete seq 0) o "replay" (reproducción de la base);
                              un equipo real usaría otro valor, por ejemplo "equipo"
    medidas           lista   tuplas (variable, t_medicion, valor, texto, fuente); vacía = latido
  opcionales
    dispositivo       str     identificador del equipo, por ejemplo "MON-03". Si falta, el receptor asume "MON-<cama>"
    tipo_dispositivo  str     "monitor" | "enfermeria" | "laboratorio" | "respirador"
    cadencia_s        float   período nominal (None si el dispositivo emite por evento)
    estado            str     "baja" avisa que el dispositivo se retira (por ejemplo el respirador al extubar)

EMISOR (clase base)
    cama                      número de cama
    estadia                   identificador de la estadía (si la fuente lo conoce)
    datos_paciente()          dict con la ficha del paciente de la cama (el receptor la registra)
    historias(t_ini)          lista de paquetes de historia previa a t_ini (seq 0)
    paquetes(t)               lista de paquetes que corresponden al instante t (puede estar vacía)
    paquetes_segundo(t)       (opcional) paquetes de la salida por segundo del monitor

El emisor NO sabe nada de la central y NO lee datos posteriores a t.
"""

CAMPOS_OBLIGATORIOS = ("cama", "seq", "t_emision", "origen", "medidas")
CAMPOS_OPCIONALES = ("dispositivo", "tipo_dispositivo", "cadencia_s", "estado")
TIPOS_DISPOSITIVO = ("monitor", "enfermeria", "laboratorio", "respirador")
FUENTES_MEDIDA = ("numericos", "chartevents", "calculado", "labevents", "senal")


def validar_paquete(p):
    """Devuelve la lista de problemas del paquete (vacía si cumple el contrato). No modifica el paquete."""
    errores = []
    if not isinstance(p, dict):
        return ["el paquete no es un diccionario"]
    for c in CAMPOS_OBLIGATORIOS:
        if c not in p:
            errores.append(f"falta el campo obligatorio '{c}'")
    if errores:
        return errores
    try:
        if int(p["cama"]) < 1:
            errores.append("cama debe ser un entero positivo")
    except (TypeError, ValueError):
        errores.append("cama no es un entero")
    try:
        if int(p["seq"]) < 0:
            errores.append("seq no puede ser negativo")
    except (TypeError, ValueError):
        errores.append("seq no es un entero")
    try:
        float(p["t_emision"])
    except (TypeError, ValueError):
        errores.append("t_emision no es un número")
    if not isinstance(p["origen"], str) or not p["origen"]:
        errores.append("origen debe ser un texto no vacío")
    if "tipo_dispositivo" in p and p["tipo_dispositivo"] not in TIPOS_DISPOSITIVO:
        errores.append(f"tipo_dispositivo desconocido: {p['tipo_dispositivo']}")
    if not isinstance(p["medidas"], (list, tuple)):
        errores.append("medidas debe ser una lista")
        return errores
    for i, m in enumerate(p["medidas"]):
        if not isinstance(m, (list, tuple)) or len(m) != 5:
            errores.append(f"medidas[{i}] debe tener 5 elementos (variable, t_medicion, valor, texto, fuente)")
            continue
        if not isinstance(m[0], str) or not m[0]:
            errores.append(f"medidas[{i}]: la variable debe ser un texto")
        try:
            float(m[1])
        except (TypeError, ValueError):
            errores.append(f"medidas[{i}]: t_medicion no es un número")
        if m[2] is not None:
            try:
                float(m[2])
            except (TypeError, ValueError):
                errores.append(f"medidas[{i}]: valor no es un número ni None")
    return errores


def normalizar_paquete(p):
    """Copia del paquete con los tipos del contrato (cama y seq enteros, tiempos reales, medidas como tuplas).
    Lanza ValueError si el paquete no cumple el contrato."""
    errores = validar_paquete(p)
    if errores:
        raise ValueError("; ".join(errores))
    q = dict(p)
    q["cama"], q["seq"], q["t_emision"] = int(p["cama"]), int(p["seq"]), float(p["t_emision"])
    q["medidas"] = [(m[0], float(m[1]), None if m[2] is None else float(m[2]), m[3], m[4]) for m in p["medidas"]]
    return q


class Emisor:
    """Interfaz que cumple todo lo que publica paquetes para la central."""
    cama = None
    estadia = None

    def datos_paciente(self):
        raise NotImplementedError

    def historias(self, t_ini=0.0):
        raise NotImplementedError

    def paquetes(self, t):
        raise NotImplementedError

    def paquetes_segundo(self, t):
        return []

    def ids(self):
        return []
