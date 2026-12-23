"""Lluvia estimada por satélite: NASA GPM IMERG V07 (CLAUDE.md §5.5).

Qué es y qué no es:
- Estimación satelital en celdas de 0,1° (≈ 11 km). Toda la Guayaquil urbana cae en pocas celdas:
  sirve como **contexto del evento**, nunca como dato por calle. Se etiqueta siempre como
  «estimación satelital ≈10 km».
- Productos: «temprana» (Early, ≈4 h de latencia), «tardía» (Late, ≈14 h) y «final» (Final,
  ≈3,5 meses, calibrada con pluviómetros). Se usa el mejor disponible para cada fecha.

Acceso (requiere cuenta gratuita NASA Earthdata):
1. Buscar los archivos en el catálogo CMR (público, sin credenciales).
2. Pedir solo las celdas de Guayaquil al servidor OPeNDAP de la NASA (con credenciales): unos
   pocos kilobytes por archivo en lugar de los ≈10 MB del archivo global.

Credenciales (nunca en Git), en este orden:
- `EARTHDATA_TOKEN` en `.env` o en el entorno (token de urs.earthdata.nasa.gov; caduca a los
  60 días);
- `EARTHDATA_USUARIO` y `EARTHDATA_CONTRASENA` en `.env` (no caducan), o
- `~/.netrc` con `machine urs.earthdata.nasa.gov login USUARIO password CONTRASEÑA`
  (recomendado para la actualización automática: no caduca).
"""

from __future__ import annotations

import io
import netrc
import os
import time
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote, urlparse

import pandas as pd
import requests

from guayaquil_resiliente.configuracion import (
    ORIGINALES,
    PROCESADOS,
    RAIZ,
    TIEMPO_ESPERA_S,
    USER_AGENT,
    ZONA_HORARIA,
)

URL_CMR = "https://cmr.earthdata.nasa.gov/search/granules.json"
HOST_URS = "urs.earthdata.nasa.gov"
CARPETA_IMERG = ORIGINALES / "nasa_imerg"
RUTA_MEDIA_HORARIA = PROCESADOS / "lluvia_imerg_media_hora.parquet"
RUTA_DIARIA = PROCESADOS / "lluvia_imerg_diaria.parquet"
PAUSA_S = 0.5
ETIQUETA = "Estimación satelital NASA GPM IMERG V07 (celdas de ≈10 km; no es un dato por calle)"

# Celdas de 0,1° que cubren Guayaquil urbana y su entorno inmediato.
LATITUDES = (-2.35, -2.25, -2.15, -2.05, -1.95)
LONGITUDES = (-80.05, -79.95, -79.85)


@dataclass(frozen=True)
class Producto:
    nombre: str  # temprana | tardia | final
    coleccion: str
    version: str
    paso: str  # media_hora | dia


PRODUCTOS = {
    ("media_hora", "temprana"): Producto("temprana", "GPM_3IMERGHHE", "07", "media_hora"),
    ("media_hora", "tardia"): Producto("tardia", "GPM_3IMERGHHL", "07", "media_hora"),
    ("media_hora", "final"): Producto("final", "GPM_3IMERGHH", "07", "media_hora"),
    ("dia", "temprana"): Producto("temprana", "GPM_3IMERGDE", "07", "dia"),
    ("dia", "tardia"): Producto("tardia", "GPM_3IMERGDL", "07", "dia"),
    ("dia", "final"): Producto("final", "GPM_3IMERGDF", "07", "dia"),
}


class ErrorIMERG(RuntimeError):
    """Fallo de acceso o de formato con IMERG (mensaje en español)."""


def indice_longitud(lon: float) -> int:
    return round((lon + 179.95) / 0.1)


def indice_latitud(lat: float) -> int:
    return round((lat + 89.95) / 0.1)


def restriccion_dap4(paso: str = "media_hora") -> str:
    """Expresión DAP4 que pide solo las celdas de Guayaquil (y sus coordenadas, para verificar).

    Los archivos de media hora (HDF5) guardan las variables en el grupo `/Grid`; los diarios
    (netCDF4) en la raíz. Pedir `/Grid/...` a un diario hace que OPeNDAP responda 400.
    """
    g = "/Grid" if paso == "media_hora" else ""
    i0, i1 = indice_longitud(LONGITUDES[0]), indice_longitud(LONGITUDES[-1])
    j0, j1 = indice_latitud(LATITUDES[0]), indice_latitud(LATITUDES[-1])
    return (
        f"{g}/precipitation[0][{i0}:{i1}][{j0}:{j1}];{g}/lat[{j0}:{j1}];{g}/lon[{i0}:{i1}];{g}/time"
    )


# ---------------------------------------------------------------------- credenciales
def _leer_env(clave: str, ruta: Path = RAIZ / "API.env") -> str | None:
    if os.environ.get(clave):
        return os.environ[clave].strip()
    if ruta.exists():
        for linea in ruta.read_text("utf-8").splitlines():
            if linea.strip().startswith(f"{clave}="):
                valor = linea.split("=", 1)[1].strip().strip("'\"")
                return valor or None
    return None


def credenciales_disponibles() -> str | None:
    """'token', 'netrc' o None. No devuelve ni muestra las credenciales."""
    if _leer_env("EARTHDATA_TOKEN"):
        return "token"
    if _leer_env("EARTHDATA_USUARIO") and _leer_env("EARTHDATA_CONTRASENA"):
        return "usuario_env"
    try:
        if netrc.netrc().authenticators(HOST_URS):
            return "netrc"
    except (FileNotFoundError, netrc.NetrcParseError):
        pass
    return None


class SesionEarthdata(requests.Session):
    """Sesión que conserva la autenticación solo entre la NASA y su servidor de acceso (URS)."""

    def rebuild_auth(self, peticion, respuesta):  # noqa: D401 - firma de requests
        cabeceras = peticion.headers
        if "Authorization" not in cabeceras:
            return
        origen = urlparse(respuesta.request.url).hostname or ""
        destino = urlparse(peticion.url).hostname or ""
        if getattr(self, "_token", None):
            # El token solo viaja a servidores de la NASA (nunca, p. ej., a un enlace de S3).
            if not destino.endswith(".nasa.gov"):
                del cabeceras["Authorization"]
        elif origen != destino and HOST_URS not in (origen, destino):
            del cabeceras["Authorization"]


def sesion_autenticada() -> SesionEarthdata:
    s = SesionEarthdata()
    s.headers.update({"User-Agent": USER_AGENT})
    token = _leer_env("EARTHDATA_TOKEN")
    if token:
        s._token = token
        s.headers["Authorization"] = f"Bearer {token}"
        return s
    usuario, clave = _leer_env("EARTHDATA_USUARIO"), _leer_env("EARTHDATA_CONTRASENA")
    if usuario and clave:
        s.auth = (usuario, clave)
        return s
    try:
        datos = netrc.netrc().authenticators(HOST_URS)
    except (FileNotFoundError, netrc.NetrcParseError):
        datos = None
    if not datos:
        raise ErrorIMERG(
            "Faltan credenciales de NASA Earthdata. Complete EARTHDATA_USUARIO y "
            "EARTHDATA_CONTRASENA (o EARTHDATA_TOKEN) en .env; ver documentacion/nasa_earthdata.md."
        )
    s.auth = (datos[0], datos[2])
    return s


# ---------------------------------------------------------------------- catálogo y descarga
@dataclass(frozen=True)
class Granulo:
    titulo: str
    inicio: datetime  # UTC
    fin: datetime  # UTC
    url_opendap: str
    producto: Producto


def buscar_granulos(
    producto: Producto, desde: datetime, hasta: datetime, sesion: requests.Session | None = None
) -> list[Granulo]:
    """Consulta el catálogo CMR (público). `desde`/`hasta` con zona horaria."""
    sesion = sesion or requests.Session()
    granulos, pagina = [], 1
    while True:
        r = sesion.get(
            URL_CMR,
            params={
                "short_name": producto.coleccion,
                "version": producto.version,
                "temporal": f"{desde.astimezone(UTC):%Y-%m-%dT%H:%M:%SZ},"
                f"{hasta.astimezone(UTC):%Y-%m-%dT%H:%M:%SZ}",
                "page_size": 2000,
                "page_num": pagina,
                "sort_key": "start_date",
            },
            headers={"User-Agent": USER_AGENT},
            timeout=TIEMPO_ESPERA_S,
        )
        if r.status_code != 200:
            raise ErrorIMERG(f"El catálogo CMR de la NASA respondió {r.status_code}.")
        entradas = r.json().get("feed", {}).get("entry", [])
        for e in entradas:
            enlace = next(
                (
                    x["href"]
                    for x in e.get("links", [])
                    if "opendap.earthdata.nasa.gov" in x.get("href", "")
                ),
                None,
            )
            if enlace is None:
                continue
            granulos.append(
                Granulo(
                    e["title"],
                    _instante(e["time_start"]),
                    _instante(e["time_end"]),
                    enlace,
                    producto,
                )
            )
        if len(entradas) < 2000:
            return granulos
        pagina += 1


def _instante(texto: str) -> datetime:
    return datetime.fromisoformat(texto.replace("Z", "+00:00"))


def url_subconjunto(g: Granulo) -> str:
    return f"{g.url_opendap}.dap.nc4?dap4.ce={quote(restriccion_dap4(g.producto.paso), safe='/;')}"


def leer_subconjunto(contenido: bytes, g: Granulo) -> list[dict]:
    """Convierte la respuesta netCDF4 de OPeNDAP en filas por celda (mm acumulados)."""
    import h5py
    import numpy as np

    try:
        archivo = h5py.File(io.BytesIO(contenido), "r")
    except OSError as error:
        inicio = contenido[:200].decode("utf-8", "replace")
        raise ErrorIMERG(
            "La NASA no devolvió datos (¿credenciales inválidas o falta autorizar la "
            f"aplicación «NASA GESDISC DATA ARCHIVE» en su perfil?). Respuesta: {inicio!r}"
        ) from error
    with archivo:
        variables: dict = {}

        def registrar(nombre, objeto) -> None:  # debe devolver None o h5py deja de recorrer
            if isinstance(objeto, h5py.Dataset):
                variables.setdefault(nombre.split("/")[-1], objeto)

        archivo.visititems(registrar)
        if "precipitation" not in variables:
            raise ErrorIMERG(f"La respuesta no trae «precipitation»: {sorted(variables)}")
        lluvia = np.asarray(variables["precipitation"][()], dtype=float)
        lat = np.asarray(variables["lat"][()], dtype=float)
        lon = np.asarray(variables["lon"][()], dtype=float)
        atributos = variables["precipitation"].attrs
        unidades = atributos.get("units", atributos.get("Units", b""))  # media hora: «Units»
        relleno = variables["precipitation"].attrs.get("_FillValue", None)
    unidades = unidades.decode() if isinstance(unidades, bytes) else str(unidades)
    if not (np.allclose(lat, LATITUDES, atol=0.01) and np.allclose(lon, LONGITUDES, atol=0.01)):
        raise ErrorIMERG(f"Las celdas devueltas no son las pedidas: lat={lat}, lon={lon}.")
    lluvia = lluvia.reshape(len(LONGITUDES), len(LATITUDES))  # (lon, lat), como IMERG V07
    horas = (g.fin - g.inicio).total_seconds() / 3600
    horas = round(horas * 2) / 2  # 0,5 h o 24 h
    if unidades.replace(" ", "") in ("mm/hr", "mm/h", "mmhr-1"):
        factor = horas
    elif unidades.replace(" ", "") in ("mm", "mm/day", "mm/d"):
        factor = 1.0
    else:
        raise ErrorIMERG(f"Unidades inesperadas de IMERG: {unidades!r}.")
    filas = []
    for i, lo in enumerate(LONGITUDES):
        for j, la in enumerate(LATITUDES):
            v = lluvia[i, j]
            es_relleno = relleno is not None and np.isclose(v, float(np.ravel(relleno)[0]))
            sin_dato = np.isnan(v) or es_relleno or v < 0
            mm = None if sin_dato else round(float(v) * factor, 2)  # sin dato: nunca 0
            filas.append(
                {
                    "inicio": g.inicio,
                    "fin": g.fin,
                    "latitud": la,
                    "longitud": lo,
                    "precipitacion_mm": mm,
                    "producto": g.producto.nombre,
                    "paso": g.producto.paso,
                    "granulo": g.titulo,
                }
            )
    return filas


class ClienteIMERG:
    def __init__(
        self,
        sesion: requests.Session | None = None,
        pausa_s: float = PAUSA_S,
        carpeta: Path = CARPETA_IMERG,
    ):
        self.sesion = sesion or sesion_autenticada()
        self.pausa_s, self.carpeta = pausa_s, carpeta

    def descargar(self, g: Granulo) -> list[dict]:
        """Descarga (o lee de caché) el recorte de Guayaquil de un gránulo."""
        ruta = self.carpeta / g.producto.coleccion / f"{g.titulo.split(':')[-1]}.gye.nc4"
        if ruta.exists():
            return leer_subconjunto(ruta.read_bytes(), g)
        try:
            r = self.sesion.get(url_subconjunto(g), timeout=TIEMPO_ESPERA_S * 2)
        except (requests.ConnectionError, requests.Timeout) as error:
            raise ErrorIMERG(f"Sin respuesta de la NASA para {g.titulo}: {error}") from error
        if r.status_code in (401, 403):
            raise ErrorIMERG(
                f"La NASA rechazó las credenciales ({r.status_code}). Revise el token o "
                "~/.netrc y que la aplicación «NASA GESDISC DATA ARCHIVE» esté autorizada."
            )
        if r.status_code != 200:
            raise ErrorIMERG(
                f"OPeNDAP respondió {r.status_code} para {g.titulo} (consulta: "
                f"{restriccion_dap4(g.producto.paso)})."
            )
        filas = leer_subconjunto(r.content, g)  # valida antes de guardar
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_bytes(r.content)
        time.sleep(self.pausa_s)
        return filas


# ---------------------------------------------------------------------- series
def mejor_producto(paso: str, dia: date, hoy: date | None = None) -> list[Producto]:
    """Productos a intentar, del más calibrado al más rápido."""
    hoy = hoy or datetime.now(ZONA_HORARIA).date()
    orden = ["final", "tardia", "temprana"] if (hoy - dia).days > 100 else ["tardia", "temprana"]
    return [PRODUCTOS[(paso, n)] for n in orden]


def actualizar(
    paso: str,
    dias: list[date],
    ruta: Path,
    cliente: ClienteIMERG | None = None,
    max_solicitudes: int = 400,
    hilos: int = 1,
) -> dict:
    """Completa la serie para los días pedidos (fecha local). Devuelve un resumen.

    Respeta `max_solicitudes` por ejecución para repartir la carga sobre el servidor de la NASA.
    """
    existente = pd.read_parquet(ruta) if ruta.exists() else pd.DataFrame()
    hechos = set(existente["granulo"]) if not existente.empty else set()
    cliente = cliente or ClienteIMERG()
    nuevas, solicitudes, errores = [], 0, []
    pendientes = sorted(set(dias))
    if not pendientes:
        return _guardar(existente, nuevas, ruta, solicitudes, errores)
    # Una sola consulta al catálogo por producto para todo el rango (antes: una por día).
    rango = (
        datetime(pendientes[0].year, pendientes[0].month, pendientes[0].day, tzinfo=UTC)
        - timedelta(days=1),
        datetime(pendientes[-1].year, pendientes[-1].month, pendientes[-1].day, tzinfo=UTC)
        + timedelta(days=2),
    )
    catalogo: dict[Producto, list[Granulo]] = {}

    def granulos_entre(producto: Producto, desde: datetime, hasta: datetime) -> list[Granulo]:
        if producto not in catalogo:
            catalogo[producto] = buscar_granulos(producto, *rango, cliente.sesion)
        return [g for g in catalogo[producto] if desde <= g.inicio <= hasta]

    por_bajar: list[Granulo] = []
    for dia in pendientes:
        # Día local (UTC−5): de 05:00 UTC del día a 05:00 UTC del siguiente.
        desde = datetime(dia.year, dia.month, dia.day, tzinfo=ZONA_HORARIA)
        hasta = desde + timedelta(days=1) - timedelta(seconds=1)
        if paso == "dia":  # los diarios de IMERG son días UTC
            desde = datetime(dia.year, dia.month, dia.day, tzinfo=UTC)
            hasta = desde + timedelta(hours=23, minutes=59)
        for producto in mejor_producto(paso, dia):
            try:
                granulos = granulos_entre(producto, desde, hasta)
            except ErrorIMERG as error:
                errores.append(str(error))
                break
            if granulos:
                por_bajar += [g for g in granulos if g.titulo not in hechos]
                break
    por_bajar = por_bajar[:max_solicitudes]

    from concurrent.futures import ThreadPoolExecutor, as_completed

    with ThreadPoolExecutor(max_workers=max(1, hilos)) as grupo:
        futuros = {grupo.submit(cliente.descargar, g): g for g in por_bajar}
        for futuro in as_completed(futuros):
            try:
                nuevas += futuro.result()
                solicitudes += 1
                if solicitudes % 200 == 0:  # guardado parcial: una interrupción no pierde nada
                    _guardar(existente, nuevas, ruta, solicitudes, errores)
            except ErrorIMERG as error:
                errores.append(str(error))
                if "credenciales" in str(error):
                    for f in futuros:
                        f.cancel()
                    break
    return _guardar(existente, nuevas, ruta, solicitudes, errores)


def _guardar(
    existente: pd.DataFrame, nuevas: list[dict], ruta: Path, solicitudes: int, errores: list[str]
) -> dict:
    if nuevas:
        df = pd.concat([existente, pd.DataFrame(nuevas)], ignore_index=True)
        df = df.drop_duplicates(subset=["granulo", "latitud", "longitud"], keep="last")
        ruta.parent.mkdir(parents=True, exist_ok=True)
        df.to_parquet(ruta)
    return {"solicitudes": solicitudes, "filas_nuevas": len(nuevas), "errores": errores[:5]}


def acumulados(serie: pd.DataFrame, fin_local: datetime, horas: tuple = (1, 3, 6, 24, 72)) -> dict:
    """Lluvia media de las celdas sobre Guayaquil acumulada en ventanas que terminan en `fin_local`.

    Devuelve {horas: mm o None}. None si falta algún intervalo de la ventana (nunca se rellena).
    """
    if serie.empty:
        return {h: None for h in horas}
    media = serie.groupby("inicio")["precipitacion_mm"].agg(
        lambda s: None if s.isna().any() else s.mean()
    )
    media.index = pd.to_datetime(media.index, utc=True)
    fin = pd.Timestamp(fin_local).tz_convert("UTC")
    resultado = {}
    for h in horas:
        ventana = media[(media.index >= fin - pd.Timedelta(hours=h)) & (media.index < fin)]
        completo = len(ventana) == h * 2 and ventana.notna().all()
        resultado[h] = round(float(ventana.sum()), 1) if completo else None
    return resultado
