<img src="sitio/logo.png" alt="Logotipo de Inti: una gota con olas" width="96" align="right">

# Inti

El objetivo de este proyecto de código abierto es construir un inventario une datos de la **lluvia** (INAMHI, pluviómetros municipales, NASA IMERG) y la **marea** (INOCAR, estación Guayaquil-Río) para estimar **con qué condiciones se anega un punto crítico**. El objetivo es **convertir el pronóstico oficial de lluvia junto con la tabla de mareas en una lista de puntos a vigilar**, con evidencia histórica verificable.


## Motivación

La lluvia en Guayaquil es drenado a través de el Río Daule, Río Guayas y el Estero Salado. Si la marea es alta (*pleamar*), este drenaje puede ser reducido o interrumpido temporalmente, lo cual puede causar anegaciones. En otras palabras, la misma lluvia puede no anegar si la marea es baja (*bajamar*). Debido a que las mareas se predicen con años de antelación, saber con qué marea
se anegó cada zona permite una predicción de «¿puede llover mañana?» a «mañana entre las 14:00 y las 18:00, inspeccionar primero estas zonas con alta probabilidad de anegación». El proyecto mide si este efecto de pleamar/bajamar se cumple en base a datos existentes([`validacion_pronostico.md`](documentacion/validacion_pronostico.md)). 


```mermaid
flowchart LR
  ENOS["El Niño (ENOS)"]
  LL["Lluvia en la ciudad<br/>pronóstico INAMHI · IMERG diaria"]
  LP["Lluvia de los días previos"]
  MA["Marea astronómica<br/>tabla del INOCAR"]
  RIO["Caudal del Guayas<br/>lluvia en la cuenca, represas"]
  NIV["Nivel del río y los esteros<br/>en las descargas"]
  CUE["Cuenca de drenaje <br/> y su descarga<br/>Daule, Guayas o esteros"]
  HOR["¿Coincide el pico de escorrentía<br/>con la pleamar en esa descarga?"]
  ESC["Agua que entra<br/>a la red de drenaje"]
  CAP["Capacidad de desagüe<br/>descargas sumergidas, compuertas"]
  ZON["Rasgos fijos de la zona<br/>cota, red, sumideros obstruidos"]
  ANE["Anegación real"]
  COB["Cobertura de observación<br/>cámaras, prensa, avenidas"]
  REP["Reporte de anegación<br/>inventario"]
  HIS["Historial de reportes<br/>de la zona"]

  ENOS --> LL & RIO & NIV
  MA --> NIV
  RIO --> NIV
  LL --> ESC
  LP --> ESC
  ESC --> HOR
  NIV --> HOR
  CUE --> NIV
  CUE --> ESC
  HOR --> CAP
  ZON --> CAP
  ESC --> ANE
  CAP --> ANE
  ZON --> ANE
  ANE --> REP
  COB --> REP
  ZON -.-> HIS
  COB -.-> HIS

  classDef medido fill:#eef5fd,stroke:#257de0,stroke-width:2px,color:#191919
  classDef nomedido fill:#ffffff,stroke:#666666,stroke-width:1.5px,stroke-dasharray:5 4,color:#191919
  class LL,LP,MA,REP,HIS medido
  class ENOS,RIO,NIV,CUE,HOR,ESC,CAP,ZON,ANE,COB nomedido
```

- La marea actúa **a través del desagüe**: con pleamar, las descargas al río y a los esteros quedan sumergidas y el agua de lluvia sale más lento. No basta con saber que mañana habrá pleamar: hay
  que saber **a qué cuerpo de agua descarga cada cuenca** (Daule, Guayas o Estero Salado) y si el **pico de escorrentía** llega a la descarga **con la marea alta**. En zonas sin red pluvial o con
  sumideros obstruidos, el agua se acumula aunque la marea esté baja.
- Esta hipótesis no es nueva: es la base del diseño del drenaje de la ciudad. El Plan Maestro de
  Interagua (2021) atribuye las inundaciones pluviales a la lluvia «y por el efecto combinado de
  los niveles de marea y de los ríos en las partes más bajas» (p. 636). Calcula la marea de diseño
  por separado para las descargas a los ríos Daule y Guayas y para las descargas a los esteros, y
  toma como «la condición más desfavorable» que el pico del hidrograma de salida encuentre la
  marea alta en la descarga (p. 655). Lo nuevo aquí es **medir con eventos reales** cuánto pesa
  esa coincidencia.
- El mismo documento advierte que la lluvia intensa y los picos de marea son independientes: que
  coincidan es cuestión de azar, no de física (p. 655). Por eso hace falta la hora de cada
  evento, y no solo el día.
- Lo que se observa es el **reporte**, no la anegación. Un reporte depende también de que alguien
  mire (cámaras, prensa, avenidas visibles). Por eso «no reportado» no significa «no anegado».
- El **historial** de una zona resume a la vez sus rasgos fijos y cuánto se la observa. Por eso
  sirve para ordenar zonas, aunque no distingue entre las dos causas.

**Qué usa cada pieza.**
- **El modelo** (regresión logística) recibe la lluvia del día y de los días previos, la pleamar
  máxima, su interacción con la lluvia, el historial de la zona y el esfuerzo de reporte de la
  ciudad.
- **Qwen** no calcula riesgo. Recibe la lista ya ordenada, la lluvia del pronóstico, la altura y
  la hora de la pleamar y, por zona, la evidencia «reportada en a de b días con condiciones
  similares». Con eso redacta acciones del catálogo. No recibe la hora del pico de lluvia, así
  que no puede saber si coincide con la pleamar.

Referencia: Interagua C. Ltda., [*Ajuste y revisión del Plan Maestro de los servicios de agua
potable, alcantarillado sanitario y drenaje pluvial de Guayaquil*, Tomo I](https://www.interagua.com.ec/sites/default/files/2023-03/tomo_i._vf_0.pdf)
(2021), cap. 7, pp. 636 y 654–655.

**Qué dicen los datos hasta ahora.** Validación temporal: el modelo se ajustó con datos hasta
2023, se congeló y se evaluó con 2024–2026. Detalle completo en
[`validacion_pronostico.md`](documentacion/validacion_pronostico.md).

![Infografía de la validación: la lluvia distingue los días con reportes (89 de cada 100 pares frente a 50 al azar); el historial de la zona ordena las zonas (34 de cada 100 zonas reportadas estaban en las 10 primeras, frente a 8 al azar); el efecto de la marea aún no es concluyente (con ≥ 40 mm, 12 de 35 días con pleamar alta tuvieron reportes, frente a 8 de 41 con pleamar baja, con intervalos que se solapan)](documentacion/figuras/validacion_pronostico.svg)

En resumen: **la lluvia dice qué días vigilar**, **el historial dice qué zonas primero**, y **la
marea todavía no muestra un efecto claro**. Para medirlo hace falta lluvia por hora, que es lo
que se pide al INAMHI y a SEGURA EP.

**Un caso que el mapa estático no marcaba.** La prueba se planteó como un ensayo
retrospectivo, parecido a evaluar un biomarcador nuevo frente al protocolo vigente:

1. **El protocolo vigente** es el mapa público de vulnerabilidad de SEGURA EP (vías inundables,
   señalética, sitios de marea alta), tal como estaba a fines de 2023.
2. **La prueba nueva** es la lista diaria del proyecto: las 10 zonas de 1 km que el modelo pone
   primero cada día. El modelo se ajustó solo con datos hasta 2023 y quedó congelado.
3. **La verdad de referencia** son los reportes reales de anegación de 2024 a 2026, que ninguno
   de los dos había visto: 141 zona-días con reportes.
4. **Resultado:** 73 de esos 141 reportes cayeron en zonas que el mapa de 2023 no marcaba. La
   lista encontró **30 de esos 73** (IC 95 % 0,31–0,53). Dentro del mapa encontró 13 de 68
   (0,12–0,30). Es decir, la lista aporta más justo donde el mapa no llega.

**Por qué funciona.** Las cifras del modelo quedaron fijas en 2023, pero cada zona lleva la
cuenta de sus reportes anteriores, y esa cuenta se actualiza con cada nuevo reporte. Una zona que
empieza a anegarse sube en la lista a los pocos reportes, sin esperar a que alguien añada un
tramo al mapa.

**Ejemplo: Chongón, sector Colibrí 2.**
- Tenía un solo reporte antes de 2024 (enero de 2022). La marca oficial más cercana en el mapa de
  2023 estaba a 15 km.
- El 12-ene-2024, con ese único antecedente, la lista lo ponía en el puesto 40 de 132 y no lo
  señaló.
- Con los reportes siguientes subió: 16.º, 7.º, 6.º en enero y febrero de 2024. Desde el 11 de febrero
  de 2025 quedó entre los tres primeros en sus días con reportes, y primero en cinco. En total
  estuvo en la lista en 10 de sus 12 días con reportes.
- SEGURA EP añadió un tramo de vía inundable ahí en el mapa de 2024. Del mapa solo se conoce el
  año, así que no se puede decir si la lista se adelantó semanas o meses.

**Lo que esto no demuestra.** Los reportes vienen de la propia capa de eventos de SEGURA EP:
SEGURA EP sí conocía el lugar, y lo incorporó a su mapa. El aporte es unir el registro fechado con
una lista diaria de forma sistemática y verificable. Lo que sube una zona es su historial, no la
lluvia ni la marea, que solo deciden qué días vigilar. No se compara con Amaru ni con Flood Hub,
porque no hay archivo de lo que mostraron esos días. Detalle y límites en
[`contraste_mapas_oficiales.md`](documentacion/contraste_mapas_oficiales.md).

No compite con Amaru ni con Flood Hub, que avisan al público. Este proyecto ofrece evidencia y una
herramienta interna para quien decide dónde inspeccionar. Sus datos abiertos también podrían
alimentar esas aplicaciones.

## Demostración

![Demostración: mapa de anegaciones, vista por evento, recomendaciones experimentales con dos borradores comparados a ciegas (reglas y Qwen local), evaluación humana, revisión asistida y lugares que el mapa estático no marcaba](documentacion/demo/demo.gif)

Video en mejor calidad (2 min 38 s): [`documentacion/demo/demo.mp4`](documentacion/demo/demo.mp4).
Muestra, en este orden:
- **el sitio** (0:00): mapa, ficha de un punto, vista por evento con la marea del día y
  calendario de pleamares;
- **la página «Recomendaciones (experimental)»** (0:25): lluvia de ejemplo, zonas ordenadas por
  el modelo con evidencia «a de b días», dos borradores comparados a ciegas (reglas y Qwen
  ejecutado **en el propio equipo**; la espera del modelo va acelerada), evaluación, resultado
  después del evento y valoración de cada acción;
- **«Datos y método»** (1:28): cómo funcionan las recomendaciones y qué no son;
- **la herramienta interna** (1:38): revisión «Por lugar» y «Uno a uno»;
- **lo que el mapa estático no marca** (2:07): reportes 2024–2026 fuera del mapa de
  vulnerabilidad de 2023 que el modelo, ajustado solo con datos hasta 2023, puso en su lista.

Los datos son públicos (capa de eventos de SEGURA EP, mareas del INOCAR, NASA IMERG) y el sitio
está en modo borrador local. Los 45 mm son un ejemplo, no un pronóstico real. El video se
rehace con `uv run --with playwright python scripts/grabar_demo.py` cuando cambia la interfaz.


## Qué aporta frente a aplicaciones que ya existe

| | [Google Flood Hub](https://sites.research.google/floods/l/0/0/3) | [Amaru](https://amaruapp.com/info.php) | [Mapas de SEGURA EP / IGM](https://seguraep.gob.ec/index.php/geoportal-2) | **Inti (este proyecto)** |
|---|---|---|---|---|
| Qué responde | ¿Crecerá un río en los próximos 7 días? | ¿Qué riesgo de clima hay en las próximas horas en mi ciudad? | ¿Qué zonas son susceptibles? | **¿Qué zonas se reportaron anegadas, con cuánta lluvia y con qué pleamar? ¿Dónde inspeccionar primero mañana?** |
| Escala | cuencas y ríos | ciudad | zonas (1:5 000) | **zona de 1 km a intersección, con su precisión** |
| Marea | no | mencionada | no | **sí: tabla del INOCAR para cada evento** |
| Registro histórico de eventos | no | no | no | **sí: 2011–2026, con fuente citada de cada registro** |
| Para quién | público general | público general | planificación | **personal técnico y comités comunitarios** |


## Instalación y uso

### Descargar e instalar (sin saber programar)

Cada versión en la página **Releases** del repositorio trae dos archivos ZIP:

| Archivo | Para quién | Cómo se usa |
|---|---|---|
| `inti-sitio-<versión>.zip` | Cualquier persona, en cualquier equipo con un navegador moderno, también Windows antiguos y teléfonos | Descomprimir y doble clic en `index.html`. No instala nada |
| `inti-<versión>.zip` | Personal técnico que revisa registros y prueba el plan de vigilancia | Descomprimir y doble clic en `instalar_y_abrir_windows.bat` (o `instalar_y_abrir_macos.command`, o `instalar_y_abrir_linux.sh`). La primera vez instala `uv`, Python 3.12 y las dependencias, y descarga los datos públicos (30–40 min, `scripts/preparar_datos.py`); después abre en segundos |

Ninguno lleva datos sin licencia de redistribución: el sitio es la versión pública (solo
registros revisados) y la herramienta trae solo código; `datos/borrador/` y el video quedan fuera
(`.gitattributes`). Para el modelo de lenguaje hace falta además `llama-server` con un modelo
local (ver abajo); sin él, todo funciona con el borrador por reglas.

Cómo se arma una versión:

```bash
uv run python scripts/construir_paquetes.py          # deja los dos ZIP y sus sumas SHA-256 en dist/
git tag v0.1.0 && git push origin v0.1.0             # GitHub Actions prueba en Linux y Windows y
                                                     # crea el borrador de la versión con la herramienta
```

Después se adjunta a mano el ZIP del sitio al borrador y se publica: el sitio necesita los datos
locales, que no están en Git. El paquete de la herramienta sale del último commit, así que los
cambios sin confirmar no entran. Mientras el repositorio sea privado, solo sus colaboradores ven
las versiones.

### Uso diario: tres piezas

| Pieza | Qué es | ¿En vivo? | Cómo se abre |
|---|---|---|---|
| **Sitio** (`sitio/index.html`) | Mapa público: anegaciones, vista por evento, pleamares | Es una **foto** de los datos. La actualización automática la rehace 3 veces al día; las capas de SEGURA EP se consultan en vivo desde el navegador | `open sitio/index.html` (sin servidor) |
| **Herramienta interna** (Streamlit) | Revisión de registros, captura, plan de vigilancia, contraste con el mapa oficial | Sí: lee y escribe la base local en cada clic | `uv run python scripts/iniciar_captura.py` → http://localhost:8501 |
| **Modelo de lenguaje local** (opcional) | Qwen en `llama-server`, para el borrador del modelo en el plan (herramienta y página «Recomendaciones» del sitio) y la extracción de lugares | Sí, mientras el servidor esté abierto | ver abajo |

```bash
# 1. (Opcional) servidor del modelo local, en una terminal aparte; tarda ~1 min en cargar
Q=~/Library/Caches/llama.cpp/qwen4
llama-server -m $Q/Qwen4-35B-A3B-Q4_K_M-00001-of-00003.gguf \
  --spec-type draft-mtp -md $Q/mtp-Qwen4-35B-A3B-Q8_0.gguf --port 8080 -c 8192
curl -s http://127.0.0.1:8080/v1/models        # comprobar que responde

# 2. Herramienta interna (usa el modelo si está en GR_LLM_URL, por defecto el puerto 8080)
uv run python scripts/iniciar_captura.py

# 3. Sitio: rehacer la foto con los datos actuales y abrirla
uv run python scripts/exportar_sitio.py --borrador   # LOCAL: incluye registros sin revisar
open sitio/index.html
open sitio/plan.html     # recomendaciones experimentales; usa Qwen si está encendido
```

Sin el servidor del modelo, todo funciona igual: el plan muestra solo el borrador por reglas y
la extracción de lugares usa una regla simple.

### Sitio público en GitHub Pages

```bash
uv run python scripts/publicar_sitio.py              # construye datos/procesados/sitio_publico
open datos/procesados/sitio_publico/index.html       # revisarlo antes de subir
uv run python scripts/publicar_sitio.py --publicar   # lo sube a la rama gh-pages
```

Solo entran los registros **revisados por una persona** y de fuentes que permiten redistribuir.
Las capas oficiales (como la de eventos de SEGURA EP) necesitan una autorización escrita
registrada en `datos/referencia/autorizaciones_redistribucion.yaml`. De la marea solo se publican
los días con eventos y las próximas semanas; las series del INAMHI no se publican. La sección
«Revisar pendientes → Por lugar» tiene un botón para ver lo que sí puede publicarse (notas de
prensa) y botones para los casos citados en este README.

Para activarlo, una sola vez: el repositorio debe ser público (o tener GitHub Pro); en GitHub,
*Settings → Pages → Deploy from a branch → `gh-pages` / (root)*. El sitio queda en
`https://<usuario>.github.io/<repositorio>/`. La herramienta interna y el modelo de lenguaje no
pueden alojarse ahí: siguen siendo locales.

### Instalación

Requisitos: macOS, Linux o **Windows 10/11 de 64 bits**, y [`uv`](https://docs.astral.sh/uv/)
(en macOS: `brew install uv`). `uv` descarga Python 3.12 si hace falta.

- **Windows:** doble clic en `windows\instalar.bat` y después en
  `windows\iniciar_herramienta.bat`. `windows\programar_actualizacion.bat` programa la
  actualización automática en el Programador de tareas, sin permisos de administrador.
  Windows XP, Vista, 7 y 8 no pueden ejecutar Python 3.12. En esos equipos se puede abrir el sitio
  estático en un navegador moderno o en un teléfono.
- **Docker** (cualquier sistema; en Windows, Docker Desktop con WSL 2): `docker compose up --build`
  abre la herramienta en http://localhost:8501 y el sitio en http://localhost:8000. La carpeta
  `datos/` se monta desde el equipo; las credenciales van en `API.env`.

```bash
uv sync                                                    # instala dependencias
uv run pytest                                              # pruebas (sin red)

# Fase 1: inspeccionar y descargar capas del geoportal municipal (solo lectura)
uv run python scripts/descargar_capas_municipales.py --solo-metadatos
uv run python scripts/descargar_capas_municipales.py --capas 4 5 9 20 21

# Diccionario de topónimos (≈1 400 entradas) a partir de las capas descargadas
uv run python scripts/construir_toponimos.py

# OpenStreetMap (calles, una consulta Overpass); luego rehacer el diccionario
uv run python scripts/descargar_osm.py
uv run python scripts/construir_toponimos.py

# Capas públicas de SEGURA EP (eventos 2011–2026, vías inundables, señalética, marea alta)
uv run python scripts/descargar_capas_segura_ep.py

# Mareas predichas INOCAR, Guayaquil-Río (≈2 s entre consultas; ~25 min la primera vez)
uv run python scripts/descargar_mareas_inocar.py --desde 2023-01-01

# Boletines INAMHI (diario y mensual) y serie mensual histórica de datosabiertos
uv run python scripts/actualizar_inamhi.py --csv-mensual ruta/al/precipitacion_total_mensual.csv

# Importar eventos (capa SEGURA EP + datos/referencia/fuentes_eventos.yaml) al inventario
uv run python scripts/importar_fuentes_publicas.py

# Herramienta interna de revisión y captura (se abre en el navegador)
uv run python scripts/iniciar_captura.py

# Pronóstico experimental: validación temporal + modelo para el «Plan de vigilancia»
uv run python scripts/actualizar_imerg.py --historico 2011-01-01 --solo-diario --hilos 5
uv run python scripts/entrenar_pronostico.py

# Todo lo anterior (INAMHI, INOCAR, SEGURA EP, importación, IMERG, sitio) en un comando…
uv run python scripts/actualizar_todo.py
# …o programado en macOS a las 09:30, 14:30 y 19:30 (avisa solo si hay algo que revisar)
uv run python scripts/programar_actualizacion.py --instalar

# Sitio estático (una foto de los datos; ver «Uso diario»): solo registros revisados…
uv run python scripts/exportar_sitio.py
# …o borrador LOCAL con todo (marcado «no publicar»)
uv run python scripts/exportar_sitio.py --borrador
```

El boletín diario del INAMHI solo publica el último día: la actualización programada lo archiva
varias veces al día para no perder días.

### Revisión humana con ayuda automática

Cada registro pasa por verificaciones automáticas (`inventario/revision.py`): por ejemplo, si
las coordenadas de la fuente coinciden entre sí, si el punto cae en la parroquia declarada, si la
fecha coincide con los campos AÑO y MES y si queda algún dato personal en el texto. La sección
«Revisar pendientes» de la herramienta muestra dos listas:

1. **Bloque verificado**: registros que pasaron todas las verificaciones. Se revisan en el mapa y
   con una muestra al azar, y se aprueban con un clic. Quedan marcados como
   `metodo_revision = lote_tras_verificacion_automatica`.
2. **Casos uno a uno**: registros con alguna duda, con el motivo, las ubicaciones posibles en el
   mapa y una sugerencia preseleccionada cuando la evidencia es clara. Se elige **Aprobar**,
   **Descartar** (con motivo) o **Saltar**.

La herramienta nunca aprueba sola. Una reimportación conserva lo revisado, salvo que la fuente
cambie.

La lluvia de los boletines del INAMHI pasa por controles parecidos: valores imposibles o
excepcionales, estaciones nuevas y boletines incompletos. Solo se usan los valores que pasan los
controles o que una persona aprueba.

Lluvia satelital IMERG: ver [`nasa_earthdata.md`](documentacion/nasa_earthdata.md).

### Plan de vigilancia (experimental, interno)

`uv run python scripts/contrastar_mapas_oficiales.py` compara los reportes con el mapa de
vulnerabilidad de SEGURA EP tal como estaba en el año de corte. Los resultados se ven en la
sección «Lo que el mapa estático no marca» de la herramienta.

El plan de vigilancia está en dos lugares:
- **Sitio, página «Recomendaciones (experimental)»** (`sitio/plan.html`): el flujo completo en
  el navegador, marcado como **FASE EXPERIMENTAL**. Cada borrador lleva el sello «RECOMENDACIÓN
  EXPERIMENTAL». El borrador del modelo solo aparece si quien abre la página tiene Qwen en su
  propio equipo (la página solo acepta `127.0.0.1` o `localhost`). Las evaluaciones quedan en
  el navegador y se descargan como JSON; `uv run python scripts/importar_evaluaciones_sitio.py
  archivo.json` las incorpora al registro interno, que el ciclo semanal resume.
- **Herramienta interna** (`uv run python scripts/iniciar_captura.py` → «Plan de vigilancia
  (experimental)»): el mismo flujo, con el registro local y los ejemplos corregidos.

El catálogo de acciones aún no lo valida SEGURA EP: las recomendaciones son borradores para
evaluar el método, no instrucciones. En la versión pública, la lista de zonas usa solo
registros publicables; con menos de 5 zonas, usa zonas ficticias marcadas como DEMOSTRACIÓN CON
DATOS FICTICIOS.

La sección «Plan de vigilancia» combina el pronóstico oficial de lluvia (transcrito, con enlace)
y la tabla de mareas con el modelo validado. Devuelve una lista de zonas con su frecuencia
observada y dos borradores de plan para comparar a ciegas: uno por reglas y otro con el modelo
de lenguaje local. La persona elige, corrige y, después del evento, registra qué sirvió. Detalle
en [`plan_vigilancia.md`](documentacion/plan_vigilancia.md).

**Ciclo semanal.** Cada evaluación actualiza en el acto los pesos de las acciones y los ejemplos
que ve el modelo. Una vez por semana, la actualización automática ejecuta
`scripts/ciclo_semanal_plan.py`:
- exporta los pares A/B a `datos/procesados/preferencias_plan.jsonl`;
- escribe un resumen en `datos/procesados/resumen_plan_semanal.json`;
- avisa si hay planes cuya fecha ya pasó sin que se registrara qué sirvió.

El modelo de lenguaje no se reentrena solo: el ajuste con esos pares se decide a mano, cuando haya
suficientes.

La extracción de lugares desde el texto pegado de un boletín puede usar un modelo de lenguaje
**local** (servidor compatible con OpenAI en `GR_LLM_URL`, por defecto `http://127.0.0.1:8080/v1`,
p. ej. `llama-server` con Qwen). Solo se aceptan lugares que aparecen literalmente en el texto. Si
el servidor no está disponible, se usa una regla simple (una línea = un lugar). El texto nunca
sale del equipo.

Sin `datos/referencia/toponimos.yaml`, la herramienta de captura arranca en modo
**DEMOSTRACIÓN CON DATOS FICTICIOS**, con lugares inventados y una base de datos aparte.

El inventario se guarda en `datos/procesados/inventario.duckdb` (no versionado). Exportación:

```python
from guayaquil_resiliente.inventario.almacenamiento import Almacen

with Almacen() as a:
    a.exportar_csv("datos/procesados/inventario.csv")  # solo registros publicables
    a.exportar_geoparquet("datos/procesados/inventario.parquet")
```

## Funcionalidades

**Mapa público de anegaciones** (sitio estático, sin servidor; funciona en teléfonos)
- Mapa de los lugares con reportes de anegación, con el tamaño según los días con reportes y un
  anillo que muestra la precisión de la ubicación.
- Ficha de cada punto: fecha, institución que informa, enlace a la fuente, lluvia del día y
  pleamar más cercana.
- Vista por evento: lugares reportados ese día, curva de marea y lluvia.
- Calendario de pleamares altas de las próximas semanas (INOCAR, Guayaquil-Río).
- Descarga del inventario publicable en CSV y GeoJSON.
- Solo publica registros revisados por una persona y de fuentes que permiten redistribuirlos.

**Recomendaciones experimentales** (página del sitio y herramienta interna)
- Ordena las zonas de 1 km a partir de la lluvia pronosticada y la pleamar, con la evidencia
  «reportada en a de b días con condiciones similares», sin porcentajes.
- Genera dos borradores de acciones, uno por reglas y otro con un modelo de lenguaje local
  (Qwen), que se comparan a ciegas. Solo admiten acciones de un catálogo cerrado; un filtro quita
  alertas, rutas y términos como «evacuar».
- La persona elige un borrador, lo califica, lo corrige y, después del evento, registra qué sirvió.
- El sistema aprende de esas evaluaciones: valoración de cada acción, ejemplos aprobados y pares
  de preferencia para ajustar Qwen (el ajuste se hace a mano).

**Inventario de anegaciones con revisión humana** (herramienta interna, Streamlit)
- Reúne eventos de 2011 a 2026: 491 de la capa pública de SEGURA EP y notas de prensa que citan a
  instituciones.
- Transcribe boletines oficiales con hora de corte, institución y enlace.
- Ubica cada lugar mencionado («Calle J y Calle 40», «Mucho Lote 1», «Av. del Bombero») con un
  diccionario de topónimos municipales y de OpenStreetMap, y declara su precisión en metros.
- Verifica cada registro automáticamente y solo pide decisión en los dudosos: aprobación en
  bloque, revisión uno a uno o por lugar.

**Lluvia y marea de cada evento**
- Mareas predichas del INOCAR desde 2011.
- Lluvia diaria por satélite (NASA IMERG) desde 2011, boletines del INAMHI y serie mensual
  histórica.
- Actualización automática tres veces al día, con aviso cuando hay algo que revisar.

**Análisis y validación**
- Modelo experimental (regresión logística) con validación temporal y comparación con líneas
  base simples; los resultados negativos también se publican
  ([`validacion_pronostico.md`](documentacion/validacion_pronostico.md)).
- Contraste con el mapa oficial de vulnerabilidad: lugares con reportes que el mapa no marcaba
  ([`contraste_mapas_oficiales.md`](documentacion/contraste_mapas_oficiales.md)).

**Instalación**
- Paquetes de doble clic para Windows 10/11, macOS y Linux; sitio portátil que se abre sin
  instalar nada; Docker.

**Pendiente**
- Lluvia por hora de los pluviómetros del INAMHI y de SEGURA EP (solicitud formal). Sin ella no
  se puede medir si la coincidencia de la lluvia con la pleamar anega más.
- Autorización de SEGURA EP para publicar sus registros: hoy el sitio público solo muestra las
  notas de prensa.
- Probar Windows en un equipo real y Docker.
- Publicar el sitio en GitHub Pages: el script está listo, pero falta hacer público el
  repositorio.

Documentación: [`metodologia.md`](documentacion/metodologia.md),
[`sesgos_y_limitaciones.md`](documentacion/sesgos_y_limitaciones.md),
[`privacidad.md`](documentacion/privacidad.md).

## Avisos

- Una predicción de que un punto es crítico no representa una probabilidad calibrada.
- Un punto etiquetado como «No reportado» no significa «no esté anegado».
- El sistema no sustituye a las autoridades. En emergencias: **911**.

## Revisión de fuentes

Catálogo revisado el 20 de diciembre de 2026 (`datos/catalogo_fuentes.yaml`). Las condiciones de
acceso y licencia pueden cambiar.

## Nombre del proyecto

*Inti* es el nombre de la Divinidad del Sol venerado en la tradición andina. El proyecto usa este nombre a su homenaje.