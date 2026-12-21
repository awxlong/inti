# Guayaquil Resiliente — instrucciones para Claude Code

> Versión 2 (20-dic-2026). Reorienta el borrador inicial: el aporte central ya no es un mapa
> estático de susceptibilidad (eso ya lo publican SEGURA EP, el IGM y trabajos académicos),
> sino un **inventario abierto y fechado de anegaciones reales** vinculado a **lluvia y marea**,
> del que se derivan **umbrales empíricos lluvia–marea por punto crítico**.

## 1. Misión

Construir una herramienta cívica, abierta y verificable que ayude a decidir **dónde inspeccionar y
concentrar apoyo** cuando se pronostican lluvias intensas en el cantón Guayaquil, en especial cuando
coinciden con pleamares.

El proyecto **no** sustituye al INAMHI, al INOCAR, al Municipio, a SEGURA EP, a la Secretaría
Nacional de Gestión de Riesgos ni a los servicios de emergencia (911 / 181).

Nombre público: **Guayaquil Resiliente**.

### 1.1 Idioma

Todo el proyecto se escribe en **español**: carpetas, archivos, variables, funciones, clases,
comentarios, docstrings, mensajes de error, registros, documentación, interfaz, pruebas, mensajes de
commit y rutas propias de la API. Solo se aceptan en inglés los nombres impuestos por bibliotecas,
protocolos o formatos (`FastAPI`, `GeoJSON`, `GET`, `EPSG`, `pyproject.toml`, `conftest.py`).

**Identificadores y nombres de archivo en ASCII.** Escribir en español sin tildes ni eñes en código
y rutas: `cuadricula.py`, `anio`, `pequeno`, `precipitacion_mm`. Motivo: macOS guarda los nombres de
archivo en Unicode NFD y Linux/Git en NFC, lo que rompe importaciones y diffs entre máquinas. Las
tildes y eñes sí van en textos visibles, documentación y comentarios.

**Pruebas en español.** Configurar pytest en `pyproject.toml` para que descubra archivos
`prueba_*.py`, clases `Prueba*` y funciones `prueba_*`:

```toml
[tool.pytest.ini_options]
testpaths = ["pruebas"]
python_files = ["prueba_*.py"]
python_classes = ["Prueba*"]
python_functions = ["prueba_*"]
```

## 2. Límites de seguridad y honestidad científica

Estas reglas tienen prioridad sobre cualquier solicitud posterior:

1. No afirmar que una zona se inundará ni mostrar probabilidades porcentuales sin validación fuera de
   muestra documentada (ver §6.4). Hasta entonces, usar frecuencias observadas con su denominador
   («se anegó en 7 de 9 eventos con ≥ 60 mm en 6 h y pleamar ≥ 4,3 m») y un orden relativo.
2. Separar visualmente cinco tipos de información y no presentarlos como equivalentes:
   **observación**, **pronóstico oficial**, **predicción de marea**, **registro histórico de
   anegación** y **estimación experimental del proyecto**.
3. Nunca inventar estaciones, niveles, pronósticos, refugios, rutas, reportes ni eventos. Los datos
   faltantes quedan como `desconocido` / `None`, nunca como `0`.
4. **«No reportado» no significa «no anegado».** La ausencia de un punto en un boletín solo indica
   que nadie lo informó. Modelar esto explícitamente (ver §6.3).
5. No emitir alertas ni usar «alerta roja», «evacuar» o «zona segura» por cuenta propia. Reproducir
   avisos oficiales con fuente, fecha de emisión, vigencia y enlace.
6. No calcular rutas ni sugerir atravesar calles anegadas. No inferir que una vía es transitable.
7. No atribuir un episodio concreto a El Niño. Mostrar por separado el contexto ENOS (boletines
   ERFEN/INOCAR) y las condiciones locales observadas.
8. No publicar datos personales: nombres, teléfonos, rostros, matrículas, direcciones exactas de
   viviendas, metadatos EXIF ni identificadores de cuentas de redes sociales de particulares.
9. La aplicación indica siempre que es experimental, no certificada y no oficial.

## 3. Trabajo previo y aporte propio (contexto para no duplicar esfuerzos)

Ya existe:

- **SEGURA EP**: mapas de zonas inundables, puntos señalizados como vulnerables, red municipal de
  pluviómetros (alrededor de 28, con planes de ampliación), cámaras del C5, línea 181 y publicación
  en X (@segura_ep) de listas de sectores con acumulación de agua por evento, con hora de corte.
- **IGM / academia**: mapas de amenaza de inundación a escala 1:5.000 (Guayaquil, Esmeraldas,
  Chone); tesis de ESPOL con Random Forest para daños por inundación por sector; modelos SWMM de
  drenaje (parroquia Febres Cordero); modelos hidrodinámicos del Estero Salado; estudio de TU Delft
  sobre almacenamiento pluvial y cierre de ramales; propuesta de alerta temprana para Monte Sinaí
  con umbral empírico de lluvia.
- **Prefectura del Guayas**: sistema de alerta temprana provincial con la Universidad de Illinois y
  la UCSG (anunciado en 2026).
- **Aplicaciones**: Google Flood Hub y Amaru (lluvia, radar y ríos; no anegación calle por calle).
- **Software abierto de reportes ciudadanos**: CogniCity (PetaBencana, Indonesia).

**Brecha que cubre este proyecto:** no hay un conjunto de datos **abierto, georreferenciado y
fechado** de anegaciones urbanas en Guayaquil unido a la lluvia y a la marea de cada evento. Con él
se puede responder, por punto crítico: *¿con cuánta lluvia y con qué marea se anega?* Eso permite
convertir un pronóstico oficial de lluvia más la tabla de mareas en una **lista priorizada de puntos
a vigilar en las próximas 48 h**, con evidencia histórica verificable.

## 4. Fases

### Fase 0 — Inventario de anegaciones (prioridad máxima; la temporada está en curso)

El Niño 2026–2027 está activo y el ERFEN prevé una posible intensificación de lluvias en febrero y
marzo de 2027. Cada evento que no se registra ahora se pierde.

- Esquema de datos `evento_anegacion` (ver §7.2) en DuckDB/GeoParquet.
- Herramienta local de captura manual (formulario Streamlit) para transcribir boletines oficiales.
- Fuentes permitidas para el inventario, en orden de preferencia:
  1. Registros entregados formalmente por SEGURA EP / Municipio / Interagua / EMAPAG (solicitud
     LOTAIP, ver `documentacion/solicitud_datos_segura_ep.md`).
  2. Boletines oficiales públicos (SEGURA EP, ATM, ECU 911) transcritos manualmente con enlace.
  3. Notas de prensa que citen a esas instituciones.
- De cada boletín o nota se guardan **solo hechos**: lugar mencionado, hora de corte, institución
  que informa, URL y fecha de consulta. **No copiar textos, fotos ni videos** de medios o redes.
- **No hacer scraping de X/Twitter** ni de sitios que lo prohíban. No automatizar descargas desde
  visores web sin autorización.
- Geocodificador de topónimos guayaquileños (§6.1) con nivel de precisión explícito.
- Retrocaptura: eventos desde 2023 hasta hoy, priorizando sep-dic 2026.

### Fase 1 — Capas base de contexto

- Conector ArcGIS REST de solo lectura al geoportal municipal (§5.1) con paginación.
- Capas: escorrentías (8), predios en riesgo (46), tuberías de aguas lluvias (48), ríos y esteros
  (55), estructura fluvial (14), vías primarias/secundarias (20, 21), y para geocodificar: sectores
  de nomenclatura (4), cooperativas y urbanizaciones (5), manzanas (7), parroquias urbanas (9).
- Guardar originales con procedencia; reproyectar; validar geometrías.

### Fase 2 — Lluvia y marea por evento

- Marea: altura y hora de pleamar/bajamar en la estación **Guayaquil-Río** del INOCAR para cada
  evento (tablas oficiales; serie observada si se obtiene). Registrar datum.
- Lluvia: estaciones INAMHI y pluviómetros municipales cuando se obtengan (prioridad); NASA GPM
  IMERG como respaldo de contexto (≈10 km; nunca como dato por calle).
- Variables por evento: acumulados 1, 3, 6, 24 h; intensidad máxima; antecedente 72 h; desfase entre
  el pico de lluvia y la pleamar; altura de pleamar; fase de aguaje/quiebra.

### Fase 3 — Umbrales empíricos por punto crítico

- Para cada punto con suficientes eventos: tabla de contingencia lluvia × marea, curvas de umbral y
  frecuencias con intervalos de confianza (Wilson / beta-binomial).
- Modelo de referencia: regresión logística jerárquica (puntos agrupados por sector) o umbrales
  simples. Árboles de gradiente solo como comparación. Sin redes neuronales.
- Validación temporal estricta (§6.4).

### Fase 4 — Publicación y «ventanas de vigilancia»

- Sitio estático (GeoJSON + MapLibre GL o Leaflet) en GitHub Pages, que aguanta picos de tráfico en
  plena emergencia mejor que un servidor Streamlit.
- Calendario de pleamares altas (≥ umbral configurable) cruzado con el pronóstico oficial de lluvia
  del INAMHI: «ventanas» en las que la evidencia histórica sugiere vigilar ciertos puntos.
- Descarga del inventario (CSV/GeoJSON) bajo licencia abierta, si las fuentes lo permiten.

### Fuera de alcance por ahora

- Reportes ciudadanos abiertos al público: requieren moderación 24/7, protocolos con SEGURA EP y
  gestión de abuso. Si se hace en el futuro, evaluar adaptar CogniCity antes que escribir uno nuevo.
- Despacho de brigadas, rutas, alertas automáticas públicas.
- Modelos hidrodinámicos (SWMM, LISFLOOD-FP) salvo colaboración con quien tenga la red de drenaje.

## 5. Fuentes de datos

Mantener `datos/catalogo_fuentes.yaml`: institución, título, URL, fecha de consulta, actualización,
cobertura, resolución espacial y temporal, formato, licencia, atribución, limitaciones, método de
acceso y estado de integración. **La licencia de los datos no se hereda de la licencia del código.**

### 5.1 Municipio de Guayaquil — Geoportal ArcGIS REST

- Servicio: `https://geoportalcat.guayaquil.gob.ec/arcgis/rest/services/Geoportal_Actualizado/GEOPORTAL_ACTUALIZADO/MapServer`
- Verificado el 20-dic-2026: referencia espacial **EPSG:32717**, `maxRecordCount` **1000**, campo
  `copyrightText` vacío (licencia no declarada → no redistribuir derivados sin autorización).
- Capas útiles: ver Fase 1. Comprobar `?f=pjson` de cada capa antes de descargar; paginar con
  `resultOffset`/`resultRecordCount`; pedir `outSR=32717` y `f=geojson` o `f=json`.
- Capa de afectaciones: `.../Proyectos_Especificos/Afectaciones_Guayaquil/MapServer/2` (verificar).
- Visores de SEGURA EP (ArcGIS Experience): solo consulta; pedir los archivos formalmente.

### 5.2 SEGURA EP — gestión de riesgos municipal

Socio más relevante del proyecto: tiene los pluviómetros urbanos, el registro de incidencias del C5
y la línea 181, y los mapas oficiales de zonas inundables. Pedir por LOTAIP (ver plantilla).

### 5.3 INAMHI — meteorología e hidrología

- Desde el 1-abr-2025 el INAMHI entrega su información hidrometeorológica **sin costo**, por correo
  a `datos@inamhi.gob.ec` o por WhatsApp (número publicado en `https://www.inamhi.gob.ec/info-liberada/`).
  No publica una licencia formal ni una API: pedir por escrito las condiciones de reutilización.
- Pronósticos WRF publicados como imágenes en `https://www.inamhi.gob.ec/modelos-numericos-para-prediccion/`:
  no tratarlos como datos estructurados ni extraer valores de imágenes.
- Mantener un adaptador CSV manual mientras no exista acceso automatizado autorizado.

### 5.4 INOCAR — mareas

- Estación de referencia: **Guayaquil-Río**. Productos: `https://www.inocar.mil.ec/web/index.php/productos`
- Registrar hora local, altura, datum vertical y estación. No mezclar datums.
- Las mareas astronómicas son predecibles con años de antelación: el calendario de pleamares es el
  insumo más fiable del proyecto. Si se obtiene la serie observada del mareógrafo, se puede calcular
  el residuo (observado − predicho), que capta efectos de El Niño y caudal del río.

### 5.5 NASA GPM IMERG

- `https://gpm.nasa.gov/data/imerg` — 0,1° (≈10 km), 30 min; Early ≈4 h de latencia, Late ≈12 h,
  Final ≈3,5 meses. Requiere cuenta NASA Earthdata (credenciales en `.env`, nunca en Git).
- Útil para eventos sin datos de estación y para contexto regional. Toda Guayaquil urbana cae en
  pocos píxeles: no desagregar.

### 5.6 Elevación

- **FABDEM** (Copernicus GLO-30 sin edificios ni vegetación, ≈30 m): mejor opción global para zonas
  urbanas, pero licencia **CC BY-NC-SA 4.0**: uso no comercial, atribución obligatoria y derivados
  bajo la misma licencia. No incluir en el repositorio; descargar con script.
- Copernicus DEM GLO-30: modelo de superficie (incluye edificios); usar solo como comparación.
- Advertencia: el error vertical de estos modelos en ciudad ronda 1 m o más, en una ciudad baja y con
  rangos de marea de varios metros. Útiles para variables relativas (depresiones, distancia vertical
  a cauces), **no** para cotas de inundación.
- Mapa de susceptibilidad del MAG 1:25.000 (`datosabiertos.gob.ec`): contexto regional; verificar
  licencia (se reporta CC no comercial).

### 5.7 OpenStreetMap

- Geofabrik Ecuador, licencia ODbL, atribución «© colaboradores de OpenStreetMap». Útil para
  geocodificar intersecciones («Calle J y Calle 40») y nombres de avenidas.

### 5.8 Sentinel-1 (opcional, retrospectivo)

- Copernicus Data Space. En zona urbana densa el SAR confunde agua con sombras y no detecta láminas
  someras de calle. Usar solo para eventos grandes en zonas periurbanas y validar con el inventario.

### 5.9 Contexto ENOS

- Boletines del Comité ERFEN e INOCAR; índices ONI/ICEN como variables de contexto estacional.

## 6. Criterio de modelado

### 6.1 Geocodificación de topónimos

- Diccionario versionado `datos/referencia/toponimos.yaml` construido desde capas 4, 5, 7 y 9 del
  geoportal y desde OSM. Incluir alias y abreviaturas («Mucho Lote 1», «Av. del Bombero»,
  «Sauces 6», «Coop.»).
- Tipos de ubicación: `interseccion`, `tramo_via`, `manzana`, `sector`, `parroquia`.
- Cada evento geocodificado guarda `precision_m` (p. ej., 50 m intersección, 300 m tramo, 1 000 m
  sector) y `metodo_geocodificacion`. Nunca aparentar más precisión de la real.
- La extracción de topónimos desde texto libre puede asistirse con un modelo de lenguaje local
  (opcional, §8.1), pero **toda geocodificación se revisa por una persona** antes de entrar al
  inventario.

### 6.2 Unidad de análisis

- **Punto crítico**: agrupación espacial de registros cercanos (DBSCAN con radio ≥ la precisión de
  los registros) más los puntos señalizados oficialmente cuando se obtengan.
- **Evento de lluvia**: período con lluvia separado por ≥ 6 h secas (configurable).

### 6.3 Sesgo de observación

- Los boletines priorizan avenidas visibles para cámaras y tránsito; los barrios periféricos del
  noroeste quedan subreportados aunque estén entre los más vulnerables. Documentarlo y mostrarlo.
- Tratar «no reportado» como dato censurado, no como negativo. Solo usar negativos explícitos cuando
  la fuente cubre sistemáticamente ese punto (p. ej., cámara del C5 activa).
- Comparar la cobertura de reportes por parroquia con población y con zonas inundables oficiales.

### 6.4 Validación

- División temporal: ajustar con eventos hasta una fecha de corte y evaluar con todos los eventos
  posteriores (p. ej., ajustar ≤ 30-nov-2026, evaluar dic-2026 a abr-2027). Nunca divisiones
  aleatorias de registros.
- Métricas: por evento, ¿qué fracción de puntos realmente reportados estaba en el top-k de la lista
  priorizada? (exhaustividad@k), precisión@k, Brier score y curva de calibración por punto.
- Comparar siempre contra líneas base simples: (a) frecuencia histórica del punto sin usar lluvia
  ni marea; (b) solo lluvia; (c) solo marea. Si el modelo no supera a (a), decirlo.
- Publicar resultados negativos y limitaciones.

## 7. Contratos de datos

### 7.1 Generales

- Zona horaria `America/Guayaquil` (UTC−5, sin horario de verano); marcas ISO 8601 con desfase.
- Unidades en el nombre: `precipitacion_mm`, `intensidad_mm_h`, `altura_marea_m`, `precision_m`.
- Análisis en EPSG:32717; publicación web en EPSG:4326. Reproyectar explícitamente y probar.
- Campos de procedencia en cada registro: `fuente`, `url_fuente`, `institucion_informante`,
  `fecha_observacion`, `fecha_ingesta`, `licencia`, `calidad`.
- Originales inmutables con hash SHA-256; derivados reproducibles por separado.
- Sin datos brutos pesados ni personales en Git.

### 7.2 Esquema `evento_anegacion`

| campo | tipo | notas |
|---|---|---|
| `id_registro` | texto (UUID) | |
| `fecha_hora_corte` | timestamp con zona | hora del boletín, no del inicio de la anegación |
| `toponimo_original` | texto | tal como lo escribe la fuente (hecho, no texto creativo) |
| `tipo_ubicacion` | enum | `interseccion`, `tramo_via`, `manzana`, `sector`, `parroquia` |
| `geometria` | punto/polígono, EPSG:32717 | |
| `precision_m` | entero | |
| `metodo_geocodificacion` | texto | `diccionario`, `osm`, `manual`, … |
| `institucion_informante` | texto | SEGURA EP, ATM, ECU 911, Interagua… |
| `url_fuente` | texto | |
| `fecha_consulta` | fecha | |
| `profundidad_cm` | entero o nulo | solo si la fuente la da |
| `causa_mencionada` | enum o nulo | `lluvia`, `marea`, `sumidero_obstruido`, `desbordamiento`, `desconocida` |
| `revisado_por_persona` | booleano | obligatorio `true` para publicar |
| `notas` | texto | sin datos personales |

## 8. Arquitectura técnica (macOS / Apple Silicon)

- Python 3.12, `uv`, `ruff`, `pytest`.
- `geopandas`, `shapely`, `pyproj`, `pandas`, `duckdb` (con extensión `spatial`), `pyarrow`.
- `xarray`, `rioxarray`, `rasterio` solo para IMERG y DEM.
- `requests` + `tenacity` para conectores con tiempo de espera y reintentos limitados.
- `statsmodels` y `scikit-learn` para Fase 3.
- `streamlit` para la herramienta interna de captura y revisión; sitio estático para publicar.
- `torch` y `mlx` **no** son dependencias del núcleo (grupo opcional `[ml]`).

### 8.1 Apple MPS / Metal: dónde sí y dónde no

- La canalización GIS, estadística y de datos es CPU y no gana nada con MPS. No forzarla.
- Usos opcionales justificables de la GPU del Mac:
  1. **Extracción de topónimos** de boletines con un modelo de lenguaje local pequeño (MLX o
     llama.cpp con Metal), para no enviar datos a terceros. Siempre con revisión humana y con
     pruebas sobre un conjunto anotado a mano.
  2. **Segmentación de agua en Sentinel-1** (p. ej., ajustar un modelo preentrenado con Sen1Floods11)
     para eventos periurbanos grandes, si la Fase 3 lo justifica.
- Detectar MPS en tiempo de ejecución y caer a CPU siempre. El proyecto debe funcionar sin GPU.

### 8.2 Estructura de carpetas

```text
.
├── CLAUDE.md
├── README.md
├── LICENSE
├── pyproject.toml
├── .env.example
├── datos/
│   ├── originales/            # ignorado por Git
│   ├── procesados/            # ignorado por Git
│   ├── referencia/
│   │   └── toponimos.yaml     # versionado, construido por script
│   └── catalogo_fuentes.yaml
├── documentacion/
│   ├── metodologia.md
│   ├── sesgos_y_limitaciones.md
│   ├── privacidad.md
│   ├── solicitud_datos_inamhi.md
│   └── solicitud_datos_segura_ep.md
├── src/
│   └── guayaquil_resiliente/
│       ├── __init__.py
│       ├── configuracion.py
│       ├── esquemas.py               # esquema evento_anegacion y validaciones
│       ├── ingesta/
│       │   ├── arcgis_rest.py
│       │   ├── municipio.py
│       │   ├── inamhi.py             # adaptador CSV manual
│       │   ├── inocar.py             # tablas de marea
│       │   ├── nasa_imerg.py
│       │   └── osm.py
│       ├── inventario/
│       │   ├── almacenamiento.py     # DuckDB / GeoParquet
│       │   ├── geocodificacion.py
│       │   └── deduplicacion.py
│       ├── geografia/
│       │   ├── reproyeccion.py
│       │   └── puntos_criticos.py
│       ├── analisis/
│       │   ├── eventos_lluvia.py
│       │   ├── variables_marea.py
│       │   ├── umbrales.py
│       │   └── validacion.py
│       └── aplicacion/
│           ├── captura.py            # Streamlit interno
│           └── exportar_sitio.py     # genera GeoJSON para el sitio estático
├── sitio/                            # HTML + MapLibre, sin servidor
├── pruebas/
│   ├── datos_ficticios/
│   ├── prueba_reproyeccion.py
│   ├── prueba_geocodificacion.py
│   ├── prueba_esquemas.py
│   └── prueba_umbrales.py
└── scripts/
    ├── descargar_capas_municipales.py
    ├── construir_toponimos.py
    └── iniciar_captura.py
```

## 9. Interfaz pública (Fase 4)

1. Mapa con capas activables: puntos críticos (tamaño = n.º de eventos), zonas inundables oficiales
   (si hay permiso), ríos y esteros, drenaje.
2. Ficha por punto: eventos registrados con fecha y fuente; condiciones de lluvia y marea de cada
   uno; frecuencia «X de Y» con intervalo; precisión de ubicación.
3. Panel «Próximas pleamares altas» (INOCAR) y enlace al pronóstico oficial del INAMHI.
4. Panel «Cobertura de los datos»: dónde faltan reportes.
5. Atribuciones y licencias de cada capa.
6. Aviso permanente: «Herramienta experimental de apoyo comunitario. No es una alerta oficial ni
   garantiza que una calle esté transitable. En emergencias llame al 911».
7. Accesible: no depender solo del color; texto alternativo; funciona en teléfonos de gama baja.

## 10. Calidad y pruebas

- Ejecutar pruebas antes de declarar una tarea terminada; no decir «funciona» sin evidencia.
- Probar: CRS, geometrías inválidas, duplicados, rangos imposibles, zonas horarias, nulos ≠ 0,
  observación ≠ pronóstico, «no reportado» ≠ «no anegado», textos visibles en español.
- Pruebas sin red: simular respuestas ArcGIS/INOCAR con archivos de `pruebas/datos_ficticios/`.
- Cada error corregido lleva su prueba.
- Si falta un dato o permiso, decir exactamente qué falta y ofrecer un modo
  **DEMOSTRACIÓN CON DATOS FICTICIOS** visualmente marcado. Nunca rellenar en silencio.

## 11. Privacidad, licencias y colaboración

- Código: MIT o Apache-2.0. Inventario propio: CC BY 4.0 o ODbL (si incorpora OSM), solo cuando las
  fuentes lo permitan.
- No subir a GitHub capas municipales, FABDEM ni datos de INAMHI/INOCAR sin autorización de
  redistribución: el repositorio contiene **scripts que descargan**, no los datos.
- Socios naturales: SEGURA EP, ESPOL (FICT, Ingeniería Oceanográfica), CIIFEN, INAMHI, INOCAR,
  UCSG, Universidad de Guayaquil, comités comunitarios de riesgo. Incluir un proceso para que personal
  técnico revise el método antes de cualquier uso operativo.

## 12. Forma de trabajar de Claude Code

1. Leer este archivo y `README.md`; revisar estructura y pruebas existentes.
2. Proponer cambios pequeños y verificables; no reescribir módulos no relacionados.
3. No descargar grandes volúmenes ni llamar servicios externos en pruebas unitarias.
4. Conectores con tiempo de espera, reintentos limitados, `User-Agent` identificable y mensajes de
   error en español.
5. Credenciales solo en variables de entorno; mantener `.env.example` sin secretos.
6. Actualizar documentación, catálogo y pruebas en cada cambio.
7. Resumir qué se ejecutó, qué pasó y qué queda pendiente.

## 13. Primera tarea recomendada

Implementar el esqueleto, la **Fase 0** mínima y el conector de la Fase 1:

1. Crear el proyecto con `uv`, `pyproject.toml` (con la configuración de pytest de §1.1), `ruff`,
   `LICENSE` y `.env.example`.
2. `esquemas.py`: esquema `evento_anegacion` con validación (zona horaria obligatoria, `precision_m`
   positiva, nulos explícitos, `revisado_por_persona`).
3. `inventario/almacenamiento.py`: guardar y leer registros en DuckDB y exportar a GeoParquet/CSV.
4. `ingesta/arcgis_rest.py`: cliente de solo lectura con lectura de metadatos, paginación
   (`maxRecordCount` = 1000) y guardado de originales con hash y procedencia.
5. `scripts/descargar_capas_municipales.py` para las capas 4, 5, 7, 8, 9, 14, 20, 21, 46, 48, 55.
6. `scripts/construir_toponimos.py`: diccionario inicial de topónimos desde las capas 4, 5 y 9.
7. `inventario/geocodificacion.py`: coincidencia exacta y difusa contra el diccionario, devolviendo
   geometría, `tipo_ubicacion` y `precision_m`; sin coincidencia → `desconocido`, nunca una
   ubicación inventada.
8. `aplicacion/captura.py`: formulario Streamlit para transcribir un boletín (hora de corte,
   institución, URL, lista de lugares), revisar la geocodificación en un mapa y guardar.
9. Pruebas con geometrías y topónimos ficticios.

No empezar por redes neuronales, alertas ni reportes ciudadanos.

## 14. Hito: prototipo público v0.1 (antes de contactar a SEGURA EP)

Objetivo: un sitio estático en GitHub Pages que funcione solo con datos públicos y que demuestre el
método con la temporada 2026–2027. Fecha meta: **mediados de enero de 2027**, antes del pico de
lluvias previsto para febrero y marzo.

### Contenido

1. **Mapa de anegaciones reportadas** (sep-2026 en adelante): un marcador por punto crítico, con su
   tamaño según el número de eventos y un anillo que muestre la precisión de la ubicación.
2. **Ficha por punto**: lista de eventos con fecha, hora de corte, institución informante y enlace a
   la fuente, más la lluvia del evento (estación INAMHI si ya llegó; si no, IMERG, marcada como
   «estimación satelital ≈10 km») y la pleamar más cercana (INOCAR, Guayaquil-Río).
3. **Vista por evento**: los puntos reportados ese día sobre el mapa, la lluvia acumulada y la curva
   de marea del día.
4. **Calendario de pleamares altas** de las próximas semanas, con enlace al pronóstico oficial del
   INAMHI. Sin combinarlo todavía con umbrales.
5. **Página «Datos y método»**: fuentes, licencias, sesgos (§6.3) y cómo contribuir.
6. **Descarga del inventario** en CSV y GeoJSON (licencia CC BY 4.0; solo hechos, sin textos
   copiados).

### Lo que v0.1 NO incluye

- Umbrales ni frecuencias por punto: se calculan en v0.2, cuando haya suficientes eventos (orientativo:
  ≥ 20 eventos de lluvia en el inventario y ≥ 5 por punto antes de mostrar una frecuencia).
- Capas municipales copiadas en el repositorio. Si se muestran, cargarlas en el navegador desde el
  servicio ArcGIS del Municipio (verificar CORS) con atribución, o dejarlas fuera.

### Criterios de aceptación

- `uv run pytest` pasa; el sitio se genera con un solo comando (`uv run python scripts/exportar_sitio.py`).
- Se abre sin servidor desde `sitio/index.html` y funciona en un teléfono.
- Todo registro publicado tiene `revisado_por_persona = true`, fuente y `precision_m`.
- El aviso de herramienta experimental y el 911 aparecen en todas las páginas.
- README con capturas de pantalla, instrucciones para reproducir e invitación a colaborar.
