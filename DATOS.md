# Datos y atribución

La plataforma funciona con una cohorte de 15 camas armada a partir de dos conjuntos abiertos de PhysioNet.
Este repositorio incluye solo el recorte necesario para reproducir los resultados del trabajo (la base derivada `benchmark_uti.db`,
la copia con fallas inyectadas `benchmark_uti_validacion.db`, las tablas de apoyo en CSV y los 15 tramos de señal en `SCRIPTS/tramos_base`).
No incluye las bases originales completas.

## Fuentes

- **MIMIC-III Clinical Database Demo** (datos clínicos de 100 pacientes de UTI).
  Johnson AEW, Pollard TJ, Shen L, Lehman LH, Feng M, Ghassemi M, Moody B, Szolovits P, Celi LA, Mark RG.
  MIMIC-III, a freely accessible critical care database. *Scientific Data* 3:160035 (2016). https://doi.org/10.1038/sdata.2016.35
- **MIMIC-III Waveform Database Matched Subset** (señales fisiológicas asociadas a pacientes de MIMIC-III).
  Moody B, Moody G, Villarroel M, Clifford GD, Silva I. MIMIC-III Waveform Database Matched Subset (version 1.0). PhysioNet (2020).
  https://doi.org/10.13026/c2294b
- Cita general de PhysioNet: Goldberger AL, et al. PhysioBank, PhysioToolkit, and PhysioNet. *Circulation* 101(23):e215-e220 (2000).

## Uso responsable

Los datos están desidentificados y provienen de pacientes de un hospital de Estados Unidos. Se usan solo con fines académicos y de investigación.
Los tramos de señal y las tablas derivadas se redistribuyen bajo los términos de licencia de cada conjunto de origen; antes de hacer público
el repositorio conviene revisar esas condiciones en las páginas de PhysioNet de cada conjunto y mantener esta atribución.

Los escenarios con fallas inyectadas (`benchmark_uti_validacion.db`) son sintéticos y se usan solo para validar reglas de alarma y calidad de datos.
