# Plataforma modular — arquitectura y secuencia de adaptación

Versión de la plataforma con las fuentes de datos separadas del motor y con una central que se crea una sola vez.
La carpeta `Plataforma` original no se modificó. Las dos comparten `benchmark_uti.db` (solo lectura) y `plataforma_uti.db`
(alarmas, reconocimientos, órdenes ADT, dotación), que queda junto a los CSV en `SCRIPTS`.

## 1. Qué problema resuelve

Streamlit vuelve a ejecutar todo el script en cada interacción, en cada recarga y en cada pestaña nueva. Cuando los emisores,
el canal y el receptor se armaban dentro del script, se reconstruían una y otra vez y cada sesión tenía su propia simulación.

Ahora la `Central` (`servicio_central.py`) se crea **una vez por proceso** (`st.cache_resource`) y guarda el reloj, el enlace
(emisores → canal → receptor) y el receptor. Cada ejecución del script solo lee su estado y, si corresponde, la hace avanzar.
`Central.activar_emisores()` es idempotente: con la misma configuración devuelve el enlace existente y no reconstruye nada.

## 2. Estructura

| Archivo | Función |
|---|---|
| `emisores/contrato.py` | Formato del paquete, `validar_paquete`, `normalizar_paquete` e interfaz `Emisor`. Es lo que cumpliría un equipo real. |
| `emisores/replay.py` | `EmisorReplay`: reproduce una cama de `benchmark_uti.db` (solo lectura, nunca entrega datos posteriores a `t`). |
| `emisores/dispositivos.py` | Reparte cada cama en dispositivos: MON (monitor), ENF (enfermería), LAB (laboratorio), VENT (respirador, camas 2 y 7). |
| `emisores/__init__.py` | `crear_emisores(base, dt_s, dispositivos, seguimiento_s, camas)`. |
| `canal.py` | Cola entre emisores y receptor. En esta versión no altera nada (punto de unión para un transporte futuro). |
| `enlace.py` | Une emisores, canal y receptor; `agregar_emisor` suma otras fuentes que cumplan la interfaz `Emisor`. |
| `receptor.py` | Valida, ordena y guarda los paquetes; controles de calidad; misma interfaz de lectura que `BaseUTI`. |
| `servicio_central.py` | `Central`: reloj compartido, enlace, `ingresar_paquete`, modo autónomo, estado. Sin dependencias de Streamlit. |
| `escucha_tcp.py` | Entrada de paquetes desde otro proceso (JSON por línea, puerto local). Prueba de concepto. |
| `emisor_externo_demo.py` | Cliente de ejemplo: publica una cama de la base por TCP desde otro proceso. |
| `Interfaz_uti_db.py` | Interfaz; obtiene la central con `abrir_central()` y solo la lee. |
| `registro.py` | Registro y trazabilidad sin Streamlit: bitácora, ciclo de vida de alarmas, línea de tiempo por cama, procedencia del dato y volcado de la calidad de datos a la base. |
| `persistencia.py` | Base `plataforma_uti.db`: alarmas, ADT, dotación, equipos, eventos de calidad y auditoría encadenada. |
| `conftest.py` | Hace que las pruebas usen una base temporal (variable `UTI_PLATAFORMA_DB`). |
| `test_modular.py` | 42 pruebas del contrato, los emisores, la central, la entrada de paquetes y la integridad de la base. |
| `test_registro.py` | 29 pruebas de la auditoría, la calidad de datos, la bitácora, el ciclo de alarmas, la línea de tiempo y la procedencia. |
| `fichas_kpi.py` | Fichas técnicas de los indicadores (históricos y en vivo). Sin Streamlit; `python fichas_kpi.py` exporta `fichas_kpi.csv`. |
| `test_indicadores.py` | Pruebas de las fichas técnicas (cobertura contra el CSV, sin metas) y de su pestaña. |
| `test_roles.py`, `test_visual.py` | Pruebas de la interfaz por perfil (incluye el modo de registro) y de su aspecto. |

## 3. Contrato del paquete

Diccionario con estos campos (el emisor no sabe nada de la central):

| Campo | Obligatorio | Descripción |
|---|---|---|
| `cama` | sí | Entero positivo. |
| `seq` | sí | Entero ≥ 0, creciente por dispositivo (0 = historia previa). El receptor detecta huecos, duplicados y desorden. |
| `t_emision` | sí | Segundos del reloj común. |
| `origen` | sí | Texto no vacío (`replay`, `historia`, `equipo`, ...). |
| `medidas` | sí | Lista de tuplas `(variable, t_medicion, valor, texto, fuente)`; `valor` numérico o `None`; `fuente` ∈ numericos, chartevents, calculado, labevents, senal. |
| `dispositivo` | no | Identificador (`MON-03`, `EXT-03`, ...). |
| `tipo_dispositivo` | no | monitor, enfermeria, laboratorio, respirador. |
| `cadencia_s` | no | Período esperado entre paquetes (el receptor lo usa para detectar silencio). |
| `estado` | no | `"baja"` cuando el equipo informa que se desconecta. |

Un paquete que no cumple el contrato se rechaza con `ValueError` en `Central.ingresar_paquete` (y con `ERROR <motivo>` por TCP).
Los controles de calidad de las medidas (rango, duplicado, orden, congelado, sin actualización, pérdida de comunicación,
hueco de secuencia, baja de dispositivo) los hace el receptor.

## 4. Cómo correr (Anaconda Prompt)

```
cd SCRIPTS\Plataforma_modular
python -m pytest -q                      # 120 pruebas
streamlit run Interfaz_uti_db.py         # clave: 123
```

Prueba de la entrada externa (dos ventanas): en la central, `EscuchaTCP(central, puerto=5055).iniciar()` con los emisores activados;
en la otra, `python emisor_externo_demo.py --cama 3 --puerto 5055 --hasta 600`.

## 5. Secuencia para adaptar la plataforma a equipos reales

1. **Hoy.** La única fuente es la reproducción de la base (`emisores/`). Todo lo que sigue (canal, receptor, reglas, scores, pantallas) ya trabaja con el contrato, no con la base.
2. **Adaptador por equipo.** Escribir un módulo que lea el protocolo del equipo (por ejemplo HL7 v2 o el formato del fabricante) y lo traduzca a paquetes del contrato, con su `dispositivo`, `tipo_dispositivo`, `cadencia_s` y `seq` propios. Validarlo con `validar_paquete`. No hay que tocar la central.
3. **Entrada.** Entregar los paquetes con `Central.ingresar_paquete(paquete)` (mismo proceso) o por `escucha_tcp.py` (otro proceso). Cambiar `host` y agregar autenticación y cifrado antes de salir de la máquina local: la prueba de concepto no los tiene.
4. **Alta de la cama.** Registrar al paciente con `Central.registrar_paciente(cama, **ficha)` y excluir esa cama de la reproducción con `activar_emisores(camas=[...])`, para no duplicar datos.
5. **Reloj real.** Con equipos reales el instante de recepción es la hora real: pasar `t_rec` en segundos del reloj común. El reloj simulado sirve para la reproducción; el cambio es de configuración del reloj, no de las reglas.
6. **Modo autónomo.** Crear la central con `autonomo=True` para que un hilo propio avance y emita aunque nadie mire la pantalla. Todo lector externo debe usar `with central.bloqueo:`.
7. **Central como servicio.** Cuando haga falta más de un puesto de trabajo, mover la `Central` a su propio proceso y dejar que Streamlit solo lea su estado (hoy la interfaz y la central comparten proceso).
8. **Verificar.** Repetir `pruebas_verificacion.py` y `validar_plataforma.py` con datos del equipo y documentar las diferencias.

## 6. Limitaciones conocidas

- El reloj es único: reiniciar o cambiar el origen en una sesión lo cambia para todas las abiertas.
- La central es única por proceso; no hay varias centrales ni persistencia del receptor (está en memoria y se reconstruye al reiniciar el proceso).
- Con el modo autónomo, la interfaz sigue avanzando bajo demanda; hay que decidir quién avanza el reloj antes de usarlos juntos.
- `escucha_tcp.py` es una prueba de concepto: sin autenticación, sin cifrado, solo `127.0.0.1` por defecto.
- No se probó con equipos reales: el contrato se validó con la reproducción de la base y con un emisor externo que también sale de la base.

## 7. Registro y trazabilidad

Modo `REGISTRO Y TRAZABILIDAD` de la interfaz (cinco pestañas). Los datos se guardan en `plataforma_uti.db`; `benchmark_uti.db` no se modifica.

| Pestaña | Contenido | Origen del dato |
|---|---|---|
| Bitácora | Alarmas, eventos técnicos, calidad de datos y acciones en orden cronológico, con filtros y descarga CSV. | `eventos` (alarmas), `eventos_calidad`, `auditoria` |
| Línea de tiempo por cama | Ingreso, laboratorio, alarmas, eventos y acciones de la cama; puntajes cada 6 h hasta 24 h atrás (opcional). | Base de la estadía + las tablas anteriores |
| Ciclo de vida de las alarmas | Activa/cerrada × reconocida/sin reconocer, tiempo hasta reconocer, duración; resumen por regla y por cama. | `eventos` |
| Auditoría de acciones | Inicio y fin de sesión, corrida nueva, reconocimientos, órdenes de ingreso y egreso, dotación, traslado de equipos. | `auditoria` |
| Procedencia del dato | Por variable: dispositivo, tipo, secuencia, instante de emisión y de recepción, demora, origen. | `Receptor.procedencia` / `BaseUTI.procedencia` |

**Auditoría con hash encadenado.** Cada fila guarda `hash_prev` (el hash de la fila anterior; la primera usa 64 ceros) y `hash`,
el SHA-256 de `hash_prev` y de todos los campos de la fila (separados por `\x1f`). La tabla solo admite agregar: dos disparadores
(`auditoria_sin_modificar`, `auditoria_sin_borrar`) rechazan `UPDATE` y `DELETE`. `Persistencia.verificar_auditoria()` recorre la cadena y
devuelve la primera fila que no coincide. Si alguien elimina los disparadores y altera o borra una fila intermedia, la verificación falla.

**Calidad de datos.** Los eventos del receptor los vuelca la `Central` (no el script de Streamlit) con `Registro.volcar_calidad`, de forma
idempotente: cada evento tiene una clave `generación|índice` y, si el receptor lo cierra más tarde, se actualiza su `t_fin`. Cuando el reloj
retrocede y el enlace se reconstruye, la central abre una corrida nueva y lo anterior queda como estaba.

**Limitaciones del registro.**
- La cadena no detecta el borrado de las últimas filas (para eso haría falta anclar la última huella fuera de la base).
- La auditoría deja constancia, no impide: quien tenga acceso al archivo puede reemplazarlo completo.
- Los eventos técnicos y de calidad existen solo con emisores virtuales; con lectura directa de la base no hay paquetes que controlar.
- Las alarmas se registran mientras `MONITOREO CLINICO` está abierto; el reloj es compartido entre sesiones.
- Al cargar la historia previa (t < 0) se generan muchos eventos de calidad; la bitácora los agrupa con `(× N)`.
- El laboratorio anterior al ingreso corresponde a la internación previa del paciente.

## 8. Fichas técnicas de indicadores

**Fichas.** `fichas_kpi.py` define una ficha por indicador con los elementos de la metodología de diseño de indicadores de gestión
(nombre, descripción, unidad, fórmula, frecuencia, fuente, responsable de la medición y del análisis), más dónde se calcula, cómo se verifica y
las limitaciones. Son 52: 35 históricos (cohorte MIMIC-III Demo) y 17 en vivo (unidad simulada, alarmas y calidad de datos del enlace).
La ficha histórica toma unidad, estado y subgrupos de `kpis_gestion_demo.csv`; `fichas_kpi.faltantes()` y una prueba comprueban que todo
indicador del CSV tiene ficha y que no sobra ninguna. El campo «meta» dice expresamente que no hay meta ni rango de referencia, y el
«responsable del análisis» queda «a definir por la unidad»: la plataforma no lo asigna.

**Orden de las camas por prioridad.** `presentacion_alarmas.orden_por_prioridad` ordena las tarjetas de la visión general con la clave
(estado de alarma de la cama, sin reconocer primero, más alarmas activas primero, número de box); las camas libres van al final. Usa el mismo
estado que ya colorea la tarjeta y no depende de tiempos ni de historial. Por defecto la visión general conserva el orden por número de box,
porque una posición fija ayuda a ubicar las camas; el orden por prioridad se elige con el selector «ORDEN DE LAS CAMAS».
