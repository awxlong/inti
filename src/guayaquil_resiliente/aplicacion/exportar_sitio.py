"""Genera los datos del sitio estático (CLAUDE.md §9 y §14).

Modo normal: solo registros revisados por una persona (publicables).
Modo `borrador`: incluye registros sin revisar, marcados como tales, para uso LOCAL (p. ej.,
mostrar el prototipo a SEGURA EP). El sitio muestra un aviso permanente en ese modo.

Los datos se escriben como `sitio/datos/datos.js` (`window.GR_DATOS = …`) para que el sitio abra
con doble clic desde el disco, sin servidor. Las descargas (CSV/GeoJSON) contienen SIEMPRE solo
registros publicables, en cualquier modo.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

from guayaquil_resiliente import AVISO_EXPERIMENTAL, __version__
from guayaquil_resiliente.analisis.variables_marea import (
    percentil_pleamar,
    pleamares_altas,
    resumen_diario,
)
from guayaquil_resiliente.configuracion import PROCESADOS, RAIZ, ZONA_HORARIA
from guayaquil_resiliente.esquemas import EventoAnegacion
from guayaquil_resiliente.geografia.puntos_criticos import agrupar
from guayaquil_resiliente.geografia.reproyeccion import a_web
from guayaquil_resiliente.ingesta import inocar
from guayaquil_resiliente.ingesta.segura_ep import CAPAS_SEGURA

CARPETA_SITIO = RAIZ / "sitio"
DIAS_CALENDARIO = 42
CAPAS_EN_VIVO = [
    "senaletica_amenaza_inundacion",
    "sitios_vulnerables_marea_alta",
    "vias_inundables",
]


def _registro_json(r: EventoAnegacion) -> dict:
    dia = r.resolucion_temporal == "dia"
    return {
        "id": r.id_registro,
        "fecha": r.fecha_hora_corte.date().isoformat(),
        "hora": None if dia else r.fecha_hora_corte.strftime("%H:%M"),
        "resolucion": r.resolucion_temporal.value,
        "institucion": r.institucion_informante,
        "lugar": r.toponimo_original,
        "url": r.url_fuente,
        "tipo_fuente": r.tipo_fuente.value,
        "causa": r.causa_mencionada.value if r.causa_mencionada else None,
        "precision_m": r.precision_m,
        "metodo": r.metodo_geocodificacion,
        "revisado": r.revisado_por_persona,
    }


def _mareas(hoy: date) -> dict:
    ruta = inocar.RUTA_SERIE
    if not ruta.exists():
        return {"disponible": False}
    extremos = pd.read_parquet(ruta)
    extremos["fecha_hora"] = pd.to_datetime(extremos["fecha_hora"]).dt.tz_convert(ZONA_HORARIA)
    diario = resumen_diario(extremos)
    umbral = round(percentil_pleamar(extremos, 0.9), 2)
    hasta = hoy + timedelta(days=DIAS_CALENDARIO)
    proximos = extremos[
        (extremos.fecha_hora.dt.date >= hoy) & (extremos.fecha_hora.dt.date <= hasta)
    ]
    altas = pleamares_altas(extremos, hoy, hasta, umbral)
    return {
        "disponible": True,
        "estacion": "Guayaquil-Río (INOCAR, cp=374)",
        "naturaleza": "Predicción astronómica (tabla de mareas), no observación",
        "datum": inocar.DATUM,
        "zona_horaria": inocar.SUPUESTO_HORA,
        "desde": str(diario.fecha.min()),
        "hasta": str(diario.fecha.max()),
        "umbral_m": umbral,
        "umbral_descripcion": "percentil 90 de las pleamares de la serie descargada",
        "diario": [
            {
                "fecha": str(f.fecha),
                "pleamar_max_m": f.pleamar_max_m,
                "hora": f.hora_pleamar_max,
                "bajamar_min_m": f.bajamar_min_m,
            }
            for f in diario.itertuples()
        ],
        "extremos": [
            {"t": e.fecha_hora.isoformat(), "m": e.altura_m, "tipo": e.tipo}
            for e in extremos.itertuples()
        ],
        "proximos": [
            {"t": e.fecha_hora.isoformat(), "m": e.altura_m, "tipo": e.tipo}
            for e in proximos.itertuples()
        ],
        "altas_proximas": [
            {"t": e.fecha_hora.isoformat(), "m": e.altura_m} for e in altas.itertuples()
        ],
    }


def _lluvia() -> dict:
    salida: dict = {}
    ruta = PROCESADOS / "lluvia_boletines_diarios.parquet"
    if ruta.exists():
        d = pd.read_parquet(ruta)
        salida["diaria"] = [
            {
                "inicio": pd.Timestamp(r.inicio).isoformat(),
                "fin": pd.Timestamp(r.fin).isoformat(),
                "estacion": r.estacion,
                "mm": None if pd.isna(r.precipitacion_mm) else r.precipitacion_mm,
                "traza": bool(r.traza),
            }
            for r in d.itertuples()
        ]
    ruta = PROCESADOS / "lluvia_boletines_mensuales.parquet"
    if ruta.exists():
        m = pd.read_parquet(ruta)
        salida["mensual_boletin"] = [
            {
                "anio": int(r.anio),
                "mes": int(r.mes),
                "estacion": r.estacion,
                "mm": r.precipitacion_mm,
            }
            for r in m.itertuples()
        ]
    ruta = PROCESADOS / "lluvia_mensual_historica.parquet"
    if ruta.exists():
        h = pd.read_parquet(ruta)
        series = {}
        for (codigo, nombre), g in h.groupby(["codigo", "nombre"]):
            if g.precipitacion_mm.notna().sum() >= 120:  # ≥ 10 años de datos
                series[codigo] = {
                    "nombre": nombre,
                    "datos": [
                        [
                            int(r.anio),
                            int(r.mes),
                            None
                            if pd.isna(r.precipitacion_mm)
                            else round(float(r.precipitacion_mm), 1),
                        ]
                        for r in g.itertuples()
                    ],
                }
        salida["mensual_historica"] = series
    return salida


def construir_datos(
    registros: list[EventoAnegacion], borrador: bool, hoy: date | None = None
) -> dict:
    hoy = hoy or datetime.now(ZONA_HORARIA).date()
    incluidos = [r for r in registros if borrador or r.publicable]
    puntos = []
    for p in agrupar(incluidos):
        w = a_web(p.geometria)
        puntos.append(
            {
                "id": p.id_punto,
                "lat": round(w.y, 6),
                "lon": round(w.x, 6),
                "precision_m": p.precision_m,
                "es_area": p.es_area,
                "n_eventos": p.n_eventos,
                "n_registros": len(p.registros),
                "registros": sorted(
                    (_registro_json(r) for r in p.registros),
                    key=lambda x: (x["fecha"], x["hora"] or ""),
                    reverse=True,
                ),
            }
        )
    sin_ubicacion = [_registro_json(r) for r in incluidos if r.geometria is None]
    por_anio: dict[str, int] = {}
    for r in incluidos:
        k = str(r.fecha_hora_corte.year)
        por_anio[k] = por_anio.get(k, 0) + 1
    return {
        "version": __version__,
        "generado": datetime.now(ZONA_HORARIA).isoformat(timespec="minutes"),
        "modo": "borrador" if borrador else "publicado",
        "aviso": AVISO_EXPERIMENTAL,
        "estadisticas": {
            "n_registros": len(incluidos),
            "n_revisados": sum(r.revisado_por_persona for r in incluidos),
            "n_sin_ubicacion": len(sin_ubicacion),
            "n_puntos": len(puntos),
            "por_anio": dict(sorted(por_anio.items())),
        },
        "puntos": puntos,
        "sin_ubicacion": sin_ubicacion,
        "mareas": _mareas(hoy),
        "lluvia": _lluvia(),
        "capas_en_vivo": [
            {
                "id": k,
                "url": f"{CAPAS_SEGURA[k].url_servicio}/{CAPAS_SEGURA[k].capa_id}",
                "atribucion": CAPAS_SEGURA[k].atribucion,
            }
            for k in CAPAS_EN_VIVO
        ],
    }


def escribir_descargas(registros: list[EventoAnegacion], carpeta: Path) -> dict:
    """CSV y GeoJSON solo con registros publicables (revisados y con ubicación)."""
    carpeta.mkdir(parents=True, exist_ok=True)
    publicables = [r for r in registros if r.publicable]
    filas, entidades = [], []
    for r in publicables:
        j = _registro_json(r)
        j.pop("revisado")
        w = a_web(r.geometria.representative_point())
        j["latitud"], j["longitud"] = round(w.y, 6), round(w.x, 6)
        filas.append(j)
        entidades.append(
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [j["longitud"], j["latitud"]]},
                "properties": {k: v for k, v in j.items() if k not in ("latitud", "longitud")},
            }
        )
    pd.DataFrame(filas).to_csv(carpeta / "inventario.csv", index=False)
    (carpeta / "inventario.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": entidades}, ensure_ascii=False),
        "utf-8",
    )
    return {"n": len(publicables)}


def exportar(
    registros: list[EventoAnegacion], borrador: bool, carpeta: Path = CARPETA_SITIO
) -> dict:
    datos = construir_datos(registros, borrador)
    datos["descargas"] = escribir_descargas(registros, carpeta / "descargas")
    (carpeta / "datos").mkdir(parents=True, exist_ok=True)
    (carpeta / "datos" / "datos.js").write_text(
        "window.GR_DATOS = " + json.dumps(datos, ensure_ascii=False, separators=(",", ":")) + ";\n",
        "utf-8",
    )
    return datos
