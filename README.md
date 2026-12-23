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

No compite con Amaru ni con Flood Hub, que avisan al público. Este proyecto ofrece evidencia y una
herramienta interna para quien decide dónde inspeccionar. Sus datos abiertos también podrían
alimentar esas aplicaciones.

## Demostración

![Demostración: mapa de anegaciones, vista por evento con la marea del día, revisión humana asistida y plan de vigilancia con borradores comparados a ciegas](documentacion/demo/demo.gif)

Video en mejor calidad (88 s): [`documentacion/demo/demo.mp4`](documentacion/demo/demo.mp4).
Muestra el sitio estático, la revisión asistida de los 522 registros y el plan de vigilancia
experimental, con dos borradores comparados a ciegas: uno por reglas y otro de Qwen ejecutado
**en el propio equipo**. Los datos son públicos (capa de eventos de SEGURA EP, mareas del INOCAR,
NASA IMERG) y el sitio está en modo borrador local, porque los registros siguen en revisión
humana. El pronóstico de 45 mm es un ejemplo, no un pronóstico real.

## Instalación y uso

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

# Sitio estático: solo registros revisados…
uv run python scripts/exportar_sitio.py
# …o borrador LOCAL con todo (marcado «no publicar»)
uv run python scripts/exportar_sitio.py --borrador
open sitio/index.html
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
| Windows 10/11 y Docker | ✅ Windows sin probar en un equipo real; Docker sin probar (no instalado aquí) |
| Verificación automática + revisión en bloque / uno a uno | ✅ |
| Actualización programada (launchd) con avisos | ✅ |
| Extracción de lugares con modelo local (Qwen vía llama-server) | ✅ opcional |
| Puntos críticos (agrupación a 250 m) | ✅ |
| Sitio estático v0.1 (modo borrador) | ✅ falta revisión humana del inventario |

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
