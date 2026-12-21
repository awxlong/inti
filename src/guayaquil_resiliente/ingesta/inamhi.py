"""Lluvia del INAMHI disponible públicamente (CLAUDE.md §5.3).

Fuentes integradas (todas observaciones, nunca pronósticos):
1. Boletín diario «Condiciones meteorológicas Guayaquil-Durán» (PDF, URL fija que solo muestra
   el último boletín): acumulado de 24 h (07h00–07h00) por estación. Se archiva cada PDF con su
   hash para acumular historia desde ahora.
2. Boletín climático mensual de Guayaquil (PDF): acumulado mensual por estación.
3. «Precipitación total mensual» de datosabiertos.gob.ec (CSV, histórico hasta 2019).
4. Lista pública de estaciones del visor del INAMHI (coordenadas y metadatos).

No se usa el endpoint de datos horarios del visor: responde «Este endpoint solo acepta peticiones
desde el visor de INAMHI» y no se eludirá ese control. Los datos horarios se piden formalmente.
Los nombres de estación de los boletines («PVA Santa Ana») no traen coordenadas; no se ubican en
el mapa hasta que el INAMHI entregue la correspondencia.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import unicodedata
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import requests

from guayaquil_resiliente.configuracion import (
    ORIGINALES,
    TIEMPO_ESPERA_S,
    USER_AGENT,
    ZONA_HORARIA,
)

URL_BOLETIN_DIARIO = "https://www.inamhi.gob.ec/guayaquil/registrodgy.pdf"
URL_BOLETIN_MENSUAL = "https://www.inamhi.gob.ec/guayaquil/bol_men_cli.pdf"
URL_ESTACIONES = (
    "https://inamhi.gob.ec/api_visor/station_information/estaciones/visores/"
    "?id_aplicacion=vs_1h_inh"
)
CARPETA_INAMHI = ORIGINALES / "inamhi"
# Caja amplia de Guayaquil urbano (grados) para filtrar estaciones.
CAJA_GUAYAQUIL = (-2.45, -80.10, -1.95, -79.75)

_MESES = {m: i for i, m in enumerate(
    ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
     "octubre", "noviembre", "diciembre"], start=1)}  # fmt: skip
_ACENTOS = {"a": "á", "e": "é", "i": "í", "ı": "í", "o": "ó", "u": "ú",
            "A": "Á", "E": "É", "I": "Í", "O": "Ó", "U": "Ú"}  # fmt: skip
_ENTRADA = re.compile(
    r"(?:\d+\.\s+)?((?:PVA|EMA|EMC)\s+[^\d\s,][^\n,]*?)\s{2,}(T|\d+[.,]\d+)(?=\s|$)"
)


class ErrorBoletin(ValueError):
    """El boletín no tiene el formato esperado."""


def normalizar_texto_pdf(texto: str) -> str:
    """Recompone tildes de PDF generados con LaTeX («Estaci´on» → «Estación»)."""
    # Mayúsculas con espacio espurio antes de la tilde: «CLIM ´ATICO» → «CLIMÁTICO».
    texto = re.sub(r"(?<=[A-Z]) ´([AEIOU])(?=[A-Z])", lambda m: _ACENTOS[m.group(1)], texto)
    texto = re.sub(r"´\s?([aeiouıAEIOU])", lambda m: _ACENTOS[m.group(1)], texto)
    texto = re.sub(r"([aeiou])\s?´", lambda m: _ACENTOS[m.group(1)], texto)
    texto = re.sub(r"˜\s?n", "ñ", texto).replace("ı", "i")
    return unicodedata.normalize("NFC", texto)


def texto_pdf(contenido: bytes) -> str:
    import pypdf

    lector = pypdf.PdfReader(io.BytesIO(contenido))
    paginas = [p.extract_text(extraction_mode="layout") for p in lector.pages]
    return normalizar_texto_pdf("\n".join(paginas))


def _estaciones(texto: str) -> list[dict]:
    registros, vistos = [], set()
    for linea in texto.splitlines():
        for nombre, valor in _ENTRADA.findall(linea):
            nombre = " ".join(nombre.split())
            if nombre in vistos:
                continue
            vistos.add(nombre)
            traza = valor == "T"
            registros.append(
                {
                    "estacion": nombre,
                    "precipitacion_mm": None if traza else float(valor.replace(",", ".")),
                    "traza": traza,
                }
            )
    return registros


def analizar_boletin_diario(texto: str) -> dict:
    plano = " ".join(texto.split())
    m = re.search(
        r"Desde las (\d{2})h(\d{2}) del (\d{2}-\d{2}-\d{4}) hasta las (\d{2})h(\d{2}) del "
        r"(\d{2}-\d{2}-\d{4})",
        plano,
    )
    if not m:
        raise ErrorBoletin("No se encontró el período de acumulación de 24 h.")
    inicio = datetime.strptime(f"{m[3]} {m[1]}:{m[2]}", "%d-%m-%Y %H:%M").replace(
        tzinfo=ZONA_HORARIA
    )
    fin = datetime.strptime(f"{m[6]} {m[4]}:{m[5]}", "%d-%m-%Y %H:%M").replace(tzinfo=ZONA_HORARIA)
    numero = re.search(r"BOLET[IÍ]N Nro (\d+) - (\d{4})", plano)
    registros = _estaciones(texto.split("Tabla 1")[0])
    if not registros:
        raise ErrorBoletin("El boletín diario no tiene tabla de estaciones reconocible.")
    for r in registros:
        r["inicio"], r["fin"] = inicio, fin
    return {
        "numero": f"{numero[1]}-{numero[2]}" if numero else None,
        "inicio": inicio,
        "fin": fin,
        "registros": registros,
    }


def analizar_boletin_mensual(texto: str) -> dict:
    plano = " ".join(texto.split())
    m = re.search(r"BOLET[IÍ]N CLIM ?[AÁ]TICO GUAYAQUIL (\w+) (\d{4})", plano, re.IGNORECASE)
    if not m or m[1].lower() not in _MESES:
        raise ErrorBoletin("No se encontró el mes del boletín climático.")
    anio, mes = int(m[2]), _MESES[m[1].lower()]
    registros = _estaciones(texto.split("Tabla 1")[0])
    if not registros:
        raise ErrorBoletin("El boletín mensual no tiene tabla de estaciones reconocible.")
    for r in registros:
        r["anio"], r["mes"] = anio, mes
    return {"anio": anio, "mes": mes, "registros": registros}


# ---------------------------------------------------------------------- descargas
def _sesion() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": USER_AGENT})
    return s


def archivar(
    url: str, carpeta: Path, prefijo: str, sufijo: str, sesion: requests.Session | None = None
) -> tuple[Path, bool]:
    """Descarga y guarda con el hash en el nombre. Devuelve (ruta, es_nuevo)."""
    r = (sesion or _sesion()).get(url, timeout=TIEMPO_ESPERA_S * 2)
    if r.status_code != 200:
        raise RuntimeError(f"El INAMHI respondió {r.status_code} en {url}.")
    sha = hashlib.sha256(r.content).hexdigest()
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / f"{prefijo}_{sha[:16]}{sufijo}"
    nuevo = not ruta.exists()
    if nuevo:
        ruta.write_bytes(r.content)
        ruta.with_suffix(".procedencia.json").write_text(
            json.dumps(
                {
                    "url": url,
                    "sha256": sha,
                    "fecha_descarga": datetime.now(ZONA_HORARIA).isoformat(timespec="seconds"),
                    "licencia": "Información liberada por el INAMHI (sin licencia formal)",
                },
                ensure_ascii=False,
                indent=2,
            ),
            "utf-8",
        )
    return ruta, nuevo


def estaciones_guayaquil(datos: list[dict]) -> pd.DataFrame:
    s, o, n, e = CAJA_GUAYAQUIL
    filas = []
    for d in datos:
        try:
            lat, lon = float(d["latitud"]), float(d["longitud"])
        except (KeyError, TypeError, ValueError):
            continue
        if s < lat < n and o < lon < e:
            filas.append(
                {
                    "id_estacion": d.get("id_estacion"),
                    "codigo": d.get("codigo"),
                    "nombre": d.get("punto_obs"),
                    "latitud": lat,
                    "longitud": lon,
                    "altitud_m": float(d["altitud"]) if d.get("altitud") else None,
                    "categoria": d.get("categoria"),
                    "captor": d.get("captor"),
                    "propietario": d.get("propietario"),
                    "transmision": d.get("estado_transmision"),
                }
            )
    return pd.DataFrame(filas)


# ---------------------------------------------------------------------- CSV datosabiertos
def leer_csv_mensual(ruta: str | Path) -> pd.DataFrame:
    """CSV «Precipitación total mensual» (ISO-8859-1, «;», coma decimal) → formato largo.

    Las celdas vacías quedan como NaN (dato faltante), nunca como 0.
    """
    df = pd.read_csv(ruta, sep=";", decimal=",", encoding="iso-8859-1", dtype={"Estacion": str})
    meses = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
    faltan = {"Estacion", "NombreEstacion", "longitud2", "latitud2", "anio", *meses} - set(df)
    if faltan:
        raise ErrorBoletin(f"Faltan columnas en el CSV mensual: {sorted(faltan)}")
    largo = df.melt(
        id_vars=["Estacion", "NombreEstacion", "longitud2", "latitud2", "altitud", "anio"],
        value_vars=meses,
        var_name="mes_abrev",
        value_name="precipitacion_mm",
    )
    largo["mes"] = largo["mes_abrev"].map({m: i for i, m in enumerate(meses, start=1)})
    largo = largo.rename(
        columns={
            "Estacion": "codigo",
            "NombreEstacion": "nombre",
            "longitud2": "longitud",
            "latitud2": "latitud",
            "altitud": "altitud_m",
        }
    ).drop(columns="mes_abrev")
    if (largo["precipitacion_mm"] < 0).any():
        raise ErrorBoletin("El CSV mensual tiene precipitaciones negativas.")
    return largo.sort_values(["codigo", "anio", "mes"]).reset_index(drop=True)


def fecha_hoy() -> date:
    return datetime.now(ZONA_HORARIA).date()
