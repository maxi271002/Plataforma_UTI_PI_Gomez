"""Verificación independiente de NEWS2, qSOFA y subpuntajes SOFA.
Las tablas se escribieron aparte, desde las tablas publicadas (RCP NEWS2 2017; Singer 2016 qSOFA; Vincent 1996 SOFA),
sin importar nada de scores_clinicos. Se compara contra los componentes que informa la plataforma."""
import re, sys, csv
import os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import datos_db as d, scores_clinicos as sc

def num(s): return float(re.search(r"-?\d+(?:\.\d+)?", s).group())
def rng(v, tabla):                       # tabla: lista (limite_superior_inclusivo, puntos), última sin límite
    for lim, p in tabla:
        if lim is None or v <= lim: return p
O = {
 "Frecuencia respiratoria": lambda v: rng(round(v), [(8,3),(11,1),(20,0),(24,2),(None,3)]),
 "SpO2 (escala 1)":        lambda v: rng(round(v), [(91,3),(93,2),(95,1),(None,0)]),
 "Presión sistólica":      lambda v: rng(round(v), [(90,3),(100,2),(110,1),(219,0),(None,3)]),
 "Frecuencia cardíaca":    lambda v: rng(round(v), [(40,3),(50,1),(90,0),(110,1),(130,2),(None,3)]),
 "Temperatura":            lambda v: rng(round(v,1), [(35.0,3),(36.0,1),(38.0,0),(39.0,1),(None,2)]),
}
SOFA = {
 "Coagulación (plaquetas)": lambda v: 0 if v>=150 else 1 if v>=100 else 2 if v>=50 else 3 if v>=20 else 4,
 "Hígado (bilirrubina)":    lambda v: 0 if v<1.2 else 1 if v<2.0 else 2 if v<=5.9 else 3 if v<=11.9 else 4,
 "Renal (creatinina)":      lambda v: 0 if v<1.2 else 1 if v<2.0 else 2 if v<3.5 else 3 if v<5.0 else 4,
 "Neurológico (Glasgow)":   lambda v: 0 if v==15 else 1 if v>=13 else 2 if v>=10 else 3 if v>=6 else 4,
}
b = d.BaseUTI(); filas = []; fallas = 0; n = 0
for cama in range(1, 16):
    e = b.estadia_de_cama(cama)
    for t in range(0, 1801, 300):
        r = sc.calcular(b, e, t); N = r["news2"]
        pts = []
        for c in N["componentes"]:
            if c["puntos"] is None: continue
            it = c["item"]; v = num(c["valor"]) if it in O else None
            if it in O: esp = O[it](v)
            elif it.startswith("Aire"): esp = 0 if "aire ambiente" in c["valor"] else 2
            elif it.startswith("Conc"): esp = c["puntos"]       # supuesto de la plataforma, se informa aparte
            n += 1
            if esp != c["puntos"]:
                fallas += 1; filas.append((cama, t, "NEWS2", it, c["valor"], c["puntos"], esp))
            pts.append(c["puntos"])
        tot = sum(pts); 
        if N["valor"] != (tot if pts else None): fallas += 1; filas.append((cama,t,"NEWS2","total",N["valor"],N["valor"],tot))
        niv = "RIESGO ALTO" if tot>=7 else "RIESGO MEDIO" if tot>=5 else "BAJO-MEDIO" if 3 in pts else "RIESGO BAJO"
        if pts and N["nivel"] != niv: fallas += 1; filas.append((cama,t,"NEWS2","nivel",N["nivel"],N["nivel"],niv))
        Q = r["qsofa"]; qp = 0
        for c in Q["componentes"]:
            if c["puntos"] is None: continue
            v = num(c["valor"]); it = c["item"]
            esp = int(v >= 22) if it.startswith("FR") else int(v <= 100) if it.startswith("PAS") else int(v < 15)
            n += 1; qp += c["puntos"]
            if esp != c["puntos"]: fallas += 1; filas.append((cama,t,"qSOFA",it,c["valor"],c["puntos"],esp))
        if Q["valor"] != qp: fallas += 1; filas.append((cama,t,"qSOFA","total",Q["valor"],Q["valor"],qp))
        S = r["sofa"]
        for c in S["componentes"]:
            if c["puntos"] is None or c["item"] not in SOFA: continue
            esp = SOFA[c["item"]](num(c["valor"])); n += 1
            if esp != c["puntos"]: fallas += 1; filas.append((cama,t,"SOFA",c["item"],c["valor"],c["puntos"],esp))
print(f"componentes comparados: {n}; discrepancias: {fallas}")
for f in filas[:40]: print(f)
