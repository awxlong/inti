"""Datos de la página «Recomendaciones experimentales» del sitio estático (`sitio/plan.html`).

El navegador reproduce el flujo del plan de vigilancia de la herramienta interna:
lista de zonas con el modelo validado → dos borradores a ciegas (reglas y, si la persona tiene un
modelo de lenguaje LOCAL, Qwen en `llama-server`) → evaluación humana → registro de qué sirvió.
Las evaluaciones quedan en el navegador y se exportan como JSON para
`scripts/importar_evaluaciones_sitio.py`.

Qué se publica (CLAUDE.md §2 y §11):
- En el **borrador local** van las zonas reales del modelo, con su historial completo.
- En el **sitio público** solo zonas con registros publicables (revisados y con fuente que permite
  redistribuir), y su historial solo con esos registros. Si hay menos de `MINIMO_ZONAS_PUBLICAS`,
  la página usa zonas ficticias, marcadas como DEMOSTRACIÓN CON DATOS FICTICIOS.
- Del modelo se publican solo sus coeficientes (cifras agregadas), nunca registros.
- Los ejemplos corregidos por personas (texto libre) solo van en el borrador local.
"""

from __future__ import annotations

import json
import random
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from guayaquil_resiliente.analisis import plan_vigilancia as pv
from guayaquil_resiliente.analisis.pronostico import ETIQUETA, TAMANO_ZONA_M, ModeloPronostico
from guayaquil_resiliente.esquemas import EventoAnegacion
from guayaquil_resiliente.geografia.reproyeccion import a_web

MINIMO_ZONAS_PUBLICAS = 5
MAXIMO_ZONAS = 40
ETIQUETA_RECOMENDACION = (
    "RECOMENDACIÓN EXPERIMENTAL: borrador generado automáticamente, sin validación oficial. "
    "No es una alerta ni una instrucción. En emergencias llame al 911."
)


def zona_de_registro(r: EventoAnegacion) -> str | None:
    if r.geometria is None:
        return None
    c = r.geometria.centroid
    return f"{int(c.x // TAMANO_ZONA_M)}_{int(c.y // TAMANO_ZONA_M)}"


def parametros_modelo(m: ModeloPronostico) -> dict:
    escala, logistica = m.modelo.steps[0][1], m.modelo.steps[-1][1]
    v = (m.validacion or {}).get("variantes", {})
    return {
        "variables": list(m.variables),
        "media": [float(x) for x in escala.mean_],
        "escala": [float(x) for x in escala.scale_],
        "coeficientes": [float(x) for x in logistica.coef_[0]],
        "intercepto": float(logistica.intercept_[0]),
        "mediana_previa_mm": round(float(m.mediana_previa_mm), 2),
        "fecha_ajuste": m.fecha_ajuste,
        "validacion": {
            "corte": str((m.validacion or {}).get("corte", "")),
            "exhaustividad_10_modelo": v.get("completo", {}).get("exhaustividad_10"),
            "exhaustividad_10_historial": v.get("historial", {}).get("exhaustividad_10"),
        },
        "etiqueta": ETIQUETA,
    }


def _esfuerzo(dias: list[date], hoy: date) -> int:
    return len({d for d in dias if hoy - timedelta(days=365) <= d < hoy})


def zonas_reales(m: ModeloPronostico, hoy: date, corte: bool = False) -> tuple[list[dict], dict]:
    """Zonas del modelo con su historial a `hoy` y la tabla para «a de b días».

    Con `corte=True` (demostración sobre un día pasado) nada posterior a `hoy` entra: ni en el
    número de días con reportes de cada zona ni en la tabla de días históricos.
    """
    ev = m.eventos.assign(dia=[d if isinstance(d, date) else d.date() for d in m.eventos.dia])
    previos = ev[ev.dia < hoy].groupby("zona").dia.nunique()
    zonas = [
        {
            "zona": z.zona,
            "nombre": z.nombre,
            "lon": round(float(z.lon), 5),
            "lat": round(float(z.lat), 5),
            "n_dias": int(previos.get(z.zona, 0)) if corte else int(z.n_dias),
            "historial_dias": int(previos.get(z.zona, 0)),
        }
        for z in m.zonas.itertuples()
    ]
    h = m.tabla_historica
    if corte:
        h = h[[(d.date() if hasattr(d, "date") else d) < hoy for d in h.dia]]
    dias = h.drop_duplicates("dia").sort_values("dia")
    indice = {d: i for i, d in enumerate(dias.dia)}
    reportes: dict[str, list[int]] = {}
    for zona, dia in h.loc[h.y == 1, ["zona", "dia"]].itertuples(index=False):
        reportes.setdefault(zona, []).append(indice[dia])
    tabla = {
        "dias": [
            [round(float(a), 1), round(float(b), 2)]
            for a, b in zip(dias.lluvia_mm, dias.pleamar_m, strict=True)
        ],  # fmt: skip
        "reportes": reportes,
        "descripcion": "lluvia IMERG (media de Guayaquil) y pleamar máxima INOCAR de cada día",
    }
    return zonas, {"tabla": tabla, "esfuerzo": _esfuerzo(list(ev.dia), hoy)}


def zonas_publicables(registros: list[EventoAnegacion], hoy: date) -> list[dict]:
    """Zonas con registros publicables; nombre e historial salen solo de esos registros."""
    por_zona: dict[str, list[EventoAnegacion]] = {}
    for r in registros:
        z = zona_de_registro(r)
        if z and r.publicable and not r.descartado:
            por_zona.setdefault(z, []).append(r)
    zonas = []
    for z, rs in por_zona.items():
        x, y = (int(v) * TAMANO_ZONA_M + TAMANO_ZONA_M / 2 for v in z.split("_"))
        from shapely.geometry import Point

        w = a_web(Point(x, y))
        dias = {r.fecha_hora_corte.date() for r in rs}
        nombre = Counter(r.toponimo_original for r in rs).most_common(1)[0][0]
        zonas.append(
            {
                "zona": z,
                "nombre": nombre[:60],
                "lon": round(w.x, 5),
                "lat": round(w.y, 5),
                "n_dias": len(dias),
                "historial_dias": len({d for d in dias if d < hoy}),
            }
        )
    return sorted(zonas, key=lambda z: -z["n_dias"])


def zonas_ficticias(semilla: int = 7) -> tuple[list[dict], dict]:
    """Zonas y días inventados para la DEMOSTRACIÓN CON DATOS FICTICIOS (CLAUDE.md §10)."""
    azar = random.Random(semilla)
    zonas = []
    for i in range(1, 13):
        n = max(1, int(30 / i))
        zonas.append(
            {
                "zona": f"ficticia_{i}",
                "nombre": f"Zona ficticia {i}",
                "lon": round(-79.93 + azar.uniform(-0.06, 0.06), 5),
                "lat": round(-2.17 + azar.uniform(-0.08, 0.08), 5),
                "n_dias": n,
                "historial_dias": n,
            }
        )
    dias = [[round(azar.expovariate(1 / 8), 1), round(azar.uniform(3.4, 5.0), 2)]
            for _ in range(300)]  # fmt: skip
    reportes = {}
    for z in zonas:
        peso = z["n_dias"] / 30
        reportes[z["zona"]] = [
            i for i, (ll, ma) in enumerate(dias)
            if azar.random() < peso * min(1.0, ll / 40) * (1.2 if ma > 4.4 else 0.8)
        ]  # fmt: skip
    tabla = {"dias": dias, "reportes": reportes, "descripcion": "días ficticios"}
    return zonas, {"tabla": tabla, "esfuerzo": 60}


def construir_datos_plan(
    registros: list[EventoAnegacion],
    borrador: bool,
    hoy: date,
    modelo: ModeloPronostico | None = None,
    ruta_planes: Path | None = None,
) -> dict:
    version, catalogo = pv.cargar_catalogo()
    datos = {
        "modo": "real",
        "aviso_recomendacion": ETIQUETA_RECOMENDACION,
        "catalogo": {
            "version": version,
            "acciones": [
                {
                    "id": a.id,
                    "texto": a.texto,
                    "destinatario": a.destinatario,
                    "momento": a.momento,
                    "aplica_si": a.aplica_si,
                }
                for a in catalogo.values()
            ],
        },  # fmt: skip
        "instruccion_sistema": pv.SISTEMA,
        "version_instruccion": pv.VERSION_INSTRUCCION,
        "terminos_prohibidos": pv.TERMINOS_PROHIBIDOS.pattern,
        "max_zonas_por_accion": pv.MAX_ZONAS_POR_ACCION,
        "max_zonas_modelo": pv.MAX_ZONAS_MODELO,
        "modelo": parametros_modelo(modelo) if modelo else None,
        "conteos_acciones": {"exitos": {}, "fracasos": {}},
        "ejemplos": [],
    }
    if modelo is None:
        zonas, extra = zonas_ficticias()
        datos["modo"] = "ficticio"
        datos["motivo_ficticio"] = "No hay un modelo entrenado (scripts/entrenar_pronostico.py)."
    elif borrador:
        zonas, extra = zonas_reales(modelo, hoy)
    else:
        zonas = zonas_publicables(registros, hoy)
        extra = {"tabla": None, "esfuerzo": zonas_reales(modelo, hoy)[1]["esfuerzo"]}
        if len(zonas) < MINIMO_ZONAS_PUBLICAS:
            zonas, extra = zonas_ficticias()
            datos["modo"] = "ficticio"
            datos["motivo_ficticio"] = (
                f"Hay {len(zonas_publicables(registros, hoy))} zonas con registros publicables "
                f"(revisados y con fuente que permite redistribuir); se necesitan al menos "
                f"{MINIMO_ZONAS_PUBLICAS}. Mientras tanto, las zonas y su historial son inventados."
            )
    zonas.sort(key=lambda z: -z["historial_dias"])
    datos["zonas"] = zonas[:MAXIMO_ZONAS] if datos["modo"] == "real" and not borrador else zonas
    datos["tabla_frecuencias"] = extra["tabla"]
    datos["esfuerzo"] = extra["esfuerzo"]
    if ruta_planes is not None and ruta_planes.exists():
        with pv.RegistroPlanes(ruta_planes) as reg:
            exitos, fracasos = reg.conteos_acciones()
            datos["conteos_acciones"] = {"exitos": exitos, "fracasos": fracasos}
            if borrador:  # texto libre escrito por personas: solo en el equipo local
                datos["ejemplos"] = reg.ejemplos({"zonas": []}, catalogo)
    return datos


def escribir_datos_plan(datos: dict, carpeta: Path) -> Path:
    ruta = carpeta / "datos" / "plan.js"
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(
        "window.GR_PLAN = " + json.dumps(datos, ensure_ascii=False, separators=(",", ":")) + ";\n",
        "utf-8",
    )
    return ruta
