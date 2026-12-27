# Plan de vigilancia con revisión humana (experimental, uso interno)

Sección «Plan de vigilancia (experimental)» de la herramienta (`scripts/iniciar_captura.py`).

## Qué hace

1. **Lista de zonas.** La persona transcribe la lluvia pronosticada por el INAMHI, con el enlace al
   boletín oficial. La pleamar se completa sola con la tabla del INOCAR.
   `analisis/pronostico.py` ordena las zonas de 1 km según el modelo validado
   ([`validacion_pronostico.md`](validacion_pronostico.md)) y muestra, para cada una, la
   frecuencia observada «a de b días con lluvia ≥ X mm y pleamar ≥ Y m» con su intervalo de
   Wilson. No se muestran probabilidades.
2. **Dos borradores a ciegas.** Uno sale de reglas: el catálogo
   `datos/referencia/acciones_vigilancia.yaml` más las condiciones del día. El otro lo redacta el
   modelo de lenguaje **local** (Qwen en `llama-server`; nada sale del equipo). El orden se baraja.
   El modelo solo puede elegir acciones del catálogo y zonas de la lista; un filtro elimina, y
   muestra, cualquier acción o zona inventada y cualquier mención de evacuar, alertas, zonas
   seguras, rutas, transitabilidad, porcentajes o «se inundará».
3. **Evaluación.** La persona elige A, B, empate o «ambos malos», puntúa del 1 al 5 cuatro
   criterios (útil, basado en evidencia, respeta límites, claro) y puede escribir la versión
   corregida.
4. **Después del evento.** Para cada acción del plan elegido registra si se hizo y si sirvió, y qué
   zonas se anegaron según una fuente; esos reportes también se registran en el inventario.

## Cómo aprende (y cómo no)

- **Pesos por acción.** Cada acción tiene una media Beta(1 + éxitos, 1 + fracasos). Suma un éxito
  cuando «sirvió» tras el evento y medio cuando está en el borrador preferido. Suma un fracaso
  cuando «no sirvió» y medio cuando aparece solo en el rechazado. Los pesos reordenan el catálogo
  en los dos borradores y se muestran al modelo como «valoración previa».
- **Ejemplos.** Las versiones corregidas o elegidas con «útil» ≥ 4 entran como ejemplos en la
  instrucción del modelo.
- **Pares de preferencia.** «Exportar pares de preferencia» escribe
  `datos/procesados/preferencias_plan.jsonl` con `prompt`, `chosen` y `rejected`, el formato
  habitual para ajustar un modelo con DPO. El ajuste (p. ej., LoRA con `mlx-lm` en el Mac) **no
  se hace automáticamente**. Conviene esperar a tener al menos unos cientos de pares de varias
  personas revisoras y evaluarlo con pares reservados antes de usarlo.

- **Ciclo semanal.** `scripts/ciclo_semanal_plan.py`, dentro de la actualización automática,
  exporta los pares, escribe `datos/procesados/resumen_plan_semanal.json` (comparaciones de la
  semana, acciones mejor y peor valoradas) y hace que la notificación avise de los planes cuya
  fecha pasó sin resultado registrado.

Con pocas personas evaluando, el aprendizaje es lento: tras una temporada de lluvias habrá
decenas de evaluaciones, no miles. Lo que más enseña es el registro posterior al evento.

## Límites

- El catálogo es una **propuesta del proyecto**, no un protocolo oficial. Debe revisarlo SEGURA EP
  o la SNGR antes de cualquier uso operativo.
- Es de uso interno y no se publica en el sitio. No es una alerta ni sustituye al 911.
- La lista de zonas hereda los sesgos del inventario: las zonas con menos cobertura de reportes
  quedan abajo (ver [`sesgos_y_limitaciones.md`](sesgos_y_limitaciones.md)).
