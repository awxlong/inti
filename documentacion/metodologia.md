# Metodología (estado: Fase 0 y conector de Fase 1)

## Inventario de anegaciones

Cada registro `evento_anegacion` es **un lugar mencionado como anegado en una fuente, a una hora de
corte**. No es una medición: es la constancia de que una institución lo informó.

1. Se transcribe la fuente con `scripts/iniciar_captura.py`: fecha y hora de corte (hora local de
   Guayaquil, UTC−5), institución, tipo de fuente, URL y fecha de consulta.
2. Se pegan los lugares tal como los escribe la fuente, uno por línea (`toponimo_original`).
3. El geocodificador propone una ubicación; **una persona la revisa** y marca «Revisé esta
   ubicación». Sin esa marca el registro se guarda, pero no se publica.
4. Los registros de una misma fuente comparten `id_boletin`.

## Geocodificación

Diccionario `datos/referencia/toponimos.yaml`, generado por `scripts/construir_toponimos.py` desde
las capas 4 (sectores de nomenclatura), 5 (cooperativas y urbanizaciones), 9 (parroquias urbanas),
20 y 21 (vías primarias y secundarias) del geoportal municipal. Alias curados a mano en
`datos/referencia/alias_toponimos.yaml`.

- **Normalización**: minúsculas, sin tildes, abreviaturas expandidas («Av.», «Cdla.», «Coop.»),
  números escritos y romanos en cifras («Sauces VI» = «Sauces 6»), ordinales («4ta» = «4») y sin
  prefijos genéricos («Cooperativa», «Ciudadela», «Etapa», artículos).
- **Estados**: `exacto` (una sola coincidencia), `ambiguo` (varios lugares con el mismo nombre, p. ej.
  «Tarqui» parroquia y sector), `difuso` (coincidencia aproximada, umbral 88/100) y `desconocido`.
  Solo `exacto` se preselecciona en la interfaz; los demás exigen una decisión explícita.
- **Intersecciones** («Vía A y Vía B»): cruce de las líneas del diccionario, con tolerancia de 15 m
  para cruces en «T» mal digitalizados. Precisión fija de 50 m. Si los nombres solo coinciden en
  parte («Benjamín Rosales» → «Benjamín Rosales Aspiazu»), el resultado queda como `difuso`.
- **Precisión (`precision_m`)**: radio del círculo mínimo que contiene el polígono o la vía,
  redondeado hacia arriba a múltiplos de 50 m. Un sector puede tener ±2 000 m: el mapa lo muestra.
- Partes del mismo nombre a menos de 200 m se fusionan; homónimos más lejanos quedan separados.

## Puntos críticos

Registros con precisión ≤ 250 m se unen si están a ≤ 250 m (componentes conexas, equivalente a
DBSCAN con `min_samples = 1`). Los de menor precisión (sectores, parroquias) quedan como «áreas»
separadas. El número de eventos de un punto es el número de **días distintos** con reporte.

## Mareas

Serie de pleamares y bajamares predichas (INOCAR, Guayaquil-Río) desde 2023. Por día: pleamar
máxima y su hora, bajamar mínima, rango y fase lunar marcada por la fuente; `dias_desde_sicigia`
aproxima aguaje (0–2 días de luna nueva o llena). El calendario del sitio marca las pleamares
≥ percentil 90 de la serie; es un umbral descriptivo, no un umbral de anegación.

## Verificación automática antes de la revisión humana

`inventario/revision.py` (versión de reglas en `VERSION_REGLAS`) clasifica cada registro sin
revisar como **verificado** o **por revisar**. Nunca marca `revisado_por_persona`: eso solo lo
hace una persona en la herramienta.

**Capa de eventos de SEGURA EP:**

| Verificación | Criterio | Resultado |
|---|---|---|
| Geometría frente a LATITUD/LONGITUD | ≤ 200 m | pasa |
| | coordenada repetida con ≥ 2 direcciones distintas (genérica) | pasa; se usa la geometría |
| | 200 m – 1 km | pasa; la diferencia se suma a `precision_m` |
| | > 1 km | por revisar; se ofrecen ambas ubicaciones |
| Parroquia urbana declarada | el punto cae en otra parroquia urbana, o a > 5 km de la declarada | por revisar |
| Parroquia rural declarada | el punto cae en una parroquia urbana, o a > 40 km de la mediana de sus registros | por revisar |
| Fecha | no coincide con los campos AÑO o MES de la misma fila | por revisar |
| Coordenada repetida | la misma coordenada con ≥ 3 direcciones distintas | por revisar |
| Sector nombrado en la dirección (solo parroquias urbanas) | el diccionario lo ubica a > 3 km y ningún otro sector nombrado está cerca | por revisar |
| Privacidad | tratamientos personales («Sr.», «Familia Pérez»), números sueltos | por revisar |

Cuando las dos coordenadas de la fuente discrepan, se **sugiere** la que está al menos 1,5 km más
cerca de su parroquia (polígono urbano o mediana rural). Si ambas son compatibles, no hay
sugerencia.

**Reportes transcritos (prensa, boletines):** quedan verificados solo si el lugar coincide
exactamente con el diccionario (cruce, tramo «entre» o lugar con nombre), con precisión ≤ 300 m, y
si volver a geocodificar da el mismo resultado. Cuando el nombre coincide de forma aproximada y
hay un único cruce posible, ese cruce se sugiere. Si dos vías no se cruzan en el mapa, se propone
como candidato el punto donde más se acercan (hasta 800 m), con la separación sumada a la
precisión; solo se sugiere si están a ≤ 100 m.

**Aprobación en bloque.** Los registros verificados se aprueban con un clic, después de mirarlos
en el mapa y en una muestra al azar. Quedan marcados como
`metodo_revision = lote_tras_verificacion_automatica`, distinto de `individual`, para que
cualquier análisis pueda separarlos. `descartado` con `motivo_descarte` excluye un registro sin
borrarlo.

**Resultado con los datos públicos (22-dic-2026):** de 522 registros, 463 quedaron verificados y
59 por revisar (52 casos, porque los reportes de prensa del mismo lugar se agrupan). Entre los 59
hay 27 discrepancias de más de 1 km entre las dos coordenadas de la fuente (la mayoría en Chongón y
Monte Sinaí), 5 fechas que contradicen sus campos AÑO y MES, 1 registro sin parroquia, 1 sector
mal ubicado según el diccionario y 25 registros de prensa que el diccionario no resuelve con
certeza.

## Lluvia

- **Boletines del INAMHI** (24 h, 07:00–07:00): control automático en
  `analisis/control_lluvia.py`. Valores > 400 mm se marcan como imposibles y > 200 mm como
  excepcionales. También se marcan las estaciones que no habían aparecido antes y los boletines
  con menos de la mitad de las estaciones habituales. Solo se usan los valores que pasan el
  control o que una persona aprueba.
- **NASA GPM IMERG V07**: celdas de 0,1° sobre Guayaquil (lat −2,35 a −1,95; lon −80,05 a
  −79,85). Se usa el producto Final para eventos de más de 100 días y, si no, Late o Early. Los
  valores de relleno y los negativos quedan vacíos, y los acumulados incompletos no se calculan.
  Es contexto regional, no lluvia por calle.

## Pronóstico experimental de zonas reportadas

`analisis/pronostico.py`, entrenado con `scripts/entrenar_pronostico.py`; los resultados están en
[`validacion_pronostico.md`](validacion_pronostico.md).

- **Unidad:** celda de 1 km (EPSG:32717) con al menos un registro de precisión ≤ 1 km, dentro de
  las celdas IMERG descargadas.
- **Objetivo:** al menos un reporte de anegación en la zona ese día. No es la profundidad ni la
  gravedad, porque las fuentes no las dan. Como aproximación a la gravedad del evento se usa el
  número esperado de zonas reportadas en la ciudad.
- **Variables:** historial causal de la zona (días con reporte antes del día evaluado), esfuerzo de
  reporte de la ciudad (días con reportes en los 365 días previos), lluvia IMERG del día y de los 3
  días previos (log), pleamar máxima predicha y la interacción lluvia × pleamar.
- **Modelo:** regresión logística (CLAUDE.md §4 Fase 3: sin redes neuronales).
- **Validación:** ajuste con los días hasta una fecha de corte (por defecto 31-dic-2023) y
  evaluación con todos los días posteriores. Se compara con (a) solo el historial de la zona,
  (b) solo lluvia y (c) solo marea. Las métricas son AUC por día, exhaustividad@k y precisión@k,
  Brier, Spearman de la gravedad y calibración.
- **Presentación:** orden relativo y frecuencia observada «a de b días» con intervalo de Wilson.
  Las probabilidades no se muestran (§2.1).

## Contraste con los mapas oficiales de vulnerabilidad

`scripts/contrastar_mapas_oficiales.py` (`analisis/contraste_mapas.py`) responde si hay lugares
con reportes fechados que las capas públicas de SEGURA EP no marcan: vías inundables, señalética
de amenaza, sitios vulnerables por marea alta y puntos vulnerables por basura.

- **Mapa a la fecha de corte.** Las predicciones posteriores al corte se comparan con el mapa
  como estaba al final del año de corte:
  - las vías inundables traen su año (con varios años, se toma el primero);
  - la capa de basura es de 2025;
  - la señalética y los sitios de marea alta no tienen fecha y se suponen ya existentes. Es el
    supuesto prudente.
- **Fuera del mapa**: todos los registros de la zona de 1 km quedan a más de su precisión + 500 m
  de cualquier marca. Solo se juzgan zonas cuyo centro está dentro de la envolvente convexa de
  las marcas vigentes. Fuera de ella, por ejemplo en las parroquias rurales, el mapa no dice nada.
- **Validación**: se usa el mismo modelo completo y el mismo corte que en el pronóstico. La
  exhaustividad@10 se calcula por separado para los reportes fuera y dentro del mapa, con
  intervalos de Wilson.
- **Límites**:
  - los reportes vienen de la propia capa de eventos de SEGURA EP, así que el contraste mide que
    el mapa estático y el registro fechado no están unidos, no que SEGURA EP desconozca el lugar;
  - del mapa solo se conoce el año de cada tramo;
  - no hay archivo de lo que mostraron Amaru o Flood Hub, así que no se comparan.

## Pendiente

Revisión humana del inventario importado, lluvia por evento (INAMHI horaria o IMERG), umbrales y
validación temporal (Fases 2–3). Ver CLAUDE.md §6.
