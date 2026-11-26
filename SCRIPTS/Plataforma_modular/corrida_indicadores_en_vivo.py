# -*- coding: utf-8 -*-
"""
corrida_indicadores_en_vivo.py — Corrida automática de la plataforma modular para obtener los 17 indicadores en vivo (informe, 8.1.5.1).

Qué hace (sin abrir el navegador): abre la interfaz real (Interfaz_uti_db.py) con el probador de Streamlit, elige el origen EMISORES
VIRTUALES, pone el reloj a la velocidad indicada, lo inicia y deja correr MONITOREO CLINICO hasta el final del tramo (30 min simulados,
las 15 camas). Después lee los valores de los modos INDICADORES DE GESTION y REGISTRO Y TRAZABILIDAD y los guarda en un CSV.

Protocolo (queda escrito en el CSV): lee benchmark_uti.db (solo lectura, sin fallas inyectadas); un solo perfil (Jefatura); ninguna
alarma se reconoce (nadie opera la pantalla), por eso los indicadores de tiempo hasta reconocer quedan sin valor; el reloj avanza 1 s
de tiempo real por actualización de pantalla, a la velocidad elegida (por defecto x60 = una evaluación por minuto simulado).
La corrida es determinista: repetirla da los mismos valores. Usa una plataforma_uti.db temporal: NO toca la tuya.

Uso (desde SCRIPTS\\Plataforma_modular):   python corrida_indicadores_en_vivo.py [--velocidad 60]
Salida: corrida_indicadores_en_vivo.csv (17 indicadores) y corrida_indicadores_en_vivo_detalle.json (alarmas por regla y por cama,
rechazos por cama y latencias por dispositivo).
"""
import argparse
import json
import os
import sys
import tempfile
import types
from pathlib import Path

import pandas as pd

AQUI = Path(__file__).resolve().parent
JEFE = "DR. OLMOS, CARLOS (JEFATURA)"


def correr(velocidad=60):
    tmp = Path(tempfile.mkdtemp()) / "plataforma_uti_corrida.db"
    os.environ["UTI_PLATAFORMA_DB"] = str(tmp)
    sys.path.insert(0, str(AQUI))
    import reloj
    reloj_falso = {"t": 1000.0}                                         # reloj controlado: 1 s real por actualización
    reloj.time = types.SimpleNamespace(monotonic=lambda: reloj_falso["t"])
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(AQUI / "Interfaz_uti_db.py"), default_timeout=600)
    at.session_state["autenticado"] = True
    at.session_state["profesional_activo"] = JEFE
    at.run()

    def radio(prefijo):
        return [r for r in at.radio if r.label.startswith(prefijo)][0]

    radio("Origen").set_value("EMISORES VIRTUALES")
    at.run()
    radio("MODO").set_value("CONFIGURACION")
    at.run()
    at.select_slider[0].set_value(velocidad)
    at.run()
    [b for b in at.button if b.label == "INICIAR"][0].click()
    at.run()
    radio("MODO").set_value("MONITOREO CLINICO")
    at.run()
    pasos = 0
    while at.session_state["reloj"].corriendo and pasos < 3600:
        reloj_falso["t"] += 1.0
        at.run()
        pasos += 1
        assert not at.exception, [e.value for e in at.exception]
    t_final = at.session_state["reloj"].t_s

    radio("MODO").set_value("INDICADORES DE GESTION")
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    panel = {m.label: m.value for m in at.metric}
    tablas_panel = [d.value for d in at.dataframe]
    radio("MODO").set_value("REGISTRO Y TRAZABILIDAD")
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    registro = {m.label: m.value for m in at.metric}
    tablas_reg = [d.value for d in at.dataframe]
    return dict(t_final=t_final, pasos=pasos, velocidad=velocidad, panel=panel, registro=registro,
                tablas_panel=tablas_panel, tablas_reg=tablas_reg)


def _tabla(tablas, col):
    return next(t for t in tablas if col in t.columns)


def _num(txt):
    return float(str(txt).replace("%", "").replace("días", "").replace("s", "").replace(",", ".").strip().split("/")[0])


def armar(r):
    p, g = r["panel"], r["registro"]
    disp = _tabla(r["tablas_panel"], "latencia_media")
    lat = disp[disp["paquetes_recibidos"] > 0].copy()
    lat["seg"] = lat["latencia_media"].map(lambda x: float(str(x).replace("s", "")))
    lat_txt = "; ".join(f"{tipo}: {g_.seg.min():.0f}–{g_.seg.max():.0f} s" for tipo, g_ in lat.groupby("tipo"))
    en_flujo = int(disp["paquetes_recibidos"].sum())                    # el total del panel suma también la historia previa de cada dispositivo
    ocup_n, ocup_t = [int(x) for x in p["OCUPACION"].split("/")]
    filas = [
        ("Unidad", "Ocupación de camas", f"{100 * ocup_n / ocup_t:.0f}", "%", f"{ocup_n} de {ocup_t} camas"),
        ("Unidad", "Estancia hasta ahora (promedio)", p["ESTANCIA HASTA AHORA (PROMEDIO)"].replace(" días", ""), "días", ""),
        ("Unidad", "Camas con NEWS2 ≥ 5", p["CAMAS CON NEWS2 ≥ 5"], "camas", ""),
        ("Unidad", "NEWS2 promedio", p["NEWS2 PROMEDIO"], "puntos", ""),
        ("Unidad", "Camas con qSOFA positivo", p["CAMAS CON qSOFA POSITIVO"], "camas", ""),
        ("Unidad", "SOFA parcial promedio (≥)", p["SOFA PARCIAL PROMEDIO (≥)"], "puntos", "valor mínimo: solo suma componentes con dato"),
        ("Alarmas", "Alarmas registradas", p["ALARMAS REGISTRADAS"], "alarmas", ""),
        ("Alarmas", "Alarmas activas", p["ALARMAS ACTIVAS"], "alarmas", "al final de la corrida"),
        ("Alarmas", "Tiempo medio hasta reconocer", p["TIEMPO MEDIO HASTA RECONOCER"], "s", "sin valor: no se reconoció ninguna alarma"),
        ("Alarmas", "Mediana hasta reconocer", g["MEDIANA HASTA RECONOCER"], "min", "sin valor: no se reconoció ninguna alarma"),
        ("Alarmas", "Alarmas sin reconocer", g["SIN RECONOCER"], "alarmas", ""),
        ("Calidad del enlace", "Paquetes recibidos", p["PAQUETES RECIBIDOS"], "paquetes",
         f"{en_flujo} en flujo + {int(p['PAQUETES RECIBIDOS']) - en_flujo} de historia previa (uno por dispositivo, al empezar)"),
        ("Calidad del enlace", "Medidas rechazadas", p["MEDIDAS RECHAZADAS"], "medidas", f"aceptadas: {p['MEDIDAS ACEPTADAS']}"),
        ("Calidad del enlace", "Eventos de calidad", p["EVENTOS DE CALIDAD"], "eventos", ""),
        ("Calidad del enlace", "Dispositivos en línea / sin comunicación", f"{p['EN LÍNEA (PERIÓDICOS)']} / {p['SIN COMUNICACIÓN']}",
         "dispositivos", f"{p['DISPOSITIVOS']} dispositivos en total"),
        ("Calidad del enlace", "Paquetes faltantes", p["PAQUETES FALTANTES"], "paquetes", ""),
        ("Calidad del enlace", "Latencia media", lat_txt, "s", "mín–máx por tipo de dispositivo con paquetes"),
    ]
    df = pd.DataFrame(filas, columns=["ambito", "indicador", "valor", "unidad", "nota"])
    protocolo = (f"tramo de {r['t_final']:.0f} s simulados, 15 camas, EMISORES VIRTUALES, velocidad x{r['velocidad']}, "
                 f"{r['pasos']} actualizaciones, sin reconocer alarmas, benchmark_uti.db sin fallas inyectadas")
    return df, protocolo


def detalle(r):
    por_regla = _tabla(r["tablas_reg"], "Reconocidas (%)")
    ciclo = _tabla(r["tablas_reg"], "Alarma #")
    nivel = _tabla(r["tablas_panel"], "cantidad").query("nivel in ['ADVERTENCIA','CRITICA','REQUIERE REVISION']") if any(
        "nivel" in t.columns and "cantidad" in t.columns for t in r["tablas_panel"]) else None
    rech = next((t for t in r["tablas_panel"] if "tipo" in t.columns and "cama" in t.columns and "cantidad" in t.columns), None)
    disp = _tabla(r["tablas_panel"], "latencia_media")
    return {
        "alarmas_por_nivel": None if nivel is None else nivel.to_dict("records"),
        "alarmas_por_regla": por_regla.to_dict("records"),
        "alarmas_por_cama": ciclo.groupby("Cama").size().to_dict(),
        "estado_alarmas": ciclo["Estado"].value_counts().to_dict(),
        "calidad_por_tipo_y_cama": None if rech is None else rech.to_dict("records"),
        "dispositivos": disp.to_dict("records"),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--velocidad", type=int, default=60, choices=[1, 5, 10, 30, 60])
    a = ap.parse_args()
    print("Corriendo la plataforma (30 min simulados, 15 camas)... puede tardar un par de minutos.")
    r = correr(a.velocidad)
    df, protocolo = armar(r)
    df.to_csv(AQUI / "corrida_indicadores_en_vivo.csv", index=False, encoding="utf-8-sig")
    (AQUI / "corrida_indicadores_en_vivo_detalle.json").write_text(
        json.dumps({"protocolo": protocolo, **detalle(r)}, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print("Protocolo:", protocolo)
    print(df.to_string(index=False))
    print("\nGuardado: corrida_indicadores_en_vivo.csv y corrida_indicadores_en_vivo_detalle.json")


if __name__ == "__main__":
    main()
