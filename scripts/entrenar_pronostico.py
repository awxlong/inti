"""Entrena y valida el pronóstico experimental de zonas reportadas (CLAUDE.md §4 Fase 3, §6.4).

Uso:
    uv run python scripts/entrenar_pronostico.py                 # corte de validación 2023-12-31
    uv run python scripts/entrenar_pronostico.py --corte 2024-06-30

Ajusta con los días hasta el corte, evalúa con TODOS los días posteriores, compara con las líneas
base y escribe el informe en documentacion/validacion_pronostico.md (también si el resultado es
negativo). Después ajusta el modelo final con todos los días para la página «Plan de vigilancia».
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date

import pandas as pd

from guayaquil_resiliente.analisis import pronostico as pr
from guayaquil_resiliente.configuracion import RAIZ
from guayaquil_resiliente.ingesta import inocar, nasa_imerg
from guayaquil_resiliente.inventario.almacenamiento import Almacen

RUTA_INFORME = RAIZ / "documentacion" / "validacion_pronostico.md"


def _f(x, d=2):
    return "—" if x is None else f"{x:.{d}f}"


def seccion_marea(e: dict) -> str:
    filas = "\n".join(
        f"| ≥ {f['lluvia_min_mm']} mm | {'alta' if f['pleamar_alta'] else 'baja'} | "
        f"{f['a']} de {f['b']} | {_f(f['ic_inf'])}–{_f(f['ic_sup'])} |"
        for f in e["frecuencias"]
    )
    concluyente = e["ic95"][0] > 0 or e["ic95"][1] < 0
    veredicto = (
        "El efecto es distinto de cero."
        if concluyente
        else "El intervalo incluye el cero: con estos datos el efecto de la marea **no es "
        "concluyente**."
    )
    return f"""## ¿Importa la marea? (análisis por día, todo el período)

Regresión logística de «algún reporte en la ciudad ese día» ({e["dias_con_reporte"]} de
{e["dias"]} días) con lluvia del día y previa, esfuerzo de reporte y pleamar máxima:

- Lluvia del día (log): coeficiente {e["coef_log_lluvia"]:.2f} (p = {e["p_lluvia"]:.3g}).
- Pleamar: **{e["coef_pleamar_por_m"]:+.2f} por metro** (IC 95 % {e["ic95"][0]:+.2f} a
  {e["ic95"][1]:+.2f}; p = {e["p"]:.2f}). {veredicto}

Pleamar alta = ≥ {e["umbral_pleamar_alta_m"]:.2f} m (percentil 75 de los días analizados).

| lluvia del día | pleamar | días con algún reporte | intervalo de Wilson 95 % |
|---|---|---|---|
{filas}

Por qué puede no verse todavía: se usa la **pleamar máxima del día** y la lluvia del **día
completo**. El mecanismo físico, con las descargas sumergidas, depende de que el pico de lluvia
coincida con la pleamar en horas. Para medirlo hace falta lluvia **por hora**, de los
pluviómetros del INAMHI y de SEGURA EP o de IMERG por media hora, y las horas de corte de los
reportes. Eso es lo que se pide en las solicitudes de datos.
"""


def informe(r: dict, zonas: pd.DataFrame, rango: tuple, solo_revisados: bool) -> str:
    filas = []
    nombres = {"historial": "(a) solo historial de la zona", "solo_lluvia": "(b) solo lluvia",
               "solo_marea": "(c) solo marea", "completo": "modelo completo"}  # fmt: skip
    for k, v in r.get("variantes", {}).items():
        filas.append(
            f"| {nombres[k]} | {_f(v['auc_dia'])} | {_f(v['exhaustividad_10'])} | "
            f"{_f(v['precision_10'])} | {_f(v['exhaustividad_20'])} | "
            f"{_f(v['spearman_gravedad'])} | {v['brier']:.3e} |"
        )
    calib = "\n".join(
        f"| {c['tramo']} | {c['n']} | {c['media_estimada']:.4f} | {c['frecuencia_observada']:.4f} |"
        for c in r.get("calibracion", [])
    )
    return f"""# Validación del pronóstico experimental

Generado por `scripts/entrenar_pronostico.py` el {date.today().isoformat()}. **Estimación
experimental del proyecto: no es un pronóstico oficial ni una alerta.**

## Qué se evaluó

- Objetivo: que una zona de 1 km tenga **al menos un reporte** de anegación un día dado. No es la
  profundidad: las fuentes públicas casi nunca la dan. «No reportado» no significa «no anegado».
- Datos: inventario ({
        "solo registros revisados"
        if solo_revisados
        else "todos los registros no descartados, revisados o no"
    }), sin fechas inciertas ni ubicaciones
  de más de 1 km; {r["zonas"]} zonas dentro de las celdas de lluvia descargadas.
- Días: {rango[0]} a {rango[1]}, solo los que tienen lluvia IMERG del día y de los 3 días previos
  y pleamar del INOCAR.
- División temporal estricta: ajuste con los días hasta el **{r["corte"]}** ({r["dias_ajuste"]}
  días, {r["positivos_ajuste"]} zona-días reportados); evaluación con todos los posteriores
  ({r["dias_evaluacion"]} días, {r["positivos_evaluacion"]} zona-días reportados en
  {r["dias_con_reporte_evaluacion"]} días).
- Modelo: regresión logística con historial causal de la zona, esfuerzo de reporte de la ciudad
  (días con reportes en los 365 días previos), lluvia del día, lluvia de los 3 días previos,
  pleamar máxima y su interacción con la lluvia.

## Resultados (período de evaluación)

| variante | AUC por día | exhaustividad@10 | precisión@10 | exhaustividad@20 | Spearman gravedad | Brier |
|---|---|---|---|---|---|---|
{chr(10).join(filas)}

- **AUC por día**: si el modelo distingue los días con algún reporte de los días sin reportes
  (0,5 = azar).
- **exhaustividad@k**: en los días con reportes, fracción de las zonas reportadas que estaban
  entre las k primeras de la lista. **precisión@k**: fracción de las k primeras que fue reportada.
- **Spearman gravedad**: correlación entre el número esperado de zonas (suma de probabilidades)
  y el número de zonas reportadas, en los días con reportes. Es la aproximación a la «gravedad del
  evento» a escala ciudad.
- Brier de una tasa constante: {r.get("brier_referencia", float("nan")):.3e}. Con tan pocos
  positivos (≈0,1 % de los zona-días), el Brier apenas distingue variantes; las otras métricas
  son más informativas.

**Conclusión:** {r["conclusion"]}

{seccion_marea(r["efecto_marea"]) if r.get("efecto_marea") else ""}

## Calibración del modelo completo

| tramo de probabilidad | zona-días | media estimada | frecuencia observada |
|---|---|---|---|
{calib}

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
"""


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--corte", type=date.fromisoformat, default=pr.CORTE_POR_DEFECTO)
    p.add_argument("--solo-revisados", action="store_true")
    args = p.parse_args(argv)
    if not nasa_imerg.RUTA_DIARIA.exists() or not inocar.RUTA_SERIE.exists():
        print("Falta la lluvia IMERG diaria o la serie de mareas del INOCAR.", file=sys.stderr)
        return 1
    with Almacen() as a:
        registros = a.leer()
    zonas, eventos = pr.zonas_y_eventos(registros, args.solo_revisados)
    lluvia = pr.lluvia_por_dia(pd.read_parquet(nasa_imerg.RUTA_DIARIA))
    marea = pr.marea_por_dia(pd.read_parquet(inocar.RUTA_SERIE))
    tabla = pr.construir_tabla(zonas, eventos, lluvia, marea)
    if tabla.empty:
        print("No hay días con lluvia y marea a la vez.", file=sys.stderr)
        return 1
    rango = (str(tabla.dia.min()), str(tabla.dia.max()))
    print(f"{len(zonas)} zonas, {tabla.dia.nunique()} días ({rango[0]} a {rango[1]}), "
          f"{int(tabla.y.sum())} zona-días reportados.")  # fmt: skip
    r = pr.validar(tabla, args.corte)
    r["efecto_marea"] = pr.efecto_marea(tabla)
    pr.RUTA_VALIDACION.write_text(json.dumps(r, ensure_ascii=False, indent=2), "utf-8")
    RUTA_INFORME.write_text(informe(r, zonas, rango, args.solo_revisados), "utf-8")
    print(r["conclusion"])
    print(f"Informe: {RUTA_INFORME}")
    # Infografía del README (cifras agregadas), rehecha con cada reentrenamiento.
    import subprocess  # noqa: PLC0415

    subprocess.run(
        [sys.executable, str(RAIZ / "scripts" / "infografia_validacion.py")], check=False
    )
    if r.get("variantes"):
        pr.ajustar_final(tabla, zonas, eventos, r).guardar()
        print(f"Modelo final guardado en {pr.RUTA_MODELO}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
