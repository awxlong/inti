"""Predicciones de marea del INOCAR (CLAUDE.md §5.4).

Fuente: formulario público https://www.inocar.mil.ec/mareas/form_mareas.php, que consulta
`diario_mareas.php?cp=<puerto>&fecha=AAAA-MM-DD` y devuelve en HTML las pleamares (P) y bajamares
(B) del día anterior, el pedido y el siguiente. Estación Guayaquil-Río: cp=374.

Advertencias registradas en cada dato:
- Son **predicciones astronómicas** (tabla de mareas), no observaciones del mareógrafo.
- La respuesta **no indica el datum vertical**: queda como «no indicado por la fuente».
- La respuesta **no indica la zona horaria**: se asume hora local de Ecuador continental
  (UTC−5), práctica habitual de las tablas del INOCAR. Supuesto pendiente de confirmar.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import time
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import requests

from guayaquil_resiliente.configuracion import (
    ORIGINALES,
    PROCESADOS,
    TIEMPO_ESPERA_S,
    USER_AGENT,
    ZONA_HORARIA,
)

URL_MAREAS = "https://www.inocar.mil.ec/mareas/diario_mareas.php"
CP_GUAYAQUIL_RIO = 374
CARPETA_INOCAR = ORIGINALES / "inocar"
RUTA_SERIE = PROCESADOS / "mareas_guayaquil_rio.parquet"
DATUM = "no indicado por la fuente"
SUPUESTO_HORA = (
    "hora local de Ecuador (UTC−5), supuesta: la fuente no la indica; coincide con la hora que "
    "la prensa citó del INOCAR para el 16-dic-2026"
)
PAUSA_S = 2.0

# Los días con cambio de fase lunar llevan una segunda celda con un ícono (sin colspan).
_PATRON_TABLA = re.compile(r"<th[^>]*>\s*(\d{2}/\d{2}/\d{4})<br>[^<]*</th>(.*?)</table>", re.S)
_PATRON_LUNA = re.compile(r"<img[^>]*alt='([^']+)'")
FASES_LUNARES = {"luna llena", "luna nueva", "cuarto creciente", "cuarto menguante"}
_PATRON_FILA = re.compile(
    r"<td>\s*(\d{1,2}:\d{2})\s*</td>\s*<td>\s*(-?\d+(?:\.\d+)?)\s*([PB])\s*</td>"
)


class ErrorINOCAR(RuntimeError):
    """La respuesta del INOCAR no tiene el formato esperado."""


@dataclass(frozen=True)
class ExtremoMarea:
    fecha_hora: datetime  # America/Guayaquil
    altura_m: float
    tipo: str  # "pleamar" | "bajamar"
    fase_lunar: str | None = None  # solo el día en que la fuente marca el cambio de fase
    estacion: str = "Guayaquil-Río"
    naturaleza: str = "prediccion_astronomica"
    datum: str = DATUM


def analizar_respuesta(texto_html: str) -> list[ExtremoMarea]:
    """Extrae pleamares y bajamares del HTML. Sin datos → lista vacía."""
    if "no existen datos" in html.unescape(texto_html):
        return []
    extremos = []
    tablas = _PATRON_TABLA.findall(texto_html)
    if not tablas and "<table" in texto_html:
        raise ErrorINOCAR("La respuesta tiene tablas pero no el formato esperado.")
    for dia, cuerpo in tablas:
        d = datetime.strptime(dia, "%d/%m/%Y").date()
        luna = _PATRON_LUNA.search(cuerpo.split("<tbody>")[0])
        fase = luna.group(1).strip().lower() if luna else None
        if fase is not None and fase not in FASES_LUNARES:
            raise ErrorINOCAR(f"Fase lunar no reconocida el {dia}: {fase!r}.")
        for hora, altura, tipo in _PATRON_FILA.findall(cuerpo):
            h, m = (int(x) for x in hora.split(":"))
            altura_m = float(altura)
            if not -2.0 < altura_m < 8.0:
                raise ErrorINOCAR(f"Altura de marea imposible: {altura_m} m el {dia}.")
            extremos.append(
                ExtremoMarea(
                    datetime(d.year, d.month, d.day, h, m, tzinfo=ZONA_HORARIA),
                    altura_m,
                    "pleamar" if tipo == "P" else "bajamar",
                    fase,
                )
            )
    return extremos


class ClienteINOCAR:
    def __init__(
        self,
        sesion: requests.Session | None = None,
        pausa_s: float = PAUSA_S,
        carpeta: Path = CARPETA_INOCAR,
        cp: int = CP_GUAYAQUIL_RIO,
    ):
        if sesion is None:
            sesion = requests.Session()
            sesion.headers.update({"User-Agent": USER_AGENT})
        self.sesion, self.pausa_s, self.carpeta, self.cp = sesion, pausa_s, carpeta, cp

    def _ruta(self, dia: date) -> Path:
        return self.carpeta / f"cp{self.cp}" / f"{dia.isoformat()}.html"

    def consultar(self, dia: date, usar_cache: bool = True) -> list[ExtremoMarea]:
        """Consulta un día (devuelve 3 días). Guarda el original con hash y procedencia."""
        ruta = self._ruta(dia)
        if usar_cache and ruta.exists():
            return analizar_respuesta(ruta.read_text("utf-8"))
        try:
            r = self.sesion.get(
                URL_MAREAS,
                params={"cp": self.cp, "fecha": dia.isoformat()},
                timeout=TIEMPO_ESPERA_S,
            )
        except (requests.ConnectionError, requests.Timeout) as error:
            raise ErrorINOCAR(f"Sin respuesta del INOCAR para {dia}: {error}") from error
        if r.status_code != 200:
            raise ErrorINOCAR(f"El INOCAR respondió {r.status_code} para {dia}.")
        texto = r.text
        extremos = analizar_respuesta(texto)
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(texto, "utf-8")
        procedencia = {
            "url": URL_MAREAS,
            "parametros": {"cp": self.cp, "fecha": dia.isoformat()},
            "fecha_descarga": datetime.now(ZONA_HORARIA).isoformat(timespec="seconds"),
            "sha256": hashlib.sha256(texto.encode("utf-8")).hexdigest(),
            "n_extremos": len(extremos),
            "datum": DATUM,
            "zona_horaria": SUPUESTO_HORA,
        }
        ruta.with_suffix(".procedencia.json").write_text(
            json.dumps(procedencia, ensure_ascii=False, indent=2), "utf-8"
        )
        time.sleep(self.pausa_s)
        return extremos

    def ultimo_dia_disponible(self, desde: date, hasta: date) -> date | None:
        """Búsqueda binaria del último día con datos (las tablas se publican por períodos)."""
        if not self.consultar(desde, usar_cache=False):
            return None
        bajo, alto = desde, hasta
        while (alto - bajo).days > 1:
            medio = bajo + (alto - bajo) / 2
            if self.consultar(medio, usar_cache=False):
                bajo = medio
            else:
                alto = medio
        return bajo  # conservador: último día cuya consulta devolvió datos

    def descargar_periodo(self, desde: date, hasta: date) -> list[ExtremoMarea]:
        """Recorre el período de 3 en 3 días (cada respuesta trae día −1, 0, +1)."""
        extremos: list[ExtremoMarea] = []
        dia = desde + timedelta(days=1)
        while dia - timedelta(days=1) <= hasta:
            extremos.extend(self.consultar(dia))
            dia += timedelta(days=3)
        return [e for e in deduplicar(extremos) if desde <= e.fecha_hora.date() <= hasta]


def deduplicar(extremos: Iterable[ExtremoMarea]) -> list[ExtremoMarea]:
    unicos = {(e.fecha_hora, e.tipo): e for e in extremos}
    return sorted(unicos.values(), key=lambda e: e.fecha_hora)


def a_dataframe(extremos: Iterable[ExtremoMarea]) -> pd.DataFrame:
    df = pd.DataFrame([asdict(e) for e in extremos])
    if df.empty:
        return pd.DataFrame(
            columns=[
                "fecha_hora",
                "altura_m",
                "tipo",
                "fase_lunar",
                "estacion",
                "naturaleza",
                "datum",
            ]
        )
    return df.sort_values("fecha_hora").reset_index(drop=True)


def serie_desde_cache(carpeta: Path = CARPETA_INOCAR, cp: int = CP_GUAYAQUIL_RIO) -> pd.DataFrame:
    """Reconstruye la serie a partir de los originales guardados (sin red)."""
    extremos: list[ExtremoMarea] = []
    for ruta in sorted((carpeta / f"cp{cp}").glob("*.html")):
        extremos.extend(analizar_respuesta(ruta.read_text("utf-8")))
    return a_dataframe(deduplicar(extremos))
