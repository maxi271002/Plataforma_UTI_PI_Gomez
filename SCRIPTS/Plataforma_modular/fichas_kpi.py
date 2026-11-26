# -*- coding: utf-8 -*-
"""
fichas_kpi.py — Fichas técnicas de los indicadores de la plataforma (sin Streamlit).

Cada indicador tiene una ficha con los elementos que propone la metodología de diseño de indicadores de gestión
(Monroy González y Simbaqueba Prieto, 2017, a partir de DAFP 2012 y DNP 2009): nombre, descripción, unidad de medida, fórmula de
cálculo, frecuencia de medición, fuente de información, responsable de la medición y responsable del análisis. Se agregan dos campos
para que cada cifra sea verificable (dónde se calcula, cómo se reproduce) y uno para las limitaciones.

Decisiones de diseño:
  * NO hay metas, rangos de referencia ni semáforos: el campo «meta» lo dice expresamente. La interpretación de cada valor queda a cargo
    del profesional que lo revisa (criterio de la plataforma).
  * Los indicadores históricos salen de la cohorte MIMIC-III Demo (kpis_gestion_demo.py), no de la unidad simulada.
  * Los indicadores en vivo se calculan al instante simulado del reloj, con los datos que la plataforma tiene hasta ese instante.
  * La ficha histórica se completa con el CSV de resultados (unidad, estado y subgrupos), de modo que no se desfasa de lo que se muestra;
    una prueba automática verifica que todo indicador del CSV tiene su ficha y viceversa.

Uso:  python fichas_kpi.py     -> escribe fichas_kpi.csv (una fila por indicador) junto a este archivo.
"""
from pathlib import Path

import pandas as pd

AQUI = Path(__file__).resolve().parent

AMBITO_HIST = "Histórico (cohorte MIMIC-III Demo)"
AMBITO_VIVO = "En vivo (unidad simulada)"
AMBITO_ALARMAS = "En vivo · alarmas"
AMBITO_CALIDAD = "En vivo · calidad de datos del enlace"
AMBITOS = (AMBITO_VIVO, AMBITO_ALARMAS, AMBITO_CALIDAD, AMBITO_HIST)

META_SIN = "Sin meta definida. No se muestran rangos ni semáforos: la interpretación queda a cargo del profesional."
RESP_MEDICION_HIST = "Plataforma (cálculo automático: kpis_gestion_demo.py)"
RESP_MEDICION_VIVO = "Plataforma (cálculo automático al instante simulado)"
RESP_ANALISIS = "A definir por la unidad (la plataforma no lo asigna)"
FRECUENCIA_HIST = "Por cohorte: se recalcula al ejecutar kpis_gestion_demo.py"
FRECUENCIA_VIVO = "Continua: se recalcula en cada actualización de la pantalla, hasta el instante simulado t"
VERIFICACION_HIST = ("Reproducible con kpis_gestion_demo.py; los archivos de la Demo se verifican contra su SHA256SUMS.txt "
                     "(kpis_gestion_demo.json). El resultado trae numerador, denominador y n.")
LIMITE_HIST = "Cohorte de 100 pacientes de la MIMIC-III Demo: no representa a la unidad simulada. Fechas desplazadas por paciente."
DONDE_HIST = "kpis_gestion_demo.py → kpis_gestion_demo.csv"
DONDE_PANEL = "Interfaz_uti_db.py · INDICADORES DE GESTION · PANEL GENERAL"

CAMPOS = ["ambito", "categoria", "indicador", "descripcion", "unidad", "formula", "frecuencia", "fuente", "responsable_medicion",
          "responsable_analisis", "meta", "donde_se_calcula", "verificacion", "limitaciones", "estado", "subgrupos"]


def _hist(categoria, indicador, unidad, descripcion, formula, fuente, limitaciones="", estado="calculado"):
    return {"ambito": AMBITO_HIST, "categoria": categoria, "indicador": indicador, "descripcion": descripcion, "unidad": unidad,
            "formula": formula, "frecuencia": FRECUENCIA_HIST, "fuente": fuente, "responsable_medicion": RESP_MEDICION_HIST,
            "responsable_analisis": RESP_ANALISIS, "meta": META_SIN, "donde_se_calcula": DONDE_HIST,
            "verificacion": VERIFICACION_HIST, "limitaciones": (limitaciones + " " + LIMITE_HIST).strip(), "estado": estado}


def _vivo(ambito, indicador, unidad, descripcion, formula, fuente, donde=DONDE_PANEL, limitaciones="", frecuencia=FRECUENCIA_VIVO,
          verificacion=""):
    return {"ambito": ambito, "categoria": ambito, "indicador": indicador, "descripcion": descripcion, "unidad": unidad, "formula": formula,
            "frecuencia": frecuencia, "fuente": fuente, "responsable_medicion": RESP_MEDICION_VIVO,
            "responsable_analisis": RESP_ANALISIS, "meta": META_SIN, "donde_se_calcula": donde,
            "verificacion": verificacion or "Se puede rehacer a mano con las tablas de la fuente indicada.",
            "limitaciones": limitaciones, "estado": "calculado"}


# ---------------------------------------------------------------------------------------------------------------- históricos
_ADM, _ICU, _PAC, _DX, _PR = "ADMISSIONS", "ICUSTAYS", "PATIENTS", "DIAGNOSES_ICD", "PROCEDURES_ICD"
_PCT = "%"
_ADM_UTI = "admisiones con al menos una estadía en UTI"

FICHAS_HISTORICAS = [
    _hist("Volumen", "Pacientes", "pacientes", "Cantidad de pacientes de la cohorte.", "Pacientes distintos (subject_id).", _PAC),
    _hist("Volumen", "Admisiones hospitalarias con estadía en UTI", "admisiones",
          "Internaciones que pasaron por la UTI al menos una vez.", "Admisiones distintas (hadm_id) con al menos una fila en ICUSTAYS.",
          f"{_ADM}, {_ICU}"),
    _hist("Volumen", "Estadías en UTI", "estadías", "Cantidad de estadías en UTI (una admisión puede tener varias).",
          "Filas de ICUSTAYS.", _ICU),
    _hist("Volumen", "Días-paciente en UTI", "días", "Carga asistencial acumulada de la cohorte.",
          "Suma de la duración de cada estadía en UTI (ICUSTAYS.los, en días).", _ICU),
    _hist("Mortalidad", "Mortalidad en UTI", _PCT, "Fallecimientos ocurridos en la UTI sobre los egresos de UTI.",
          "100 × estadías con muerte en UTI / estadías en UTI. Muerte en UTI: la de la última estadía de la admisión, hasta 1 h después del egreso.",
          f"{_ADM} (deathtime), {_ICU} (outtime)", "La ventana de 1 h es una convención del cálculo, no una definición clínica."),
    _hist("Mortalidad", "Mortalidad hospitalaria", _PCT, "Fallecidos durante la internación sobre las admisiones con UTI.",
          "100 × admisiones con hospital_expire_flag = 1 / admisiones con estadía en UTI.", _ADM),
    _hist("Mortalidad", "Mortalidad hospitalaria posterior al egreso de UTI", _PCT,
          "Fallecidos en el hospital que no murieron en la UTI, sobre las admisiones con UTI.",
          "100 × (muertes hospitalarias − muertes en UTI) / admisiones con estadía en UTI.", f"{_ADM}, {_ICU}"),
    _hist("Mortalidad", "Mortalidad bruta por paciente (expire_flag)", _PCT,
          "Se calcularía como pacientes con expire_flag = 1 sobre pacientes.", "100 × pacientes con expire_flag = 1 / pacientes.", _PAC,
          "No informativa: los 100 pacientes de la Demo tienen expire_flag = 1, por lo que no se muestra un valor.", estado="no informativa"),
    _hist("Estancia", "Estancia en UTI: media", "días", "Duración promedio de una estadía en UTI.", "Media de ICUSTAYS.los.", _ICU),
    _hist("Estancia", "Estancia en UTI: mediana", "días", "Duración central de una estadía en UTI.", "Mediana de ICUSTAYS.los.", _ICU),
    _hist("Estancia", "Estancia en UTI: percentil 25", "días", "Duración por debajo de la cual queda el 25 % de las estadías.",
          "Percentil 25 de ICUSTAYS.los.", _ICU),
    _hist("Estancia", "Estancia en UTI: percentil 75", "días", "Duración por debajo de la cual queda el 75 % de las estadías.",
          "Percentil 75 de ICUSTAYS.los.", _ICU),
    _hist("Estancia", "Estancia en UTI: máxima", "días", "Estadía en UTI más larga de la cohorte.", "Máximo de ICUSTAYS.los.", _ICU),
    _hist("Estancia", "Pacientes de larga estadía (> 7 días en UTI)", _PCT, "Estadías que superan los 7 días.",
          "100 × estadías con ICUSTAYS.los > 7 días / estadías en UTI.", _ICU, "El corte de 7 días es una convención del cálculo."),
    _hist("Estancia", "Estancia hospitalaria: media", "días", "Duración promedio de la internación de las admisiones con UTI.",
          "Media de (dischtime − admittime), admisiones con estadía en UTI.", _ADM),
    _hist("Estancia", "Estancia hospitalaria: mediana", "días", "Duración central de la internación de las admisiones con UTI.",
          "Mediana de (dischtime − admittime), admisiones con estadía en UTI.", _ADM),
    _hist("Reingreso", "Reingreso a UTI dentro de las 48 h del egreso", _PCT,
          "Egresos de UTI con vida seguidos de otra estadía en UTI de la misma internación dentro de las 48 h.",
          "100 × egresos con vida con nueva estadía en UTI ≤ 48 h / egresos de UTI con vida.", f"{_ICU}, {_ADM}",
          "Solo cuenta reingresos dentro de la misma internación."),
    _hist("Reingreso", "Reingreso a UTI en la misma internación (cualquier momento)", _PCT,
          "Egresos de UTI con vida seguidos de otra estadía en UTI de la misma internación.",
          "100 × egresos con vida con nueva estadía en UTI / egresos de UTI con vida.", f"{_ICU}, {_ADM}"),
    _hist("Ingresos", "Admisiones según unidad de ingreso a UTI", _PCT,
          "Reparto de las admisiones según la primera unidad de UTI (MICU clínica, SICU quirúrgica, CCU coronaria, TSICU trauma-quirúrgica, CSRU cirugía cardíaca).",
          "100 × admisiones cuya primera unidad es X / admisiones con UTI.", _ICU),
    _hist("Ingresos", "Admisiones según tipo de ingreso", _PCT, "Reparto de las admisiones según emergencia, urgente o electiva.",
          "100 × admisiones de tipo X / admisiones con UTI.", _ADM + " (admission_type)"),
    _hist("Ingresos", "Admisiones según procedencia", _PCT, "Reparto de las admisiones según el lugar de procedencia.",
          "100 × admisiones con procedencia X / admisiones con UTI.", _ADM + " (admission_location)"),
    _hist("Por unidad", "Estancia en UTI: mediana", "días", "Mediana de la estancia de las estadías que comenzaron en cada unidad.",
          "Mediana de ICUSTAYS.los por primera unidad de cuidado.", _ICU),
    _hist("Por unidad", "Mortalidad hospitalaria", _PCT, "Fallecidos en la internación según la unidad de primer ingreso a UTI.",
          "100 × admisiones con hospital_expire_flag = 1 en la unidad X / admisiones cuya primera unidad es X.", f"{_ADM}, {_ICU}",
          "Cada unidad tiene pocas admisiones: las proporciones son inestables."),
    _hist("Demografía", "Edad: mediana", "años", "Edad central de los pacientes a su primera entrada en UTI.",
          "Mediana de (intime − dob) / 365,2425 días, primera entrada en UTI de cada paciente.", f"{_PAC} (dob), {_ICU} (intime)",
          "Los pacientes de 89 años o más se cuentan como 90: MIMIC anonimiza su edad real."),
    _hist("Demografía", "Pacientes según edad", _PCT, "Reparto de los pacientes por banda de edad (< 45, 45-64, 65-74, 75-88, ≥ 89).",
          "100 × pacientes en la banda X / pacientes.", f"{_PAC}, {_ICU}"),
    _hist("Demografía", "Pacientes según sexo", _PCT, "Reparto de los pacientes por sexo registrado.",
          "100 × pacientes de sexo X / pacientes.", _PAC + " (gender)"),
    _hist("Destino al alta", "Admisiones según destino al alta hospitalaria", _PCT,
          "Reparto de las admisiones según el destino al alta (DEAD/EXPIRED = fallecido).",
          "100 × admisiones con destino X / admisiones con UTI.", _ADM + " (discharge_location)"),
    _hist("Soporte ventilatorio", "Admisiones con ventilación mecánica invasiva", _PCT,
          "Admisiones con procedimiento de ventilación mecánica invasiva registrado.",
          "100 × admisiones con CIE-9-CM 96.70, 96.71 o 96.72 / admisiones con UTI.", _PR,
          "Depende de la codificación del procedimiento; puede haber subregistro."),
    _hist("Soporte ventilatorio", "Admisiones con diagnóstico de neumonía asociada a ventilación", "admisiones",
          "Conteo de admisiones con el diagnóstico de neumonía asociada a ventilación.",
          "Admisiones con CIE-9-CM 997.31 entre las admisiones con UTI.", _DX,
          "Es un conteo, no una tasa: la Demo no trae los días de ventilación."),
    _hist("No calculable con los datos disponibles", "Tasa de ocupación de camas", "",
          "Camas ocupadas sobre camas disponibles de la unidad.", "100 × camas ocupadas / capacidad de la unidad.",
          "No disponible en la Demo",
          "No se conoce la capacidad de la unidad y las fechas están desplazadas por paciente (no hay calendario común). "
          "La ocupación de la unidad simulada se muestra en vivo (ver «Ocupación de camas»).", estado="no calculable"),
    _hist("No calculable con los datos disponibles", "Rotación de personal / horas extra / ausentismo", "",
          "Indicadores de recursos humanos de la unidad.", "Según la definición institucional.", "Datos de la institución (no están en la Demo)",
          "No existen en la Demo; requieren datos de la institución.", estado="no calculable"),
    _hist("No calculable con los datos disponibles", "Razón de mortalidad estandarizada (SMR)", "",
          "Mortalidad observada sobre mortalidad esperada.", "Muertes observadas / muertes esperadas (según SAPS II o APACHE II).",
          "No disponible en la Demo",
          "La Demo no trae la mortalidad esperada; hace falta calcular SAPS II o APACHE II con los datos completos.", estado="no calculable"),
    _hist("No calculable con los datos disponibles", "Relación enfermero-paciente y médico-paciente observada", "",
          "Dotación observada por paciente en cada turno.", "Profesionales de turno / pacientes a cargo.",
          "Datos de la institución (no están en la Demo)",
          "La Demo no registra la dotación por turno; se usan los valores cargados en el panel de dotación.", estado="no calculable"),
    _hist("No calculable con los datos disponibles", "Extubación no planificada y fracaso de intubación", "",
          "Eventos de extubación no planificada y de fracaso de intubación.", "Eventos / procedimientos, según la definición institucional.",
          "No disponible en las tablas usadas", "No hay un registro directo y confiable en las tablas usadas.", estado="no calculable"),
    _hist("No calculable con los datos disponibles", "Incidencia de neumonía asociada a ventilación (por 100 días)", "",
          "Casos de neumonía asociada a ventilación por cada 100 días de ventilación.",
          "100 × casos / días de ventilación mecánica.", "No disponible en las tablas usadas", "Faltan los días de ventilación mecánica.",
          estado="no calculable"),
]

# ---------------------------------------------------------------------------------------------------------------- en vivo
_ESCORE = "scores_clinicos.calcular (datos de la estadía hasta el instante t)"
_RX = "Solo con ORIGEN = EMISORES VIRTUALES: sin receptor no hay paquetes que controlar."

FICHAS_VIVAS = [
    _vivo(AMBITO_VIVO, "Ocupación de camas", "%", "Proporción de las camas de la unidad con un paciente asignado.",
          "100 × camas ocupadas / camas totales.", "Órdenes de ingreso y egreso (ADT, plataforma_uti.db) sobre las camas de benchmark_uti.db",
          limitaciones="Depende de las órdenes ADT cargadas en la corrida."),
    _vivo(AMBITO_VIVO, "Estancia hasta ahora (promedio)", "días", "Tiempo promedio que llevan en la unidad los pacientes presentes.",
          "Media de (t − instante de ingreso de la estadía) / 86 400 s, camas ocupadas.", "Ficha de la estadía en benchmark_uti.db (BaseUTI.dias_estancia)"),
    _vivo(AMBITO_VIVO, "Camas con NEWS2 ≥ 5", "camas", "Cantidad de camas cuyo puntaje NEWS2 alcanza o supera 5 al instante t.",
          "Conteo de camas ocupadas con NEWS2 ≥ 5.", _ESCORE,
          limitaciones="El corte 5 es el propio del puntaje NEWS2; se informa el conteo, no una conclusión clínica. Puntaje calculado con los datos disponibles."),
    _vivo(AMBITO_VIVO, "NEWS2 promedio", "puntos", "Promedio del puntaje NEWS2 de las camas con puntaje calculable.",
          "Media de NEWS2 de las camas ocupadas con valor.", _ESCORE),
    _vivo(AMBITO_VIVO, "Camas con qSOFA positivo", "camas", "Camas con qSOFA de 2 o más al instante t.",
          "Conteo de camas ocupadas con qSOFA ≥ 2.", _ESCORE, limitaciones="Se informa el conteo; no una conclusión clínica."),
    _vivo(AMBITO_VIVO, "SOFA parcial promedio (≥)", "puntos", "Promedio del SOFA parcial: solo suma los componentes con dato disponible, por lo que es un mínimo.",
          "Media del SOFA parcial de las camas ocupadas con valor.", _ESCORE, limitaciones="Es un valor mínimo: componentes sin dato no suman."),
    _vivo(AMBITO_ALARMAS, "Alarmas registradas", "alarmas", "Alarmas detectadas por el motor de reglas en la corrida.",
          "Conteo de eventos de alarma de la corrida.", "Tabla eventos (plataforma_uti.db)",
          limitaciones="Las alarmas se registran mientras MONITOREO CLINICO está abierto."),
    _vivo(AMBITO_ALARMAS, "Alarmas activas", "alarmas", "Alarmas cuya condición sigue cumpliéndose.",
          "Conteo de eventos de alarma de la corrida sin instante de cierre.", "Tabla eventos (plataforma_uti.db)"),
    _vivo(AMBITO_ALARMAS, "Tiempo medio hasta reconocer", "s", "Cuánto tarda un operador en reconocer una alarma, en promedio.",
          "Media de (instante de reconocimiento − instante de inicio), alarmas reconocidas.", "Tabla eventos (plataforma_uti.db)",
          limitaciones="Solo cuenta alarmas reconocidas; es un recuento, no califica el tiempo."),
    _vivo(AMBITO_ALARMAS, "Mediana hasta reconocer", "min", "Mediana del tiempo hasta reconocer, menos sensible a casos extremos que el promedio.",
          "Mediana de (instante de reconocimiento − instante de inicio), alarmas reconocidas.", "Tabla eventos (plataforma_uti.db)",
          donde="registro.py · totales_alarmas / resumen_alarmas (modo REGISTRO Y TRAZABILIDAD)",
          verificacion="Cubierto por pruebas automáticas (test_registro.py: ciclo de vida de las alarmas)."),
    _vivo(AMBITO_ALARMAS, "Alarmas sin reconocer", "alarmas", "Alarmas que ningún operador reconoció hasta el instante t.",
          "Conteo de eventos de alarma sin instante de reconocimiento hasta t.", "Tabla eventos (plataforma_uti.db)",
          donde="registro.py · totales_alarmas (modo REGISTRO Y TRAZABILIDAD)",
          verificacion="Cubierto por pruebas automáticas (test_registro.py: ciclo de vida de las alarmas)."),
    _vivo(AMBITO_CALIDAD, "Paquetes recibidos", "paquetes", "Paquetes que el receptor aceptó desde los emisores.",
          "Conteo de paquetes recibidos por el receptor.", "Receptor (receptor.py)", limitaciones=_RX),
    _vivo(AMBITO_CALIDAD, "Medidas rechazadas", "medidas", "Valores que el receptor no guarda por ser imposibles (p. ej. SpO2 = 0).",
          "Conteo de medidas con rechazo de rango.", "Receptor (receptor.py)", limitaciones=_RX),
    _vivo(AMBITO_CALIDAD, "Eventos de calidad", "eventos", "Eventos de calidad de datos: congelado, sin actualización, pérdida de comunicación, duplicado, fuera de orden, hueco de secuencia, baja de dispositivo, rechazo de rango.",
          "Conteo de eventos del receptor hasta t.", "Receptor (receptor.py)", limitaciones=_RX),
    _vivo(AMBITO_CALIDAD, "Dispositivos en línea / sin comunicación", "dispositivos", "Cuántos dispositivos periódicos comunican a ritmo normal y cuántos llevan silencio.",
          "Conteo por estado según el último paquete recibido y la cadencia declarada del dispositivo.", "Receptor (estado_dispositivos)",
          limitaciones=_RX + " Enfermería y laboratorio envían solo cuando hay un registro nuevo: su silencio es normal."),
    _vivo(AMBITO_CALIDAD, "Paquetes faltantes", "paquetes", "Huecos en la secuencia numérica de cada dispositivo.",
          "Suma de números de secuencia que no llegaron, por dispositivo.", "Receptor (estado_dispositivos)", limitaciones=_RX),
    _vivo(AMBITO_CALIDAD, "Latencia media", "s", "Tiempo entre la medición y la recepción del dato.",
          "Media de (instante de recepción − instante de medición), por dispositivo.", "Receptor (tabla_latencias)",
          limitaciones=_RX + " En la reproducción de la base los instantes coinciden; con equipos reales reflejaría el retardo de red."),
]

FICHAS = FICHAS_VIVAS + FICHAS_HISTORICAS

ROTULOS = {"ambito": "Ámbito", "categoria": "Categoría", "indicador": "Indicador", "descripcion": "Descripción", "unidad": "Unidad de medida",
           "formula": "Fórmula de cálculo", "frecuencia": "Frecuencia de medición", "fuente": "Fuente de información",
           "responsable_medicion": "Responsable de la medición", "responsable_analisis": "Responsable del análisis", "meta": "Meta",
           "donde_se_calcula": "Dónde se calcula", "verificacion": "Verificación", "limitaciones": "Limitaciones", "estado": "Estado",
           "subgrupos": "Subgrupos"}


def tabla_fichas(kp=None, ambito=None):
    """DataFrame con una fila por ficha. Si se pasa `kp` (kpis_gestion_demo.csv), las fichas históricas toman de ahí la unidad,
    el estado y la lista de subgrupos, para que no se desfasen de lo que se muestra. `ambito`: filtra por uno o varios ámbitos."""
    df = pd.DataFrame(FICHAS).reindex(columns=CAMPOS)
    df["subgrupos"] = ""
    if kp is not None and not kp.empty:
        k = kp.copy()
        k["subgrupo"] = k["subgrupo"].fillna("").astype(str)
        for i, f in df[df["ambito"] == AMBITO_HIST].iterrows():
            filas = k[(k["categoria"] == f["categoria"]) & (k["indicador"] == f["indicador"])]
            if filas.empty:
                continue
            unidad = filas["unidad"].iloc[0]
            df.at[i, "unidad"] = "" if pd.isna(unidad) else str(unidad)
            df.at[i, "estado"] = str(filas["estado"].iloc[0])
            df.at[i, "subgrupos"] = ", ".join(s for s in filas["subgrupo"] if s)
    if ambito:
        df = df[df["ambito"].isin([ambito] if isinstance(ambito, str) else list(ambito))]
    return df.reset_index(drop=True)


def faltantes(kp):
    """Control de cobertura: (indicadores del CSV sin ficha, fichas históricas sin fila en el CSV)."""
    en_csv = set(zip(kp["categoria"], kp["indicador"]))
    en_fichas = {(f["categoria"], f["indicador"]) for f in FICHAS_HISTORICAS}
    return sorted(en_csv - en_fichas), sorted(en_fichas - en_csv)


def main():
    ruta_csv = AQUI / "kpis_gestion_demo.csv"
    kp = pd.read_csv(ruta_csv, encoding="utf-8-sig") if ruta_csv.exists() else None
    df = tabla_fichas(kp)
    salida = AQUI / "fichas_kpi.csv"
    df.to_csv(salida, index=False, encoding="utf-8-sig")
    print(f"{len(df)} fichas escritas en {salida}")
    if kp is not None:
        sin_ficha, sin_fila = faltantes(kp)
        if sin_ficha or sin_fila:
            print("ATENCIÓN. Sin ficha:", sin_ficha, "| ficha sin indicador en el CSV:", sin_fila)


if __name__ == "__main__":
    main()
