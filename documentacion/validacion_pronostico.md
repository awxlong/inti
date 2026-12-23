# Validación del pronóstico experimental

Generado por `scripts/entrenar_pronostico.py` el 2026-12-23. **Estimación
experimental del proyecto: no es un pronóstico oficial ni una alerta.**

## Qué se evaluó

- Objetivo: que una zona de 1 km tenga **al menos un reporte** de anegación un día dado. No es la
  profundidad: las fuentes públicas casi nunca la dan. «No reportado» no significa «no anegado».
- Datos: inventario (todos los registros no descartados, revisados o no), sin fechas inciertas ni ubicaciones
  de más de 1 km; 132 zonas dentro de las celdas de lluvia descargadas.
- Días: 2011-01-04 00:00:00 a 2026-12-22 00:00:00, solo los que tienen lluvia IMERG del día y de los 3 días previos
  y pleamar del INOCAR.
- División temporal estricta: ajuste con los días hasta el **2023-12-31** (4745
  días, 175 zona-días reportados); evaluación con todos los posteriores
  (1087 días, 141 zona-días reportados en
  54 días).
- Modelo: regresión logística con historial causal de la zona, esfuerzo de reporte de la ciudad
  (días con reportes en los 365 días previos), lluvia del día, lluvia de los 3 días previos,
  pleamar máxima y su interacción con la lluvia.

## Resultados (período de evaluación)

| variante | AUC por día | exhaustividad@10 | precisión@10 | exhaustividad@20 | Spearman gravedad | Brier |
|---|---|---|---|---|---|---|
| (a) solo historial de la zona | 0.53 | 0.34 | 0.08 | 0.51 | -0.14 | 9.818e-04 |
| (b) solo lluvia | 0.89 | 0.25 | 0.05 | 0.40 | 0.36 | 9.794e-04 |
| (c) solo marea | 0.58 | 0.25 | 0.05 | 0.40 | 0.13 | 9.820e-04 |
| modelo completo | 0.89 | 0.34 | 0.08 | 0.51 | 0.36 | 9.777e-04 |

- **AUC por día**: si el modelo distingue los días con algún reporte de los días sin reportes
  (0,5 = azar).
- **exhaustividad@k**: en los días con reportes, fracción de las zonas reportadas que estaban
  entre las k primeras de la lista. **precisión@k**: fracción de las k primeras que fue reportada.
- **Spearman gravedad**: correlación entre el número esperado de zonas (suma de probabilidades)
  y el número de zonas reportadas, en los días con reportes. Es la aproximación a la «gravedad del
  evento» a escala ciudad.
- Brier de una tasa constante: 9.822e-04. Con tan pocos
  positivos (≈0,1 % de los zona-días), el Brier apenas distingue variantes; las otras métricas
  son más informativas.

**Conclusión:** Para distinguir qué días habrá reportes, la mejor variante es «solo_lluvia» (AUC por día 0.89; completo 0.89, solo historial 0.53, solo lluvia 0.89, solo marea 0.58). Para ordenar las zonas, el modelo completo NO supera a la frecuencia histórica (exhaustividad@10 0.34 frente a 0.34): dentro de un mismo día, la lista la decide el historial de cada zona, no la lluvia ni la marea (que son iguales para toda la ciudad en estos datos). El puntaje de Brier del modelo completo (9.777e-04) mejora el de una tasa constante (9.822e-04). Referencia: elegir 10 zonas al azar entre 132 daría una exhaustividad@10 de ≈0.08.

## ¿Importa la marea? (análisis por día, todo el período)

Regresión logística de «algún reporte en la ciudad ese día» (153 de
5832 días) con lluvia del día y previa, esfuerzo de reporte y pleamar máxima:

- Lluvia del día (log): coeficiente 0.93 (p = 9.59e-30).
- Pleamar: **+0.35 por metro** (IC 95 % -0.13 a
  +0.84; p = 0.15). El intervalo incluye el cero: con estos datos el efecto de la marea **no es concluyente**.

Pleamar alta = ≥ 4.36 m (percentil 75 de los días analizados).

| lluvia del día | pleamar | días con algún reporte | intervalo de Wilson 95 % |
|---|---|---|---|
| ≥ 10 mm | baja | 54 de 331 | 0.13–0.21 |
| ≥ 10 mm | alta | 31 de 200 | 0.11–0.21 |
| ≥ 20 mm | baja | 30 de 150 | 0.14–0.27 |
| ≥ 20 mm | alta | 23 de 106 | 0.15–0.30 |
| ≥ 40 mm | baja | 8 de 41 | 0.10–0.34 |
| ≥ 40 mm | alta | 12 de 35 | 0.21–0.51 |

Por qué puede no verse todavía: se usa la **pleamar máxima del día** y la lluvia del **día
completo**. El mecanismo físico, con las descargas sumergidas, depende de que el pico de lluvia
coincida con la pleamar en horas. Para medirlo hace falta lluvia **por hora**, de los
pluviómetros del INAMHI y de SEGURA EP o de IMERG por media hora, y las horas de corte de los
reportes. Eso es lo que se pide en las solicitudes de datos.


## Calibración del modelo completo

| tramo de probabilidad | zona-días | media estimada | frecuencia observada |
|---|---|---|---|
| 0–0.001 | 118812 | 0.0003 | 0.0003 |
| 0.001–0.005 | 19069 | 0.0023 | 0.0033 |
| 0.005–0.01 | 3897 | 0.0071 | 0.0067 |
| 0.01–0.05 | 1706 | 0.0146 | 0.0117 |

Las probabilidades no se muestran al público (CLAUDE.md §2.1). La interfaz interna usa el orden
relativo y la frecuencia observada «a de b días» con su intervalo de Wilson.

## Limitaciones

- La lluvia es la media de ≈15 celdas IMERG de ≈10 km: el mismo valor para toda la ciudad, así que
  dentro de un día no distingue barrios. Lo que ordena las zonas es su historial.
- El día de IMERG es UTC (19:00–19:00 hora local) y el de los reportes es local.
- El esfuerzo de reporte cambió mucho (muchos más registros desde 2023); la variable de esfuerzo
  lo atenúa pero no lo elimina.
- La marea es la predicción astronómica (sin el efecto de El Niño ni el caudal del río).
- Faltan los pluviómetros municipales y del INAMHI por hora: con ellos la lluvia sí variaría
  por zona. Es lo que se pide en las solicitudes de datos.
