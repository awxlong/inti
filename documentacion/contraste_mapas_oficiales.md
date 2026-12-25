# Lo que el mapa estático no marca

Generado por `scripts/contrastar_mapas_oficiales.py` el 2026-12-25. **Estimación experimental
del proyecto: no es un pronóstico oficial ni una alerta.**

## Pregunta

¿Hay lugares con anegación reportada que **ninguna** capa pública de vulnerabilidad de SEGURA EP
marcaba? ¿Los habría puesto el pronóstico del proyecto en su lista **antes** de que el mapa los
incorporara?

- Marcas oficiales (capas públicas del visor de SEGURA EP, descargadas hoy): vias_inundables (3276), senaletica_amenaza_inundacion (44), sitios_vulnerables_marea_alta (38), puntos_vulnerables_basura_2025 (101).
- **Mapa a la fecha de corte**: se comparan las predicciones de 2024 en adelante con el mapa
  como estaba al final de 2023. Las vías inundables traen su año; la capa de basura es de 2025;
  la señalética y los sitios de marea alta no declaran fecha y se suponen ya existentes (supuesto
  prudente: hace más difícil que un lugar quede fuera del mapa).
- Un registro queda «fuera del mapa» si la marca más cercana está a más de su precisión +
  500 m (700 m con la precisión típica de 200 m). Solo se comparan zonas de 1 km dentro
  del área que cubre hoy el mapa (envolvente convexa de sus marcas): fuera de ella, como en las
  parroquias rurales, el mapa no dice nada.

## Resultado

- Con el mapa de 2023: 54 de 138 zonas con
  reportes quedaban fuera de todas las marcas (17 con 3 o más
  días con reportes). **19 de ellas fueron incorporadas después**
  al mapa de vías inundables. Con el mapa vigente quedan fuera 35.
- Validación temporal: modelo ajustado con días hasta el 2023-12-31; cada día, lista de
  10 zonas entre 132. De 141 zona-días reportados
  después del corte, **43 estaban en la lista**, y **30
  de esos estaban en zonas que el mapa de 2023 no marcaba**.
- Referencia: 73 de los 141 zona-días reportados
  después del corte estaban fuera del mapa de 2023. La lista encontró
  **30 de 73 (IC 0.31–0.53)** de los reportes fuera del mapa y
  13 de 68 (IC 0.12–0.30) de los reportes dentro del mapa (intervalos de Wilson 95 %).
  Es decir, el registro fechado aporta más justo donde el mapa estático no llega.

| zona (topónimo más frecuente) | primer reporte | marca más cercana en 2023 | añadida al mapa | días reportados tras el corte | días en la lista | mejor puesto |
|---|---|---|---|---|---|---|
| CHONGON SECTOR COLIBRI 2 | 2022-01-12 | 15.542 m | 2024 | 12 | 10 | 1 |
| MONTE SINAÍ, COOP. ESFUERZO PROPIO | 2015-04-02 | 1.148 m | 2024 | 10 | 10 | 2 |
| CHONGÓN, SECTOR ELOY ALFARO | 2020-02-24 | 13.212 m | no (sigue fuera) | 7 | 5 | 4 |
| CIUDAD DE DIOS (ESCUELA BERNARDITA CORREA DELGADO) | 2016-01-25 | 1.245 m | no (sigue fuera) | 7 | 3 | 7 |
| CERRO PORTEÑO | 2014-05-07 | 767 m | no (sigue fuera) | 5 | 2 | 10 |

## Cómo leerlo (y cómo no)

- **No significa que SEGURA EP desconozca esos lugares.** Los reportes provienen de su propia capa
  de eventos (SNGR / Sala Situacional GGRR), y que el mapa los incorpore después muestra que
  SEGURA EP actualiza su mapa con esos reportes. Lo que aporta el proyecto es unir el registro
  fechado con la lista de vigilancia de forma sistemática y verificable, sin esperar a la
  actualización del mapa.
- Solo se conoce el **año** en que se añadió cada tramo, no el mes: un caso puede haberse
  incorporado al mapa antes o después de algunos de los reportes de ese mismo año.
- Lo que pone esas zonas en la lista es sobre todo su **historial fechado**; la lluvia decide
  más bien *qué días* vigilar (ver `validacion_pronostico.md`).
- Están en la periferia oeste y noroeste (Chongón, Monte Sinaí, Ciudad de Dios), donde CLAUDE.md
  §6.3 ya advierte que puede haber subregistro. Allí faltan reportes, no anegaciones.
- No se compara con Amaru ni con Google Flood Hub: no hay archivo público de lo que mostraron en
  cada fecha. Flood Hub pronostica crecidas de ríos, no anegación calle por calle.
- Los registros aún no han sido revisados por una persona. Antes de citar un caso, revíselo en la
  herramienta interna.
