# Inti

Proyecto cívico de código abierto que construye un **inventario abierto y fechado de anegaciones
urbanas en Guayaquil**, lo une con la **lluvia** (INAMHI, pluviómetros municipales, NASA IMERG) y la
**marea** (INOCAR, estación Guayaquil-Río) de cada evento, y estima **con qué condiciones se anega
cada punto crítico**. El objetivo es convertir el pronóstico oficial de lluvia y la tabla de mareas
en una lista de puntos a vigilar, con evidencia histórica verificable.

**Idioma del proyecto: español.** Lee primero [`CLAUDE.md`](CLAUDE.md).

## Qué aporta frente a lo que ya existe

| | Google Flood Hub | Amaru | Mapas de SEGURA EP / IGM | **Este proyecto** |
|---|---|---|---|---|
| Qué responde | ¿Crecerá un río en los próximos 7 días? | ¿Qué riesgo de clima hay en las próximas horas en mi ciudad? | ¿Qué zonas son susceptibles? | **¿Qué zonas se reportaron anegadas, con cuánta lluvia y con qué pleamar? ¿Dónde inspeccionar primero mañana?** |
| Escala | cuencas y ríos | ciudad | zonas (1:5 000) | zona de 1 km a intersección, con su precisión |
| Marea | no | lo menciona, sin modelo | no | **sí: tabla del INOCAR para cada evento** |
| Registro histórico abierto de eventos | no | no | no | **sí: 2011–2026, con fuente de cada registro** |
| Validación publicada contra líneas base | no aplica | no | no aplica | **sí, aunque el resultado sea negativo** |
| Para quién | público general | público general | planificación | **personal técnico y comités comunitarios** |

Guayaquil desagua por gravedad hacia el río Guayas y el Estero Salado. Con la marea alta, las
descargas quedan sumergidas y el agua de lluvia no sale. La misma lluvia puede no anegar con
bajamar y sí con pleamar. Como las mareas se predicen con años de antelación, saber con qué marea
se anegó cada zona permite pasar de «puede llover mañana» a «mañana entre las 14:00 y las 18:00,
inspeccionar primero estas zonas». El proyecto mide si eso se cumple con datos reales, y publica
el resultado aunque sea negativo
([`validacion_pronostico.md`](documentacion/validacion_pronostico.md)).

**Un caso que el mapa estático no marcaba.** Con el modelo ajustado solo con datos hasta 2023, la
evaluación se hizo con 2024–2026. Ese período tuvo 141 zona-días con reportes, y 73 cayeron en
zonas que ningún mapa público de vulnerabilidad de SEGURA EP marcaba en 2023. La lista diaria
de 10 zonas del modelo encontró **30 de esos 73** (IC 95 % 0,31–0,53), frente a 13 de los 68
reportes dentro del mapa (0,12–0,30). Por ejemplo, Chongón, sector Colibrí 2:
- primer reporte en enero de 2022;
- en el mapa de 2023, la marca oficial más cercana estaba a 15 km, y SEGURA EP añadió un tramo
  ahí en 2024;
- la lista lo puso entre las 10 primeras en 10 de sus 12 días con reportes, y primero en cinco.

Los reportes vienen de la propia capa de eventos de SEGURA EP, así que esto **no** muestra que
SEGURA EP lo ignorara. Muestra que unir el registro fechado con la lista señala dónde mirar sin
esperar a que se actualice el mapa. Del mapa solo se conoce el año de cada tramo, no el mes.
Detalle y límites en
[`contraste_mapas_oficiales.md`](documentacion/contraste_mapas_oficiales.md).

No compite con Amaru ni con Flood Hub, que avisan al público. Este proyecto ofrece evidencia y una
herramienta interna para quien decide dónde inspeccionar. Sus datos abiertos también podrían
alimentar esas aplicaciones.

## Demostración

![Demostración: mapa de anegaciones, vista por evento con la marea del día, revisión humana asistida, plan de vigilancia con borradores comparados a ciegas y lugares que el mapa estático no marcaba](documentacion/demo/demo.gif)

Video en mejor calidad (2 min 27 s): [`documentacion/demo/demo.mp4`](documentacion/demo/demo.mp4).
Muestra:
- el sitio estático;
- la revisión asistida de los 522 registros;
- el plan de vigilancia experimental, con dos borradores comparados a ciegas: uno por reglas y
  otro de Qwen ejecutado **en el propio equipo**;
- desde 1:20, **lo que el mapa estático no marcaba**: lugares con reportes que el mapa de
  vulnerabilidad de 2023 no marcaba y que el modelo, ajustado solo con datos hasta 2023, puso en
  su lista de 2024–2026. Los datos son públicos (capa de eventos de SEGURA EP, mareas del INOCAR,
NASA IMERG) y el sitio está en modo borrador local, porque los registros siguen en revisión
humana. El pronóstico de 45 mm es un ejemplo, no un pronóstico real.

## Instalación y uso

### Uso diario: tres piezas

| Pieza | Qué es | ¿En vivo? | Cómo se abre |
|---|---|---|---|
| **Sitio** (`sitio/index.html`) | Mapa público: anegaciones, vista por evento, pleamares | Es una **foto** de los datos. La actualización automática la rehace 3 veces al día; las capas de SEGURA EP se consultan en vivo desde el navegador | `open sitio/index.html` (sin servidor) |
| **Herramienta interna** (Streamlit) | Revisión de registros, captura, plan de vigilancia, contraste con el mapa oficial | Sí: lee y escribe la base local en cada clic | `uv run python scripts/iniciar_captura.py` → http://localhost:8501 |
| **Modelo de lenguaje local** (opcional) | Qwen en `llama-server`, para el borrador B del plan y la extracción de lugares | Sí, mientras el servidor esté abierto | ver abajo |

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

La sección «Plan de vigilancia» combina el pronóstico oficial de lluvia (transcrito, con enlace)
y la tabla de mareas con el modelo validado. Devuelve una lista de zonas con su frecuencia
observada y dos borradores de plan para comparar a ciegas: uno por reglas y otro con el modelo
de lenguaje local. La persona elige, corrige y, después del evento, registra qué sirvió. Detalle
en [`plan_vigilancia.md`](documentacion/plan_vigilancia.md).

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

## Estado

| Componente | Estado |
|---|---|
| Esquema `evento_anegacion` con validaciones | ✅ |
| Almacenamiento DuckDB + exportación CSV/GeoParquet | ✅ |
| Conector ArcGIS REST (paginación, hash, procedencia) | ✅ |
| Diccionario de topónimos: capas municipales + OSM + alias curados | ✅ |
| Geocodificador exacto/difuso/intersecciones/«entre» | ✅ |
| Herramienta de captura y revisión Streamlit | ✅ |
| Capas públicas SEGURA EP (491 eventos 2011–2026) | ✅ uso local, sin redistribuir |
| Mareas INOCAR 2023–2026 (predicción, con fase lunar) | ✅ |
| Lluvia: boletines INAMHI + serie mensual histórica | ✅ parcial |
| Lluvia diaria IMERG 2011–2026 y mareas INOCAR 2011–2026 | ✅ |
| Lluvia por hora (INAMHI / pluviómetros municipales) | ⏳ solicitud formal |
| Pronóstico experimental con validación temporal y líneas base | ✅ resultados en `validacion_pronostico.md` |
| Plan de vigilancia con LLM local y evaluación humana A/B | ✅ experimental, interno |
| Contraste con los mapas oficiales de vulnerabilidad (mapa a la fecha de corte) | ✅ `contraste_mapas_oficiales.md` |
| Windows 10/11 y Docker | ✅ Windows sin probar en un equipo real; Docker sin probar (no instalado aquí) |
| Verificación automática + revisión en bloque / uno a uno | ✅ |
| Actualización programada (launchd) con avisos | ✅ |
| Extracción de lugares con modelo local (Qwen vía llama-server) | ✅ opcional |
| Puntos críticos (agrupación a 250 m) | ✅ |
| Sitio estático v0.1 (modo borrador) | ✅ falta revisión humana del inventario |
| Publicación en GitHub Pages (solo revisados y redistribuibles) | ✅ script listo; sin publicar aún |

Documentación: [`metodologia.md`](documentacion/metodologia.md),
[`sesgos_y_limitaciones.md`](documentacion/sesgos_y_limitaciones.md),
[`privacidad.md`](documentacion/privacidad.md).

## Cómo colaborar

1. Envía las solicitudes de `documentacion/` al INAMHI y a SEGURA EP.
2. Transcribe boletines de anegación de esta temporada con la herramienta de captura.
3. Propón alias en `datos/referencia/alias_toponimos.yaml` para nombres populares de lugares.

## Principios

- Una frecuencia histórica no es una probabilidad calibrada.
- «No reportado» no significa «no anegado».
- Pronósticos, observaciones y mareas se muestran por separado.
- Cada dato indica su fuente, fecha, precisión y licencia.
- El sistema no sustituye a las autoridades. En emergencias: **911**.

## Revisión de fuentes

Catálogo revisado el 20 de diciembre de 2026 (`datos/catalogo_fuentes.yaml`). Las condiciones de
acceso y licencia pueden cambiar; verifícalas antes de publicar.
