# Reporte de desempeño de un contact center: de exportaciones crudas a KPI conciliados

[English](README.md) · **Español**

> Un pipeline reproducible (Python + DuckDB) que integra siete exportaciones desordenadas de una operación de soporte sintética en una tabla agente-día, la publica en un reporte de Google Sheets con targets y semáforo, y en un dashboard público de Looker Studio. Cada capa está conciliada: 21 de 21 controles pasan en el periodo publicado y en una corrida de escala de 364 días.

![Dashboard de Looker Studio, página de resumen](assets/01_looker_overview.png)

*Proyecto de portafolio. El escenario es ficticio y todos los datos son sintéticos.*

## Ask (pregunta)

**Escenario.** Una operación de soporte ficticia de e-commerce: unos 50 agentes activos en 5 equipos y 2 sedes (UTC−6 y UTC−5), dos canales (voz; digital = tickets de correo y chat) y 13 semanas ISO completas de historia (2026-06-29 → 2026-09-27).

**El problema.** Cada mañana el analista descarga siete exportaciones de plataformas distintas, las cruza a mano y arma el reporte del día anterior. Cada plataforma identifica a los agentes de forma diferente, las horas vienen en zonas distintas y los promedios por equipo son promedios de promedios. El reporte tarda, no se puede auditar y los Team Leads no confían en los ratios.

**La tarea.** Sustituir ese reporte por uno automatizado y conciliado:
- un comando genera la tabla agente-día a partir de las exportaciones crudas;
- un botón en Google Sheets (*Refresh report*) la carga, la valida contra un manifiesto y aplica targets que los Team Leads pueden editar;
- Looker Studio muestra la vista ejecutiva.

**Medida de éxito.** El reporte se actualiza con un solo paso manual. Los totales de Sheets y Looker coinciden con el motor. Cada KPI tiene una sola definición en el [catálogo de KPI](reports/kpi_catalog.md).

**Stakeholders.**

| Stakeholder | Necesita | Frecuencia | Dónde |
|---|---|---|---|
| Head of Support Ops | Tendencia por equipo, cumplimiento de targets, trade-offs, riesgo de datos | Semanal / mensual | Looker Studio |
| Team Leads (×5) | Desempeño de su equipo por agente contra target; editar targets de su equipo | Diaria / semanal | Google Sheets |
| Analista de operaciones (dueño de los datos) | Pipeline reproducible, conciliación, calidad de datos | Cada corrida | DuckDB + manifiesto |

**Preguntas de negocio**

| ID | Pregunta | Responde en |
|---|---|---|
| BQ1 | ¿Cómo evolucionan la productividad (CPH, IPH, Productive Time %) por agente, equipo y semana? | [análisis](reports/analysis.md) · dashboard p. 1 |
| BQ2 | ¿Quién cumple los targets de CPH, AHT, CSAT y QA, y cuántas semanas seguidas? | [análisis](reports/analysis.md) · pestaña *Period report* · dashboard p. 2 |
| BQ3 | ¿Los agentes más rápidos sacrifican calidad? | [análisis](reports/analysis.md) · dashboard p. 3 |
| BQ4 | ¿Cuántas semanas tarda un nuevo ingreso en alcanzar el 90 % del CPH de sus pares y un AHT ≤ 110 % del de ellos? | [análisis](reports/analysis.md) · dashboard p. 4 |
| BQ5 | ¿Cuánto cambiarían los KPI si se ignoraran los problemas de datos? | [calidad de datos](reports/data_quality.md) · dashboard p. 5 |

**Respuestas resumidas**

- **BQ1.** Estable. El CPH de la compañía es 6.58. El CPH semanal se mantiene entre 6.59 y 6.73 cuando se excluyen los nuevos ingresos y un día con exportación faltante. Las diferencias entre equipos vienen de la mezcla de canales, no del desempeño.
- **BQ2.** Boreal cumple CPH y AHT en las 13 semanas. Delta está fuera en QA 8 de 13 semanas (75.1 contra 83.8 de los demás equipos). El CPH de Cedar está fuera 7 semanas porque su target de equipo único ignora su mezcla de voz y blended.
- **BQ3.** Moderadamente. Un AHT mayor va con un CSAT mayor (Spearman 0.40). La mitad más rápida de los agentes tiene cerca de 82 % de CSAT; la mitad más lenta, cerca de 89 %.
- **BQ4.** Unas nueve semanas para el nuevo ingreso mediano con un estándar de 90 % / 110 %. Depende del umbral: 4–5 semanas con 80–85 % / 115–120 %. Ver la tabla de sensibilidad en el [análisis](reports/analysis.md#bq4--rampa-de-nuevos-ingresos).
- **BQ5.** Las identidades sin resolver casi no afectan (0.27 % de las interacciones). Los defectos de exportación sí: una fila de totales duplica el AHT, un archivo reexportado infla el CPH de un día en 48 % y unir nombres como se escribieron pierde 18 % de los registros de CSAT y QA.

## Prepare (preparación de datos)

**Fuente.** Sintética. No hay datasets públicos con puntajes de QA y registros de estados de agente con esta estructura, y la licencia de los datos de tickets y CSAT candidatos no se pudo verificar. El generador (`src/generate.py`) usa una semilla fija y documenta cada parámetro en [proceso generador](reports/data_generation.md).

**Siete exportaciones**, cada una con sus propios identificadores, zonas horarias y hábitos de exportación:

| Exportación | Identifica al agente por | Notas |
|---|---|---|
| Roster (plantilla) | ID de empleado, alias por plataforma | 56 empleados, altas y bajas |
| Historial de equipo | Rangos de fechas (equipo y supervisor) | 68 rangos |
| Estados de agente | Login telefónico | Incluye fila de totales al final |
| Llamadas | Login telefónico | Incluye fila de totales; un día reexportado |
| Eventos de tickets | Correo | Un día faltante |
| CSAT | Agente del contacto encuestado; nombre escrito | Nombres escritos a mano |
| Evaluaciones QA | Nombre escrito | 757 evaluaciones |

**Defectos introducidos a propósito (X1–X10):** alias, zonas horarias, filas de totales, una exportación duplicada, un día faltante, un código de estado nuevo (`Coaching`), un login reutilizado, un contratista fuera de la plantilla, nombres escritos a mano y variantes de nombres de columna. La lista completa está en [proceso generador](reports/data_generation.md).

**Historias plantadas (P1–P7).** El generador introduce patrones a propósito: un equipo con QA bajo (P1), un cambio de supervisor a mitad del periodo (P2), un grupo de agentes rápidos (P5), la curva de un nuevo ingreso (P4), un agente que cambia de equipo (P3) y la trampa del promedio de promedios (P7). No se afirma que se descubren; se afirma que el pipeline y el análisis las recuperan.

## Process (proceso)

El pipeline está por capas en DuckDB (SQL en [`sql/`](sql/)) y publica dos CSV y un manifiesto.

```
exportaciones crudas ──► stg_* (parseo, nombres normalizados, zonas horarias, sin filas de totales)
                     ──► ref_*/dim_alias (plantilla, alias válidos por fecha, historial de equipo)
                     ──► int_* (identidad resuelta por fecha; duplicados eliminados; días faltantes reportados)
                     ──► fct_agent_day (una fila por empleado + fecha local)
                     ──► vw_kpi_* (KPI como SUM(numerador) / SUM(denominador))
                     ──► agent_day.csv · data_quality.csv · manifest.json
                     ──► Google Sheets (Apps Script: validación contra manifiesto, targets, semáforo)
                     ──► Looker Studio (conectado a la hoja)
```

**Identidad.** Cada fila se atribuye a un agente por el alias válido en la fecha del evento. Cobertura resuelta por fuente: estados de agente 99.76 %, llamadas 99.78 %, eventos de tickets 99.65 %, CSAT 99.69 %, QA 98.15 %. Las filas sin resolver se cuentan y se excluyen de los KPI de agente: 0.27 % de las interacciones, sobre todo de un contratista fuera de la plantilla ([calidad de datos](reports/data_quality.md#3-resolución-de-identidad)).

**KPI.** Ocho KPI construidos desde 14 medidas. Los ratios siempre se reagregan desde su numerador y denominador, nunca como promedio. Definiciones completas, SQL y valores están en el [catálogo de KPI](reports/kpi_catalog.md).

**Manifiesto.** La corrida publicada se verifica antes de que Sheets la acepte. Conteos y sumas salen de la misma corrida de DuckDB:

| Campo | Valor |
|---|---|
| ID de corrida | `23bef1aa1406` (semilla `20261217`) |
| Periodo | 2026-06-29 → 2026-09-27 (13 semanas ISO) |
| Filas agente-día | 3,702, una por `employee_id + date` (sin duplicados) |
| Contactos · interacciones | 159,560 · 164,495 |
| Llamadas atendidas · segundos de manejo | 86,783 · 40,465,702 |
| Tickets tocados · respuestas · resueltos | 72,777 · 77,712 · 45,374 |
| Segundos registrados · productivos | 101,366,880 · 87,309,480 |
| Respuestas CSAT · satisfechas | 19,970 · 17,006 |
| Evaluaciones QA · suma de puntajes · fallas críticas | 743 · 60,991 · 23 |

**Conciliación.** Sheets y Looker se comparan con DuckDB fila por fila: número de filas, llaves distintas, las 14 sumas de medidas y un SHA-256 de cada fila de cada pestaña. Los ratios se recalculan como suma/suma y deben coincidir dentro del redondeo de visualización. Resultado: 21 de 21 controles pasan, en el periodo publicado y en la corrida de escala ([detalle](reports/reconciliation/README.md)).

**Trampa de cálculo (P7).** El AHT de la compañía es 466.3 s ponderado por llamadas. Promediar el AHT diario de cada agente da 477.6 s (+11.3 s, +2.4 %). La diferencia es mayor en nuevos ingresos con pocas llamadas largas al inicio. Por eso el reporte nunca promedia ratios.

## Analyze (análisis)

Los hallazgos están en [`reports/analysis.md`](reports/analysis.md); cada cifra está en [`reports/analysis/figures.json`](reports/analysis/figures.json) y se regenera desde la corrida con `python -m src.analysis --check`.

- **La productividad es estable.** El CPH semanal oscila entre 6.38 y 6.70. Las dos caídas tienen explicación: la cohorte de 5 nuevos ingresos empieza en *Training* (semana del 2026-07-27), y un día no tiene exportación de tickets (2026-08-08).
- **La brecha de QA de Delta es real (P1).** 75.1 contra 83.8 de los demás equipos, nunca en target, y su CSAT es el más bajo (81.9 %). Su tasa de fallas críticas es cercana a la de Boreal, así que la brecha está en el puntaje global.
- **El CSAT bajo se concentra en pocos agentes.** Sin sus tres agentes con CSAT más bajo, el CSAT de cada equipo sube entre 4.7 y 8.2 puntos.
- **El CPH de Cedar es un problema de target.** Sus agentes de voz (5.70) y blended (6.54) cumplen su target de skill, pero el target único de equipo de 6.5 no refleja su mezcla.
- **Velocidad y calidad (BQ3).** Los cinco agentes más rápidos (P5) promedian 363 s de AHT contra 481 s del resto, con menor CSAT (82.6 % vs 85.9 %). Ser rápido no siempre cuesta calidad, así que el AHT debe leerse junto con CSAT y QA.
- **Rampa de nuevos ingresos (BQ4).** En nueve semanas el CPH sube de 65 % a 93 % de los pares y el AHT baja de 158 % a 104 %. Con el estándar 90 % / 110 %, el ingreso mediano lo cumple en la semana 9. El umbral es una decisión de política, así que la respuesta cambia con él.

**Gráficas.**

| Cumplimiento de targets (p. 2) | Velocidad vs calidad (p. 3) |
|---|---|
| ![Cumplimiento de targets](assets/02_looker_target_attainment.png) | ![Velocidad vs calidad](assets/03_looker_speed_vs_quality.png) |

| Rampa de nuevos ingresos (p. 4) | Calidad de datos (p. 5) |
|---|---|
| ![Rampa de nuevos ingresos](assets/04_looker_new_hire_ramp.png) | ![Calidad de datos](assets/05_looker_data_quality.png) |

## Share (compartir)

- **Reporte en Google Sheets (solo lectura, público):** [abrir la hoja](https://docs.google.com/spreadsheets/d/1QMRJ2WhKco2LJwY8VGyWhrSiimJX1HLCqmCsLfzaME0/edit). Diez pestañas: scorecard diario, reporte por periodo, scorecard semanal, targets, calidad de datos, registro de carga y los datos agente-día. El menú *Refresh report* lo reconstruye desde el CSV publicado y subido a Drive.
- **Dashboard de Looker Studio (público, sin iniciar sesión):** [abrir el dashboard](https://datastudio.google.com/reporting/9873ad89-1651-4b35-ac7e-53d3df5d27ed). Cinco páginas: Resumen, Cumplimiento de targets, Velocidad vs calidad, Rampa de nuevos ingresos y Calidad de datos.
- **Filtro de equipo y selector de semana** (GIF):

![Filtro de equipo](assets/10_looker_team_filter.gif) ![Selector de semana](assets/11_looker_week_selector.gif)

| Sheets: targets | Sheets: scorecard diario |
|---|---|
| ![Pestaña de targets](assets/06_sheets_targets.png) | ![Scorecard diario](assets/07_sheets_daily_scorecard.png) |

Más evidencia en [`assets/`](assets/): el reporte por periodo (`08`) y el registro de carga (`09`).

**Escala.** El mismo pipeline corre en 364 días (14,883 filas agente-día y 3,015 semanales):

| Capa | Tiempo |
|---|---|
| Generador (siete exportaciones) | 38.9 s |
| Pipeline en DuckDB | 6.0 s |
| *Refresh report* en Sheets | 69.6 s (límite de Apps Script: 360 s) |

El periodo publicado se actualiza en 22.4 s; la corrida de escala necesita unas 3 veces más tiempo para 4 veces más filas. Dominan las escrituras.

## Act (acción)

### Recomendaciones

Cada recomendación lista las alternativas consideradas. Los datos respaldan la dirección; la decisión final depende de las políticas del cliente.

1. **Ponderar el target de CPH del equipo por la mezcla de canales (Cedar).**
   - *Recomendada:* un target de equipo igual a los targets de skill ponderados por horas-agente de cada equipo. Justo entre mezclas y fácil de explicar en una frase.
   - *Alternativa A:* quitar la fila de equipo y mostrar solo targets de skill. Más simple, pero pierde la vista de equipo que usan los Team Leads.
   - *Alternativa B:* mantener el target único de 6.5. Sin cambio, pero Cedar seguirá fuera de target por razones que no son de desempeño.
2. **Calibrar QA antes de dar coaching (Delta).**
   - *Recomendada:* una sesión de calibración del formulario de QA con los evaluadores de Delta y una muestra de contactos evaluados; después, coaching a los tres agentes con menor puntaje.
   - *Alternativa A:* dar coaching primero. Empieza más rápido, pero la brecha puede venir de cómo evalúan los evaluadores, no de los agentes.
   - *Alternativa B:* bajar el target de QA de Delta. Oculta la brecha en lugar de explicarla.
3. **Leer el AHT con una compuerta de calidad.**
   - *Recomendada:* mantener el target de AHT, pero contarlo como cumplido solo si CSAT ≥ 85 % y QA ≥ 80.
   - *Alternativa A:* mantener AHT ≤ 480 s solo. Premia la velocidad, que BQ3 muestra que puede costar CSAT.
   - *Alternativa B:* quitar el AHT para agentes digitales y blended, que no tienen llamadas. Limpio, pero deja sin medir el trabajo de voz de los blended.
4. **Acordar el estándar de rampa con el cliente antes de usar BQ4.**
   - *Recomendada:* pedir al cliente sus propios umbrales de CPH y AHT y un horizonte. Mostrar la tabla de sensibilidad junto al resultado.
   - *Alternativa A:* mantener 90 % / 110 %. Defendible, pero la respuesta va de 4 a 9 semanas según el umbral.
   - *Alternativa B:* comparar con la mediana del skill en toda la operación en lugar de pares del mismo equipo. Grupos más grandes, pero mezcla equipos con cargas de clientes distintas.
5. **Exigir el contrato de exportación en el origen.**
   - *Recomendada:* pedir a cada plataforma que no incluya filas de totales, no reexporte días cerrados y mantenga un solo identificador de agente. El pipeline seguirá detectando las violaciones, pero no debería tener que corregirlas.
   - *Alternativa A:* seguir corrigiendo en el pipeline. Funciona hoy, pero cada defecto nuevo requiere código.
   - *Alternativa B:* alertar cuando falte un archivo diario. Útil, pero las alertas automáticas están fuera del alcance de este caso.
6. **Decidir cómo clasificar el estado `Coaching`.**
   - *Recomendada:* agregarlo como categoría propia no productiva. No es trabajo productivo, y reportarlo aparte mantiene visible el tiempo de coaching.
   - *Alternativa A:* tratarlo como productivo. Sube el Productive Time de 86.13 % a 86.32 % (efecto pequeño, pero contaría el coaching como tiempo de manejo).
   - *Alternativa B:* dejarlo como código desconocido (comportamiento actual: se cuenta como registrado, no productivo, y se reporta en calidad de datos).
7. **Atribuir el CSAT por ID de contacto, no por nombre escrito.**
   - *Recomendada:* pedir a la herramienta de encuestas que envíe el ID del contacto. El nombre escrito queda solo como verificación cruzada.
   - *Alternativa A:* hacer el cruce por nombre. Pierde 18 % de las respuestas solo por variantes al escribir, como muestra BQ5.
   - *Alternativa B:* seguir cruzando por nombre con normalización. Funciona con estos datos, pero depende de cómo escribe la gente.

### Siguientes pasos

1. Obtener los targets y el estándar de rampa del cliente, y reemplazar los valores semilla de la pestaña de targets.
2. Hacer la sesión de calibración de QA con Delta y revisar el resultado el siguiente trimestre.
3. Publicar una segunda corrida con muestras reales de exportación para probar el pipeline fuera de datos sintéticos.

### Datos adicionales que cambiarían el análisis

- **Datos de colas** (volumen ofrecido, tasa de abandono, nivel de servicio): necesarios para medir capacidad, que este caso no modela.
- **Adherencia al horario y ocupación:** para separar agentes ociosos de agentes ocupados y lentos.
- **Registros de calibración de QA e IDs de evaluador:** para distinguir la calidad del agente del sesgo del evaluador (la pregunta de P1).
- **Cuatro o más trimestres de historia:** las rachas y rampas aquí están cortadas en 13 semanas; la estacionalidad necesita al menos un año completo.
- **Bitácoras de coaching y sus resultados:** para probar si el coaching cambia CSAT y QA, no solo describir dónde están las brechas.

## Cómo ejecutar

```powershell
git clone https://github.com/lernestoadiaz/C03-cx-agent-performance-reporting.git
cd C03-cx-agent-performance-reporting
python -m venv .venv
.venv\Scripts\activate           # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m src.run                # genera las siete exportaciones y corre el pipeline (unos 12 s)
python -m src.analysis --check   # recalcula cada cifra de reports/analysis.md
python -m pytest                 # 58 pruebas de Python
node --test tests/apps_script/logic.test.mjs   # 13 pruebas de la lógica de Apps Script (Node.js)
```

Requiere Python 3.12 o más reciente (probado en 3.15). `python -m src.run --period scale` ejecuta la prueba de 364 días.

**Google Sheets y Looker.** El CSV publicado y el manifiesto se suben a Drive; el menú *Refresh report* de la hoja los carga. El código de Apps Script está en [`apps_script/`](apps_script/) y se sincroniza con `clasp`. Python no necesita credenciales de Google.

## Estructura del proyecto

```
src/            generador, pipeline, análisis, conciliación
sql/            capas de DuckDB y vistas de KPI (00–07)
apps_script/    reporte de Google Sheets: validación, targets, semáforo, pestañas
tests/          pruebas de pytest y de Node
reports/        generación de datos, modelo, calidad de datos, catálogo de KPI, análisis, diseño, conciliación
assets/         capturas y GIF
data/raw/       exportaciones generadas (no están en el repo; las reproduce src.run)
data/processed/ tabla agente-día publicada, manifiesto, calidad de datos
```

## Limitaciones

- **Datos sintéticos.** Los parámetros son rangos plausibles elegidos por el autor. Las cifras describen el generador; el método (integración, identidad, ponderación, conciliación) es el entregable.
- **Un trimestre.** Rachas y rampas se cortan en 13 semanas. La corrida de escala revisa volumen, no estas respuestas.
- **Muestras pequeñas de QA.** Unas 13 evaluaciones por agente por trimestre. Usar QA a nivel de equipo o periodos más largos.
- **Asociación, no causa.** BQ3 muestra una relación entre velocidad y calidad, no que ir más lento subiría el CSAT.
- **Los umbrales de BQ4 son una convención.** 90 % / 110 % es una decisión de diseño, no un estándar medido.

## Inspiración

Inspirado en retos de reporte recurrentes que he trabajado como Ops Intelligence Analyst en una operación de soporte multicanal. Todos los datos de este proyecto son sintéticos. No representa a ningún empleador, cliente ni dato real.

## Herramientas

Python (numpy, pandas) · DuckDB (SQL) · pytest · Node.js (pruebas de la lógica de Apps Script) · Google Sheets + Apps Script · clasp · Looker Studio

## Licencia

Código y datos generados: MIT.

## Acerca de

Luis Acosta — Data & BI Analyst.
