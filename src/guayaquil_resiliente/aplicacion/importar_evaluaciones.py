"""Importa al registro interno las evaluaciones hechas en la página «Recomendaciones
experimentales» del sitio (`sitio/plan.html`), exportadas por la persona como JSON.

Nada se acepta a ciegas: cada plan se vuelve a validar contra el catálogo cerrado y la lista de
zonas (`validar_plan`), y las versiones corregidas pasan por el mismo filtro de términos que la
herramienta interna. Las evaluaciones ya importadas (mismo identificador) se omiten.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from guayaquil_resiliente.analisis import plan_vigilancia as pv

FORMATO = "guayaquil-resiliente/evaluaciones-sitio"


def leer_exportacion(ruta: Path) -> list[dict]:
    datos = json.loads(Path(ruta).read_text("utf-8"))
    if not isinstance(datos, dict) or datos.get("formato") != FORMATO:
        raise ValueError(f"El archivo no es una exportación de evaluaciones del sitio ({FORMATO}).")
    return list(datos.get("evaluaciones") or [])


def _plan(d: dict | None, ctx: dict, catalogo) -> pv.Plan | None:
    if not d:
        return None
    origen = d.get("origen") if d.get("origen") in ("reglas", "modelo_local") else "modelo_local"
    return pv.validar_plan(d, ctx, catalogo, origen)


def importar(evaluaciones: list[dict], registro: pv.RegistroPlanes) -> dict[str, int]:
    version, catalogo = pv.cargar_catalogo()
    conteo = {"importadas": 0, "repetidas": 0, "rechazadas": 0, "con_resultado": 0}
    for e in evaluaciones:
        try:
            ident = str(e["id"])
            if registro.existe(ident):
                conteo["repetidas"] += 1
                continue
            ctx = e["contexto"]
            plan_a, plan_b = (
                _plan(e.get("plan_a"), ctx, catalogo),
                _plan(e.get("plan_b"), ctx, catalogo),
            )
            if plan_a is None:
                raise ValueError("falta el plan A")
            registro.guardar_comparacion(
                ctx,
                plan_a,
                plan_b,
                e["preferido"],
                {k: int(v) for k, v in (e.get("calificaciones") or {}).items()},
                str(e.get("version_catalogo") or version),
                edicion=e.get("edicion"),
                comentario=e.get("comentario"),
                ident=ident,
                fecha_creacion=datetime.fromisoformat(e["creado"]) if e.get("creado") else None,
            )
            conteo["importadas"] += 1
            res = e.get("resultado")
            if res:
                acciones = {k: (v[0], v[1]) for k, v in (res.get("acciones") or {}).items()
                            if k in catalogo}  # fmt: skip
                registro.guardar_resultado(
                    ident, acciones, list(res.get("zonas_anegadas") or []), res.get("comentario")
                )
                conteo["con_resultado"] += 1
        except (KeyError, ValueError, TypeError):
            conteo["rechazadas"] += 1
    return conteo
