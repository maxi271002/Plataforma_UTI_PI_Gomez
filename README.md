# Plataforma de monitoreo central para UTI (virtual)

Proyecto Integrador de Ingeniería Biomédica, Facultad de Ciencias Exactas, Físicas y Naturales, Universidad Nacional de Córdoba.

Plataforma virtual de monitoreo central de una Unidad de Terapia Intensiva. Recibe datos biomédicos simulados de 15 camas, aplica reglas de
alarma y puntajes clínicos (NEWS2, qSOFA, SOFA parcial, APACHE II parcial, índice de shock), registra eventos con trazabilidad y calcula
indicadores clínicos y de gestión. La interfaz está hecha en Streamlit y los datos salen de una cohorte armada con MIMIC-III Demo y el
Waveform Matched Subset (ver [DATOS.md](DATOS.md)).

- **Autores:** Maximo Gomez y Celeste Mendez 
- **Directores:** Ing. Carlos Olmos y Dr. Francisco Redelico
- 
**Acceso rápido para revisores**
Dirección	https://uti-monitoreo-central.streamlit.app/
Operador	cualquiera de la lista desplegable 
Clave de acceso	123
## Requisitos

Python 3.10 o superior. Las dependencias están en `requirements.txt`.

```bash
git clone <URL-del-repositorio>
cd <carpeta-del-repositorio>
python -m venv .venv
# Windows: .venv\Scripts\activate      Linux/Mac: source .venv/bin/activate
pip install -r requirements.txt
```

## Cómo usar la plataforma

```bash
cd SCRIPTS/Plataforma_modular
streamlit run Interfaz_uti_db.py
```

En Windows también se puede hacer doble clic en `SCRIPTS/Plataforma_modular/correr_plataforma.bat`.

1. Ingresar con cualquiera de los operadores del selector. La clave de la demostración es `123`.
2. En **CONFIGURACION** elegir `Origen de los datos = EMISORES VIRTUALES` y presionar **INICIAR** para que corra el reloj simulado.
3. Pasar a **MONITOREO CLINICO** para ver las 15 camas, o a **GESTION DE LA UNIDAD**, **GESTION DE CAMAS (ADT)** y
   **REGISTRO Y TRAZABILIDAD** para el resto de los módulos.

Para usar la base con fallas inyectadas (escenarios de validación) definir antes la variable `UTI_DB`:

```bash
# Linux/Mac
UTI_DB=../benchmark_uti_validacion.db streamlit run Interfaz_uti_db.py
# Windows (PowerShell)
$env:UTI_DB = "..\benchmark_uti_validacion.db"; streamlit run Interfaz_uti_db.py
```

La plataforma crea `SCRIPTS/plataforma_uti.db` (estado, bitácora y auditoría) la primera vez que corre; no se versiona.
La base del banco de pruebas, `benchmark_uti.db`, se abre solo en lectura.

## Pruebas y validación

```bash
cd SCRIPTS/Plataforma_modular
python -m pytest -q                         # pruebas automáticas (no abren el navegador)
python verificacion_independiente_scores.py # recálculo independiente de los puntajes clínicos
python validar_plataforma.py 5              # validación con fallas inyectadas (paso de 5 s)
python corrida_indicadores_en_vivo.py       # corrida de indicadores en vivo (genera CSV y JSON)
```

## Estructura

```
SCRIPTS/
  Plataforma_modular/   código de la plataforma, pruebas y documentación técnica
    emisores/           emisores virtuales y su contrato (MON, ENF, LAB, VENT)
    Interfaz_uti_db.py  interfaz Streamlit
    servicio_central.py reloj, emisores, canal y receptor
    reglas_basicas.py   reglas de alarma
    scores_clinicos.py  puntajes clínicos
  benchmark_uti.db      base de datos del banco de pruebas (15 camas)
  benchmark_uti_validacion.db  copia con fallas inyectadas
  tramos_base/          15 tramos de señal (.dat/.hea)
  *.csv                 tablas de apoyo de la cohorte
```

Para más detalle ver `SCRIPTS/Plataforma_modular/LEEME.txt` (novedades y modos de uso), `ARQUITECTURA_modular.md` (arquitectura y
contrato de los emisores) y `CRITERIOS_unificados.md` (criterios de alarma).

## Datos

Los datos clínicos y de señal provienen de PhysioNet (MIMIC-III Demo y Waveform Matched Subset), desidentificados y de uso académico.
Atribución y condiciones en [DATOS.md](DATOS.md).
