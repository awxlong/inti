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

# Herramienta interna de captura de boletines (se abre en el navegador)
uv run python scripts/iniciar_captura.py
```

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
| Diccionario de topónimos desde capas municipales | ✅ (falta OSM y calles locales) |
| Geocodificador exacto/difuso/intersecciones | ✅ |
| Herramienta de captura Streamlit | ✅ |
| Mareas INOCAR, lluvia INAMHI/IMERG | ⏳ Fase 2 |
| Sitio estático v0.1 | ⏳ Fase 4 / hito §14 |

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
