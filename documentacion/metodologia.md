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

## Pendiente

Revisión humana del inventario importado, lluvia por evento (INAMHI horaria o IMERG), umbrales y
validación temporal (Fases 2–3). Ver CLAUDE.md §6.
