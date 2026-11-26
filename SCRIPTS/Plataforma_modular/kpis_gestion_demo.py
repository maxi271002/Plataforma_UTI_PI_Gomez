# -*- coding: utf-8 -*-
"""
kpis_gestion_demo.py — Indicadores de gestión calculados con la MIMIC-III Clinical Database Demo (100 pacientes).

Por qué existe: el banco de pruebas de 15 camas no tiene estadías históricas (la unidad real no entregó datos de
gestión), así que mortalidad, estancia, reingresos, etc. se calculan sobre las estadías en UTI de los 100 pacientes de la
Demo. Es una cohorte de referencia pública, NO la historia de la unidad simulada.

Uso (desde la carpeta Plataforma):
    python kpis_gestion_demo.py                     -> usa config.CARPETA_DEMO
    python kpis_gestion_demo.py RUTA_A_LA_DEMO      -> otra carpeta con los CSV de la Demo
Salida (junto a este script; la interfaz las lee, no necesita la Demo):
    kpis_gestion_demo.csv     un renglón por indicador (y subgrupo): valor, unidad, numerador, denominador, definición
    kpis_gestion_demo.json    metadatos: origen, hashes de los archivos usados, advertencias

Sólo lee la Demo; no toca benchmark_uti.db ni ninguna otra base.

Advertencias que acompañan a los resultados (ver `ADVERTENCIAS`):
  * En la Demo los 100 pacientes tienen expire_flag = 1 (todos fallecieron en algún momento): la "mortalidad bruta" por
    paciente no es informativa; se usa la mortalidad HOSPITALARIA por admisión (hospital_expire_flag).
  * Las fechas están desplazadas por paciente, pero las duraciones se conservan: estancias y tiempos son válidos;
    ocupación y rotación de camas no (no hay un calendario común ni se conoce la capacidad).
"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

AQUI = Path(__file__).resolve().parent
TOL_MUERTE_UTI_H = 1.0          # una muerte hospitalaria hasta 1 h después del egreso de UTI se atribuye a la UTI
LARGA_ESTADIA_D = 7.0
REINGRESO_H = 48.0
PROC_VM_INVASIVA = {"9670", "9671", "9672"}     # CIE-9-CM: ventilación mecánica invasiva (<96 h, ≥96 h, duración no especificada)
DX_NAVM = "99731"                                # CIE-9-CM: neumonía asociada a ventilación mecánica
ARCHIVOS = ["ADMISSIONS", "ICUSTAYS", "PATIENTS", "DIAGNOSES_ICD", "PROCEDURES_ICD"]

ADVERTENCIAS = [
    "Cohorte de 100 pacientes de la MIMIC-III Demo: es una referencia pública, no la historia de la unidad simulada.",
    "En la Demo los 100 pacientes tienen expire_flag = 1 (todos fallecieron en algún momento); la mortalidad no es "
    "representativa de una UTI general y no debe compararse con valores de la literatura.",
    "Las fechas están desplazadas por paciente: las duraciones son válidas; ocupación y rotación de camas no se pueden calcular.",
]


def _carpeta_demo():
    if len(sys.argv) > 1:
        return Path(sys.argv[1])
    sys.path.insert(0, str(AQUI))
    import config
    return Path(config.CARPETA_DEMO)


def _leer(carpeta, nombre, fechas=()):
    d = pd.read_csv(carpeta / f"{nombre}.csv")
    d.columns = d.columns.str.lower()
    for c in fechas:
        d[c.lower()] = pd.to_datetime(d[c.lower()], errors="coerce")
    return d


def _sha256(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def _estadisticos(serie):
    s = pd.Series(serie).dropna().astype(float)
    return {"n": int(len(s)), "media": float(s.mean()), "mediana": float(s.median()),
            "p25": float(s.quantile(0.25)), "p75": float(s.quantile(0.75)), "max": float(s.max())}


def calcular(carpeta):
    adm = _leer(carpeta, "ADMISSIONS", ["admittime", "dischtime", "deathtime"])
    icu = _leer(carpeta, "ICUSTAYS", ["intime", "outtime"])
    pac = _leer(carpeta, "PATIENTS", ["dob"])
    dx = _leer(carpeta, "DIAGNOSES_ICD")
    pr = _leer(carpeta, "PROCEDURES_ICD")

    filas = []

    def fila(categoria, indicador, valor, unidad, n=None, num=None, den=None, subgrupo="", definicion="", estado="calculado"):
        filas.append({"categoria": categoria, "indicador": indicador, "subgrupo": subgrupo, "valor": valor, "unidad": unidad,
                      "numerador": num, "denominador": den, "n": n, "definicion": definicion, "estado": estado})

    def proporcion(categoria, indicador, num, den, subgrupo="", definicion=""):
        fila(categoria, indicador, (100.0 * num / den) if den else None, "%", n=den, num=num, den=den,
             subgrupo=subgrupo, definicion=definicion)

    # ---------------- Base de estadías
    est = icu.merge(adm[["hadm_id", "admittime", "dischtime", "deathtime", "hospital_expire_flag", "admission_type",
                         "admission_location", "discharge_location"]], on="hadm_id", how="left")
    est = est.merge(pac[["subject_id", "gender", "dob"]], on="subject_id", how="left")
    est["los_d"] = est["los"].astype(float)

    # Muerte en UTI: sólo cuenta en la ÚLTIMA estadía de la internación, y si la muerte ocurre hasta TOL_MUERTE_UTI_H después del egreso
    ultima = est.groupby("hadm_id")["outtime"].transform("max") == est["outtime"]
    est["muerte_uti"] = (est["deathtime"].notna() & ultima &
                         (est["deathtime"] <= est["outtime"] + pd.Timedelta(hours=TOL_MUERTE_UTI_H)))

    # ---------------- Volumen
    fila("Volumen", "Pacientes", int(pac["subject_id"].nunique()), "pacientes", definicion="Pacientes de la cohorte.")
    fila("Volumen", "Admisiones hospitalarias con estadía en UTI", int(est["hadm_id"].nunique()), "admisiones",
         definicion="Admisiones con al menos una estadía en UTI (ICUSTAYS).")
    fila("Volumen", "Estadías en UTI", int(len(est)), "estadías", definicion="Filas de ICUSTAYS (una admisión puede tener varias).")
    fila("Volumen", "Días-paciente en UTI", float(est["los_d"].sum()), "días", n=int(len(est)),
         definicion="Suma de la duración de todas las estadías en UTI.")

    # ---------------- Mortalidad
    proporcion("Mortalidad", "Mortalidad en UTI", int(est["muerte_uti"].sum()), int(len(est)),
               definicion="Fallecimientos en UTI sobre egresos de UTI (estadías). Se cuenta como muerte en UTI la de la última "
                          f"estadía de la admisión, hasta {TOL_MUERTE_UTI_H:g} h después del egreso (registro de hora de muerte).")
    adm_uti = adm[adm["hadm_id"].isin(est["hadm_id"])]
    proporcion("Mortalidad", "Mortalidad hospitalaria", int(adm_uti["hospital_expire_flag"].sum()), int(len(adm_uti)),
               definicion="Fallecidos durante la internación (hospital_expire_flag) sobre admisiones con estadía en UTI.")
    n_hosp = int(adm_uti["hospital_expire_flag"].sum())
    n_uti = int(est.loc[est["muerte_uti"], "hadm_id"].nunique())
    proporcion("Mortalidad", "Mortalidad hospitalaria posterior al egreso de UTI", n_hosp - n_uti, int(len(adm_uti)),
               definicion="Fallecidos en el hospital que no murieron en la UTI, sobre admisiones con UTI.")
    fila("Mortalidad", "Mortalidad bruta por paciente (expire_flag)", None, "%", n=int(len(pac)),
         definicion="No informativa: los 100 pacientes de la Demo tienen expire_flag = 1.", estado="no informativa")

    # ---------------- Estancia
    e = _estadisticos(est["los_d"])
    for k, nombre in (("media", "Estancia en UTI: media"), ("mediana", "Estancia en UTI: mediana"),
                      ("p25", "Estancia en UTI: percentil 25"), ("p75", "Estancia en UTI: percentil 75"),
                      ("max", "Estancia en UTI: máxima")):
        fila("Estancia", nombre, e[k], "días", n=e["n"], definicion="Duración de cada estadía en UTI (ICUSTAYS.los).")
    proporcion("Estancia", "Pacientes de larga estadía (> 7 días en UTI)", int((est["los_d"] > LARGA_ESTADIA_D).sum()), int(len(est)),
               definicion="Estadías en UTI con más de 7 días sobre el total de estadías.")
    est_h = ((adm_uti["dischtime"] - adm_uti["admittime"]).dt.total_seconds() / 86400.0)
    h = _estadisticos(est_h)
    fila("Estancia", "Estancia hospitalaria: media", h["media"], "días", n=h["n"], definicion="Alta menos admisión, admisiones con UTI.")
    fila("Estancia", "Estancia hospitalaria: mediana", h["mediana"], "días", n=h["n"], definicion="Alta menos admisión, admisiones con UTI.")

    # ---------------- Reingreso
    est = est.sort_values(["hadm_id", "intime"]).reset_index(drop=True)
    est["siguiente_in"] = est.groupby("hadm_id")["intime"].shift(-1)
    est["hasta_reingreso_h"] = (est["siguiente_in"] - est["outtime"]).dt.total_seconds() / 3600.0
    vivos = est[~est["muerte_uti"]]
    proporcion("Reingreso", "Reingreso a UTI dentro de las 48 h del egreso", int((vivos["hasta_reingreso_h"] <= REINGRESO_H).sum()),
               int(len(vivos)), definicion="Egresos de UTI con vida seguidos de otra estadía en UTI en la misma internación, "
                                           "dentro de las 48 h, sobre egresos de UTI con vida.")
    proporcion("Reingreso", "Reingreso a UTI en la misma internación (cualquier momento)", int(vivos["hasta_reingreso_h"].notna().sum()),
               int(len(vivos)), definicion="Egresos de UTI con vida seguidos de otra estadía en UTI en la misma internación.")

    # ---------------- Ingresos por unidad / servicio / tipo
    primera = est.sort_values("intime").groupby("hadm_id").first().reset_index()
    for unidad, g in primera.groupby("first_careunit"):
        proporcion("Ingresos", "Admisiones según unidad de ingreso a UTI", int(len(g)), int(len(primera)), subgrupo=str(unidad),
                   definicion="Primera unidad de UTI de cada admisión (MICU clínica, SICU quirúrgica, CCU coronaria, "
                              "TSICU trauma-quirúrgica, CSRU cirugía cardíaca).")
    for tipo, g in primera.groupby("admission_type"):
        proporcion("Ingresos", "Admisiones según tipo de ingreso", int(len(g)), int(len(primera)), subgrupo=str(tipo),
                   definicion="Tipo de admisión hospitalaria (emergencia, urgente, electiva).")
    for lugar, g in primera.groupby("admission_location"):
        proporcion("Ingresos", "Admisiones según procedencia", int(len(g)), int(len(primera)), subgrupo=str(lugar),
                   definicion="Lugar de procedencia de la admisión hospitalaria.")

    # ---------------- Por unidad
    for unidad, g in est.groupby("first_careunit"):
        fila("Por unidad", "Estancia en UTI: mediana", float(g["los_d"].median()), "días", n=int(len(g)), subgrupo=str(unidad),
             definicion="Mediana de la estancia de las estadías que comenzaron en esa unidad.")
        a_u = primera[primera["first_careunit"] == unidad]
        proporcion("Por unidad", "Mortalidad hospitalaria", int(a_u["hospital_expire_flag"].sum()), int(len(a_u)), subgrupo=str(unidad),
                   definicion="Fallecidos en la internación, por unidad de primer ingreso a UTI.")

    # ---------------- Demografía (a la primera entrada en UTI de cada paciente)
    pri_pac = est.sort_values("intime").groupby("subject_id").first().reset_index()
    edad = ((pri_pac["intime"] - pri_pac["dob"]).dt.total_seconds() / (365.2425 * 86400.0))
    edad_txt = edad.where(edad < 89.0, 90.0)     # ≥ 89 años: fecha anonimizada por MIMIC (la edad real no se conoce)
    fila("Demografía", "Edad: mediana", float(edad_txt.median()), "años", n=int(len(pri_pac)),
         definicion="Edad a la primera entrada en UTI. Los pacientes de 89 años o más se cuentan como 90 (MIMIC anonimiza su edad).")
    bandas = pd.cut(edad_txt, [-1, 44.999, 64.999, 74.999, 88.999, 200], labels=["< 45", "45-64", "65-74", "75-88", "≥ 89"])
    for b, c in bandas.value_counts(sort=False).items():
        proporcion("Demografía", "Pacientes según edad", int(c), int(len(pri_pac)), subgrupo=str(b),
                   definicion="Banda de edad a la primera entrada en UTI.")
    for g, c in pri_pac["gender"].value_counts().items():
        proporcion("Demografía", "Pacientes según sexo", int(c), int(len(pri_pac)), subgrupo={"M": "Masculino", "F": "Femenino"}.get(g, g),
                   definicion="Sexo registrado en PATIENTS.")

    # ---------------- Destino al alta hospitalaria
    for destino, c in adm_uti["discharge_location"].value_counts().items():
        proporcion("Destino al alta", "Admisiones según destino al alta hospitalaria", int(c), int(len(adm_uti)), subgrupo=str(destino),
                   definicion="Destino al alta hospitalaria (DEAD/EXPIRED = fallecido).")

    # ---------------- Ventilación
    vm = set(pr.loc[pr["icd9_code"].astype(str).isin(PROC_VM_INVASIVA), "hadm_id"]) & set(adm_uti["hadm_id"])
    proporcion("Soporte ventilatorio", "Admisiones con ventilación mecánica invasiva", len(vm), int(len(adm_uti)),
               definicion="Procedimiento CIE-9-CM 96.70, 96.71 o 96.72 registrado en la internación.")
    navm = set(dx.loc[dx["icd9_code"].astype(str) == DX_NAVM, "hadm_id"]) & set(adm_uti["hadm_id"])
    fila("Soporte ventilatorio", "Admisiones con diagnóstico de neumonía asociada a ventilación", len(navm), "admisiones",
         n=len(vm), definicion="Diagnóstico CIE-9-CM 997.31. Es un conteo: la tasa por 100 días de ventilación no se calcula "
                               "porque la Demo clínica no trae los días de ventilación en las tablas usadas.")

    # ---------------- No calculables (se muestran con su motivo, no se inventan)
    for nombre, motivo in (
        ("Tasa de ocupación de camas", "No se conoce la capacidad de la unidad y las fechas están desplazadas por paciente (no hay calendario común)."),
        ("Rotación de personal / horas extra / ausentismo", "No existen en la Demo; requieren datos de la institución."),
        ("Razón de mortalidad estandarizada (SMR)", "La Demo no trae la mortalidad esperada; hace falta calcular SAPS II o APACHE II con los datos completos."),
        ("Relación enfermero-paciente y médico-paciente observada", "La Demo no registra la dotación por turno; se usan los valores de referencia (SATI) en el panel de dotación."),
        ("Extubación no planificada y fracaso de intubación", "No hay un registro directo y confiable en las tablas usadas."),
        ("Incidencia de neumonía asociada a ventilación (por 100 días)", "Faltan los días de ventilación mecánica."),
    ):
        fila("No calculable con los datos disponibles", nombre, None, "", definicion=motivo, estado="no calculable")

    return pd.DataFrame(filas)


def main():
    carpeta = _carpeta_demo()
    if not carpeta.is_dir():
        sys.exit(f"No encuentro la carpeta de la Demo: {carpeta}")
    hashes = {}
    sumas = {}
    ruta_sumas = carpeta / "SHA256SUMS.txt"
    if ruta_sumas.exists():
        for linea in ruta_sumas.read_text(encoding="utf-8", errors="ignore").splitlines():
            partes = linea.split()
            if len(partes) == 2:
                sumas[partes[1].lstrip("*").replace("\\", "/").split("/")[-1].upper()] = partes[0].lower()
    for a in ARCHIVOS:
        r = carpeta / f"{a}.csv"
        hashes[f"{a}.csv"] = _sha256(r)
        esperado = sumas.get(f"{a}.CSV")
        if esperado and esperado != hashes[f"{a}.csv"]:
            sys.exit(f"{a}.csv no coincide con SHA256SUMS.txt de la Demo: el archivo está alterado o incompleto.")
    df = calcular(carpeta)
    df.to_csv(AQUI / "kpis_gestion_demo.csv", index=False, encoding="utf-8-sig")
    meta = {"origen": "MIMIC-III Clinical Database Demo v1.4", "carpeta": str(carpeta),
            "sha256_verificado_contra_SHA256SUMS": bool(sumas), "sha256": hashes, "advertencias": ADVERTENCIAS,
            "indicadores": int(len(df)), "calculados": int((df["estado"] == "calculado").sum())}
    (AQUI / "kpis_gestion_demo.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{len(df)} renglones ({meta['calculados']} calculados) -> kpis_gestion_demo.csv / .json")
    with pd.option_context("display.width", 200, "display.max_colwidth", 70, "display.max_rows", 200):
        print(df[df["estado"] == "calculado"][["categoria", "indicador", "subgrupo", "valor", "unidad", "numerador", "denominador"]]
              .round(2).to_string(index=False))


if __name__ == "__main__":
    main()
