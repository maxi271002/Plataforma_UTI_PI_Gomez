# Criterios unificados: de dónde sale cada valor

Fuente única de los criterios de alarma y de validación: **`umbrales_validacion.csv`** y **`parametros_validacion.csv`** (reglas D1 a D7 de Celeste, versión del 22/10/2026). Los dos archivos van junto a `benchmark_uti.db` o en esta carpeta; el código los busca en ambos lugares. Para cambiar un criterio se edita el CSV y se vuelven a correr Paso10 y las validaciones.

## Ya leen el CSV

| Criterio | Valor | Quién lo usa |
|---|---|---|
| 15 umbrales de alarma (FC, SpO2, FR, PAM, PAS, shock, falla respiratoria) | `umbrales_validacion.csv` | motor de alarmas (`reglas_basicas.py`), emisores sintéticos (`emisor.py`, verdad de referencia), Paso10 (verdad de referencia real), tabla de la AYUDA |
| Salto máximo entre muestras seguidas (D3) | 150 s | `datos_db.py`, `reglas_basicas.py`, Paso10 |
| Vigencia de un dato de monitor | 300 s | `datos_db.py`, Paso10, **`receptor.py` (falta de actualización, `stale_s`)** |
| Vigencia de la presión no invasiva (D6) | 3600 s | `datos_db.py` |
| Vigencia de datos manuales | 14 400 s | `datos_db.py` |
| Vigencia del laboratorio | 86 400 s | `datos_db.py` |
| FR = 0 con SpO2 ≥ 94 % = pérdida de señal (D5) | 94 | `reglas_basicas.py` |
| PVC congelada en 0 (A11) | 10 muestras | `reglas_basicas.py`, Paso10 |
| Cama sin comunicación (A14) | 120 s | `reglas_basicas.py`, **`receptor.py` (silencio de un dispositivo, `perdida_s`)** |
| Prioridad técnica por escenario (D2) | alta / media / baja | `reglas_basicas.py`, Paso10 |
| Tolerancias de evaluación (D7) | 120 s fisiológicas, 360 s técnicas | Paso10 |

En negrita lo que se unificó el 8/11. Los resultados no cambiaron: con el período de 60 s el receptor sigue declarando pérdida a los 180 s (3 períodos), y la validación con emisores da resultados idénticos antes y después.

## Coinciden, pero el valor está fijo en el código

- **Persistencia de 2 muestras (D3).** Paso10 lee `persistencia_muestras`; el motor tiene la comparación con la muestra anterior escrita en el código. Si alguien cambia el CSV, el motor ahora **avisa con un error** en lugar de separarse en silencio de la verdad de referencia.
- **Congelado en el receptor.** `congelado_n = 10` lecturas idénticas de FC o PAM invasiva. El CSV solo tiene el criterio de la PVC en 0; es otro criterio con el mismo número. Pendiente: 10 o 15 (en los datos reales, el receptor marcó un congelado en la cama 14, fc = 84 durante 10 lecturas).
- **Latencia máxima de evaluación** en `validar_plataforma.py` (180 s fisiológicas, 360 s técnicas), cuando el escenario no trae la suya.

## Alineado el 8/11 (lectura de FC)

- **Evolución de la FC** (`analisis_fc.py`): en la plataforma modular es solo descriptiva (valor, cambio, mínimo, máximo y pendiente de la última hora). No muestra bandas ni rangos de referencia ni posibles causas; los cortes de alarma (≤ 40, ≥ 111 y ≥ 131 lpm) siguen en `umbrales_validacion.csv` y los evalúan las reglas.

## Perfiles de operador y permisos (agregado el 8/11)

La matriz vive en `roles.py` (una sola fuente; la interfaz y `test_roles.py` la leen de ahí). Todos los perfiles ven el monitoreo, las vistas y los indicadores; cambia lo que pueden modificar.

| Acción | Bioingeniería | Soporte | Jefatura | Enfermería | Médico de turno | Auditoría |
|---|---|---|---|---|---|---|
| Reconocer una alarma | Sí | Sí | Sí | Sí | Sí | — |
| Ordenar el ingreso de un paciente | Sí | Sí | Sí | Sí | Sí | — |
| Ordenar alta, traslado u óbito | Sí | Sí | Sí | Sí | Sí | — |
| Reiniciar la simulación | Sí | Sí | Sí | Sí | Sí | — |
| Actualizar la dotación declarada | — | — | Sí | — | — | — |
| Ver dotación y control de relaciones | — | — | Sí | — | Sí | Sí |
| Registrar traslado de equipos | Sí | Sí | Sí | — | — | — |

- Los cuatro perfiles originales conservan exactamente lo que podían hacer antes (`test_roles.py` lo comprueba).
- **Médico intensivista de turno**: actúa sobre el paciente (alarmas, ingresos, altas, óbitos) y ve la dotación; no la modifica ni mueve equipos.
- **Auditoría (solo lectura)**: no reconoce alarmas, no emite órdenes, no reinicia la corrida, no edita nada. La apertura de la corrida y el inicio y fin de las alarmas los registra el sistema solo, con cualquier perfil.
- Pendiente de decidir con los asesores: hoy Bioingeniería y Soporte pueden ordenar ADT por compatibilidad con la versión anterior; clínicamente correspondería quitarles `ordenar_ingreso` y `ordenar_egreso`.
- **Relación médico-paciente 1:7** (nueva, en el panel de dotación): se lee de `ratio_medico_paciente` en los parámetros de la base y, si falta, usa 1:7 (igual que enfermería usa 1:2). Con la dotación por defecto (2 médicos) y las 15 camas ocupadas da 1:7,5 y marca sobrecarga.

## Indicadores históricos de gestión (agregado el 8/11)

`kpis_gestion_demo.py` calcula los indicadores de gestión con la MIMIC-III Clinical Database Demo (100 pacientes, 129 admisiones, 136 estadías en UTI) y escribe `kpis_gestion_demo.csv` y `.json`; la interfaz los muestra en INDICADORES DE GESTION > [3].

- **Mortalidad en UTI**: fallecidos en la última estadía de la admisión, con la hora de muerte hasta 1 h después del egreso de la UTI, sobre estadías (29 / 136 = 21,3 %). La tolerancia es una decisión propia: en la Demo la hora de muerte y el egreso de UTI difieren hasta cientos de horas; hay que declararla en el informe.
- **Mortalidad hospitalaria**: `hospital_expire_flag` sobre admisiones con UTI (40 / 129 = 31,0 %).
- **Advertencia**: en la Demo los 100 pacientes tienen `expire_flag = 1`; la cohorte no es representativa de una UTI general y los valores no se comparan con la literatura. Las fechas están desplazadas por paciente: las duraciones valen, la ocupación y la rotación de camas no se pueden calcular.
- **No se calculan** (se muestran con su motivo, sin inventar): ocupación, rotación y ausentismo de personal, SMR, relación enfermero y médico observada, extubación no planificada, incidencia de NAVM por 100 días de ventilación.
- El script verifica los CSV contra el `SHA256SUMS.txt` de la Demo y no toca `benchmark_uti.db`.

## Criterios visuales de las alarmas (9/11, IEC 60601-1-8)

Viven en `presentacion_alarmas.py` (sin dependencias de Streamlit; `test_visual.py` los prueba).

| Prioridad | Color | Parpadeo (norma) |
|---|---|---|
| Alta, CRITICA | Rojo | 2 Hz (1,4–2,8 Hz) |
| Media, ADVERTENCIA | Amarillo | 0,6 Hz (0,4–0,8 Hz) |
| Baja, falla técnica | Cian, borde discontinuo | Fija |

- **Rojo solo para el nivel crítico**; los parámetros pasaron a verde (FC), azul (SpO2), violeta (presión arterial) y blanco (FR). Las escalas de riesgo (NEWS2, índice de shock) conservan sus colores propios.
- Parpadean el contorno de la tarjeta y la marca de prioridad (!!!, !!), no los números. Reconocer la alarma la deja fija.
- **Alarma audible opcional** (eliminada el 9/11 por sobrealarmado; vuelve el 19/11 como interruptor): se activa o desactiva en el modo CONFIGURACION, debajo del reloj, y cada cambio queda en la auditoría con quién lo hizo, su perfil y cuándo. Por defecto está desactivada. Suena un solo patrón, el de la prioridad más alta, mientras haya una alarma clínica sin reconocer (CRITICA: ráfaga de 5 pulsos agudos cada ~3,5 s; ADVERTENCIA: ráfaga de 3 pulsos más graves cada ~6 s). Las fallas técnicas no suenan; reconocer silencia. Es un diseño inspirado en la IEC 60601-1-8: no se midió nivel sonoro ni temporización y no se declara conformidad.
- **Límites a declarar:** no se midió luminancia ni temporización en un equipo real, así que no se afirma conformidad con la norma. Las fallas técnicas comparten el cian aunque la especificación les asigna prioridad alta, media o baja. Los colores y rangos de parpadeo deben verificarse contra la Tabla 2 de la cláusula 6.3.2 de la norma.

## Interfaz: configuración y ayuda en modos aparte (9/11)

La barra lateral conserva solo la sesión, el modo de operación, el paciente en foco y el origen de los datos. Los controles del reloj (INICIAR/PAUSA, REINICIAR, velocidad, ir al segundo) están en el modo **CONFIGURACION**; la guía de ayuda, en el modo **AYUDA**. El reloj avanza únicamente con MONITOREO CLINICO abierto; en los otros modos la hora simulada queda detenida.

## Distintos a propósito (documentados)

- **Indicadores clínicos (`scores_clinicos.py`)** usan ventanas propias, más anchas que las de las alarmas: datos manuales hasta 8 h (estándar 4 h), laboratorio hasta 72 h y peor valor de 24 h, siempre con nivel de confianza. Las alarmas usan 4 h y 24 h.
- **Rangos de plausibilidad de los puntajes** (FR 2–80, PAS 40–300, PAM 20–200) son algo más estrechos que los rangos de sensor del receptor (FR 0–80, PAS 30–300, PAM 20–250).
- **NEWS2 en los puntajes** usa las bandas oficiales; las alarmas usan las adaptadas a UTI del CSV (por ejemplo, hipoxemia con SpO2 < 90). Consecuencia a declarar en el informe: el puntaje NEWS2 da 3 puntos con SpO2 ≤ 91 y con FR ≥ 25, mientras que la alarma crítica salta con SpO2 < 85 y FR ≥ 35; son dos instrumentos con propósito distinto.

## Sin unificar todavía (para decidir)

- **Texto del catálogo de escenarios** (`catalogo_escenarios_v3.csv`): B02 todavía describe bandas viejas (46–50, 41–45 lpm) y está asignado a las camas 1 y 2, donde la FC nunca baja de 46. Es el pendiente de Celeste.
