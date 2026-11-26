# -*- coding: utf-8 -*-
"""
roles.py — Perfiles de operador y matriz de permisos de la central de monitoreo.

Por qué existe: los permisos estaban repartidos en la interfaz como dos banderas (jefatura / bioingeniería). Con seis perfiles
conviene tenerlos en un solo lugar, sin dependencias de Streamlit, para poder probarlos (test_roles.py) y documentarlos.

Reglas:
  * Los cuatro perfiles originales conservan exactamente lo que podían hacer hasta ahora (compatibilidad).
  * «Médico intensivista de turno» actúa sobre el paciente: reconoce alarmas, ordena ingresos, altas y óbitos. No cambia dotación
    ni equipamiento.
  * «Auditoría (solo lectura)» ve todo y no cambia nada: no reconoce alarmas, no emite órdenes ADT, no edita dotación ni
    equipamiento y no reinicia la corrida. Es el perfil de la lectura del tablero por una persona ajena a la operación.
  * Lo que registra el sistema solo (apertura de la corrida, inicio y fin de las alarmas que detecta el motor) no es una acción del
    operador y se registra igual con cualquier perfil.
"""

ROL_BIOINGENIERIA = "bioingenieria"
ROL_SOPORTE = "soporte"
ROL_JEFATURA = "jefatura"
ROL_ENFERMERIA = "enfermeria"
ROL_MEDICO = "medico"
ROL_AUDITORIA = "auditoria"

# Lista del selector de ingreso. La clave es el texto exacto que se muestra y se registra como operador.
OPERADORES = {
    "ING. GOMEZ, MAXIMO (BIOMEDICA)": ROL_BIOINGENIERIA,
    "ING. MENDEZ QUIROGA, CELESTE (SOPORTE)": ROL_SOPORTE,
    "DR. OLMOS, CARLOS (JEFATURA)": ROL_JEFATURA,
    "LIC. ENFERMERIA (TURNO)": ROL_ENFERMERIA,
    "DR. INTENSIVISTA (MEDICO DE TURNO)": ROL_MEDICO,
    "AUDITORIA (SOLO LECTURA)": ROL_AUDITORIA,
}

ROLES_NOMBRE = {
    ROL_BIOINGENIERIA: "Bioingeniería",
    ROL_SOPORTE: "Soporte técnico",
    ROL_JEFATURA: "Jefatura",
    ROL_ENFERMERIA: "Enfermería",
    ROL_MEDICO: "Médico intensivista de turno",
    ROL_AUDITORIA: "Auditoría (solo lectura)",
}

# Acciones que cambian algo. Ver el tablero, las vistas y los indicadores está permitido a todos los perfiles.
ACCIONES = {
    "reconocer_alarma": "Reconocer una alarma",
    "ordenar_ingreso": "Ordenar el ingreso de un paciente a una cama",
    "ordenar_egreso": "Ordenar alta, traslado u óbito (libera la cama)",
    "reiniciar_corrida": "Reiniciar la simulación (abre una corrida nueva)",
    "editar_dotacion": "Actualizar la dotación declarada de personal",
    "ver_dotacion": "Ver la dotación declarada y el control de relaciones",
    "mover_equipo": "Registrar el traslado de un equipo",
    "configurar_alarma_sonora": "Activar o desactivar la alarma audible",
}

_TODO = set(ACCIONES)
PERMISOS = {
    ROL_BIOINGENIERIA: {"reconocer_alarma", "ordenar_ingreso", "ordenar_egreso", "reiniciar_corrida", "mover_equipo", "configurar_alarma_sonora"},
    ROL_SOPORTE: {"reconocer_alarma", "ordenar_ingreso", "ordenar_egreso", "reiniciar_corrida", "mover_equipo", "configurar_alarma_sonora"},
    ROL_JEFATURA: set(_TODO),
    ROL_ENFERMERIA: {"reconocer_alarma", "ordenar_ingreso", "ordenar_egreso", "reiniciar_corrida", "configurar_alarma_sonora"},
    ROL_MEDICO: {"reconocer_alarma", "ordenar_ingreso", "ordenar_egreso", "reiniciar_corrida", "ver_dotacion", "configurar_alarma_sonora"},
    ROL_AUDITORIA: {"ver_dotacion"},
}

MOTIVO_NEGADO = {
    ROL_AUDITORIA: "El perfil de Auditoría es de solo lectura: no puede modificar nada.",
}


def rol_de(operador):
    """Rol de un operador del selector; un nombre desconocido no recibe ningún permiso de escritura."""
    return OPERADORES.get(operador)


def puede(operador, accion):
    if accion not in ACCIONES:
        raise KeyError(f"Acción desconocida: {accion}")
    return accion in PERMISOS.get(rol_de(operador), set())


def mensaje_negado(operador, accion):
    rol = rol_de(operador)
    base = MOTIVO_NEGADO.get(rol, f"El perfil «{ROLES_NOMBRE.get(rol, 'desconocido')}» no tiene permiso para: "
                                   f"{ACCIONES[accion].lower()}.")
    return f"ACCESO RESTRINGIDO: {base}"


def matriz():
    """Filas (acción, {rol: bool}) para mostrar la matriz de permisos en la ayuda y en los documentos."""
    return [(ACCIONES[a], {r: (a in PERMISOS[r]) for r in PERMISOS}) for a in ACCIONES]
