# Guayaquil Resiliente

Proyecto cívico de código abierto que construye un **inventario abierto y fechado de anegaciones
urbanas en Guayaquil**, lo une con la **lluvia** (INAMHI, pluviómetros municipales, NASA IMERG) y la
**marea** (INOCAR, estación Guayaquil-Río) de cada evento, y estima **con qué condiciones se anega
cada punto crítico**. El objetivo es convertir el pronóstico oficial de lluvia y la tabla de mareas
en una lista de puntos a vigilar, con evidencia histórica verificable.

**Idioma del proyecto: español.** Lee primero [`CLAUDE.md`](CLAUDE.md).

## Qué aporta frente a lo que ya existe

SEGURA EP, el IGM y varias universidades ya publican mapas de zonas inundables. Lo que falta es un
registro abierto de *cuándo* se anegó *cada* punto y bajo qué lluvia y marea. Ese registro es la base
para estudiar umbrales y validar cualquier modelo.

## Instalación y uso

Requisitos: macOS/Linux, [`uv`](https://docs.astral.sh/uv/) (en macOS: `brew install uv`). `uv`
descarga Python 3.12 si hace falta.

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

# Herramienta interna de captura y revisión (se abre en el navegador)
uv run python scripts/iniciar_captura.py

# Sitio estático: solo registros revisados…
uv run python scripts/exportar_sitio.py
# …o borrador LOCAL con todo (marcado «no publicar»)
uv run python scripts/exportar_sitio.py --borrador
open sitio/index.html
```

El boletín diario del INAMHI solo publica el último día: conviene ejecutar
`actualizar_inamhi.py` a diario (p. ej., con `cron` o `launchd`) para no perder días.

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
| Lluvia horaria por evento (INAMHI / IMERG) | ⏳ solicitud formal / cuenta Earthdata |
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
