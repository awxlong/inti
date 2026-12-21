"""Archiva los boletines públicos del INAMHI para Guayaquil y procesa la lluvia que contienen.

Uso:  uv run python scripts/actualizar_inamhi.py [--csv-mensual RUTA]

Conviene ejecutarlo a diario (p. ej., 09:00): el INAMHI solo publica el último boletín diario.
Salidas en datos/procesados/: lluvia_boletines_diarios.parquet, lluvia_boletines_mensuales.parquet,
estaciones_inamhi_guayaquil.parquet y, si se da el CSV, lluvia_mensual_historica.parquet.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

import pandas as pd

from guayaquil_resiliente.configuracion import PROCESADOS
from guayaquil_resiliente.ingesta import inamhi


def _procesar_boletines(tipo: str, analizar) -> pd.DataFrame:
    filas = []
    for ruta in sorted((inamhi.CARPETA_INAMHI / "boletines").glob(f"{tipo}_*.pdf")):
        try:
            b = analizar(inamhi.texto_pdf(ruta.read_bytes()))
        except inamhi.ErrorBoletin as error:
            print(f"AVISO: {ruta.name}: {error}", file=sys.stderr)
            continue
        for r in b["registros"]:
            filas.append({**r, "archivo": ruta.name})
    df = pd.DataFrame(filas)
    if df.empty:
        return df
    claves = ["estacion", "inicio"] if "inicio" in df else ["estacion", "anio", "mes"]
    return df.drop_duplicates(subset=claves, keep="last").reset_index(drop=True)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--csv-mensual", type=Path, help="CSV de datosabiertos.gob.ec")
    args = p.parse_args(argv)
    PROCESADOS.mkdir(parents=True, exist_ok=True)
    carpeta = inamhi.CARPETA_INAMHI / "boletines"
    for url, prefijo in [
        (inamhi.URL_BOLETIN_DIARIO, "diario"),
        (inamhi.URL_BOLETIN_MENSUAL, "mensual"),
    ]:
        try:
            ruta, nuevo = inamhi.archivar(url, carpeta, prefijo, ".pdf")
            print(f"{prefijo}: {'nuevo' if nuevo else 'ya archivado'} → {ruta.name}")
        except Exception as error:  # noqa: BLE001 - se informa y se sigue con lo archivado
            print(f"ERROR al descargar {url}: {error}", file=sys.stderr)
        time.sleep(2)

    diario = _procesar_boletines("diario", inamhi.analizar_boletin_diario)
    mensual = _procesar_boletines("mensual", inamhi.analizar_boletin_mensual)
    if not diario.empty:
        diario.to_parquet(PROCESADOS / "lluvia_boletines_diarios.parquet")
    if not mensual.empty:
        mensual.to_parquet(PROCESADOS / "lluvia_boletines_mensuales.parquet")
    print(f"Boletines diarios: {len(diario)} registros; mensuales: {len(mensual)} registros.")

    try:
        ruta, _ = inamhi.archivar(
            inamhi.URL_ESTACIONES, inamhi.CARPETA_INAMHI / "estaciones", "estaciones", ".json"
        )
        est = inamhi.estaciones_guayaquil(json.loads(ruta.read_text("utf-8")))
        est.to_parquet(PROCESADOS / "estaciones_inamhi_guayaquil.parquet")
        print(f"Estaciones en Guayaquil: {len(est)}")
    except Exception as error:  # noqa: BLE001
        print(f"ERROR con la lista de estaciones: {error}", file=sys.stderr)

    if args.csv_mensual:
        destino = inamhi.CARPETA_INAMHI / "datosabiertos" / args.csv_mensual.name
        destino.parent.mkdir(parents=True, exist_ok=True)
        if not destino.exists():
            shutil.copy2(args.csv_mensual, destino)
        df = inamhi.leer_csv_mensual(destino)
        s, o, n, e = inamhi.CAJA_GUAYAQUIL
        gye = df[df.latitud.between(s, n) & df.longitud.between(o, e)]
        gye.to_parquet(PROCESADOS / "lluvia_mensual_historica.parquet")
        print(
            f"CSV mensual: {gye.codigo.nunique()} estaciones de Guayaquil, "
            f"{gye.precipitacion_mm.notna().sum()} meses con dato."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
