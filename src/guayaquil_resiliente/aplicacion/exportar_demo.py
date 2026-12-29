"""Demostración navegable para GitHub Pages (`<sitio>/demo/`).

Datos reales, congelados en un día pasado (`FECHA_DEMO`), sin nada vivo:
- el mapa con todos los registros del inventario (revisados o no, marcados como tales);
- «Revisión humana» (`revision.html`): los casos reales que las verificaciones automáticas
  mandaron a una persona (coordenadas que no coinciden, fechas contradictorias, lugares sin
  ubicación automática). El visitante decide; nada se guarda y al recargar vuelve a empezar;
- «Recomendaciones»: las condiciones reales de `FECHA_DEMO` (lluvia IMERG y pleamar INOCAR), la
  lista de zonas con solo lo conocido ANTES de ese día, el borrador por reglas y una respuesta
  REAL de Qwen grabada una vez (`datos/referencia/demo_respuesta_qwen.json`), comparados a ciegas,
  y al final lo que de verdad se reportó ese día.

El usuario decidió (2026-12-29) publicar esta demostración con registros de las capas públicas
de SEGURA EP, como el video del README, citando la fuente.
"""

from __future__ import annotations

import json
import shutil
from collections import Counter
from datetime import date
from pathlib import Path

from guayaquil_resiliente.aplicacion.exportar_plan import construir_datos_plan, zona_de_registro
from guayaquil_resiliente.aplicacion.exportar_sitio import (
    CARPETA_SITIO,
    construir_datos,
    recortar_para_publicar,
)
from guayaquil_resiliente.configuracion import RAIZ
from guayaquil_resiliente.esquemas import EventoAnegacion
from guayaquil_resiliente.geografia.reproyeccion import a_web

FECHA_DEMO = date(2025, 4, 2)
FUENTE_LLUVIA_DEMO = "lluvia observada por satélite ese día (NASA IMERG), usada como pronóstico"
RUTA_GRABACION = RAIZ / "datos" / "referencia" / "demo_respuesta_qwen.json"
ARCHIVOS = [
    "index.html",
    "metodo.html",
    "plan.html",
    "revision.html",
    "app.js",
    "plan.js",
    "revision.js",
    "estilo.css",
    "logo.png",
    "favicon.png",
]
MARCA_NAV = "<!--nav-demo-->"
MARCA_AVISO = "<!--aviso-demo-->"
NAV_DEMO = (
    '<a href="revision.html">Revisión humana</a> <a href="../index.html">← Sitio público</a>'
)
NAV_PUBLICO = '<a href="demo/index.html">Demostración interactiva</a>'
AVISO_DEMO = (
    '<div class="aviso-demo" role="note"><strong>DEMOSTRACIÓN.</strong> Datos reales del '
    "inventario, congelados: no se actualizan y nada de lo que haga aquí se guarda (al recargar "
    "la página vuelve a empezar). Incluye registros de las capas públicas de SEGURA EP aún sin "
    "revisar, marcados como tales.</div>"
)


# ---------------------------------------------------------------------- revisión humana
def _tipo(motivos: list[str]) -> str:
    texto = " ".join(motivos)
    if "dos ubicaciones" in texto:
        return "dos_ubicaciones"
    if "La fecha" in texto:
        return "fecha"
    if "Sin ubicación automática" in texto:
        return "sin_ubicacion"
    return "otro"


def _punto(geom) -> tuple[float, float]:
    w = a_web(geom.representative_point())
    return round(w.y, 6), round(w.x, 6)


def _en_el_proyecto(rs: list[EventoAnegacion]) -> str:
    r = rs[0]
    if all(x.descartado for x in rs):
        return "Una persona del proyecto lo descartó."
    if not r.revisado_por_persona:
        return "Aún pendiente de revisión en el proyecto."
    partes = ["Una persona del proyecto ya lo revisó"]
    metodo = r.metodo_geocodificacion or ""
    if metodo.startswith("revision_humana"):
        partes.append("y lo ubicó a mano")
    elif r.geometria is not None:
        partes.append("y conservó la ubicación de la fuente")
    if r.fecha_incierta:
        partes.append("marcando la fecha como incierta")
    return " ".join(partes) + "."


def casos_revision(
    registros: list[EventoAnegacion], evaluaciones: dict[str, dict], zona_destacada: str | None
) -> dict:
    """Casos reales de revisión, en su estado ANTES de la decisión humana."""
    por_id = {r.id_registro: r for r in registros}
    grupos: dict[str, list[EventoAnegacion]] = {}
    for k, ev in evaluaciones.items():
        r = por_id.get(k)
        if r is None:
            continue
        destacado = zona_destacada is not None and zona_de_registro(r) == zona_destacada
        if ev["confianza"] == "alta" and not destacado:
            continue
        metodo = r.metodo_geocodificacion or ""
        # La capa oficial trae su propia geometría: si una persona ya la cambió, la original
        # no se conserva y el caso no puede mostrarse como era.
        if r.tipo_fuente == "capa_oficial_publica" and metodo.startswith("revision_humana"):
            continue
        clave = r.id_registro if r.tipo_fuente == "capa_oficial_publica" else r.toponimo_original
        grupos.setdefault(clave, []).append(r)

    casos = []
    for clave, rs in grupos.items():
        r = rs[0]
        ev = evaluaciones[r.id_registro]
        candidatos = []
        metodo = r.metodo_geocodificacion or ""
        if r.geometria is not None:
            lat, lon = _punto(r.geometria)
            if r.tipo_fuente == "capa_oficial_publica":
                etiqueta = "Geometría del punto en la capa de la fuente"
            elif metodo.startswith("revision_humana"):
                etiqueta = "Punto que eligió la persona revisora del proyecto"
            else:
                etiqueta = f"Ubicación automática ({metodo})"
            candidatos.append(
                {"clave": "actual", "etiqueta": etiqueta, "lat": lat, "lon": lon,
                 "precision_m": r.precision_m}
            )  # fmt: skip
        for i, a in enumerate(ev["alternativas"]):
            from shapely.geometry import Point

            lat, lon = _punto(Point(a["x"], a["y"]))
            candidatos.append(
                {"clave": f"alt{i}", "etiqueta": a["etiqueta"], "lat": lat, "lon": lon,
                 "precision_m": a["precision_m"]}
            )  # fmt: skip
        notas = r.notas if r.notas and r.notas.startswith("Geocodificación") else None
        casos.append(
            {
                "id": clave if r.tipo_fuente == "capa_oficial_publica" else r.id_registro,
                "lugar": r.toponimo_original,
                "tipo": _tipo(ev["motivos"]) if ev["motivos"] else "sin_dudas",
                "destacado": zona_destacada is not None and zona_de_registro(r) == zona_destacada,
                "registros": [
                    {
                        "fecha": x.fecha_hora_corte.date().isoformat(),
                        "institucion": x.institucion_informante,
                        "url": x.url_fuente,
                        "tipo_fuente": x.tipo_fuente.value,
                    }
                    for x in sorted(rs, key=lambda x: x.fecha_hora_corte)
                ],
                "motivos": ev["motivos"],
                "verificaciones": ev["verificaciones"],
                "candidatos": candidatos,
                "sugerencia": ev["sugerencia"],
                "candidatos_texto": notas,
                "en_el_proyecto": _en_el_proyecto(rs),
            }
        )
    orden = {"dos_ubicaciones": 0, "fecha": 1, "sin_ubicacion": 2, "otro": 3, "sin_dudas": 4}
    casos.sort(key=lambda c: (not c["destacado"], orden[c["tipo"]], c["lugar"]))

    altas = [k for k, ev in evaluaciones.items() if ev["confianza"] == "alta" and k in por_id]
    muestra = []
    for k in altas[:: max(1, len(altas) // 8)][:8]:
        r = por_id[k]
        muestra.append(
            {
                "lugar": r.toponimo_original,
                "fecha": r.fecha_hora_corte.date().isoformat(),
                "verificaciones": evaluaciones[k]["verificaciones"],
            }
        )
    return {
        "n_registros": len(evaluaciones),
        "n_aprobables_en_bloque": len(altas),
        "n_para_una_persona": sum(ev["confianza"] != "alta" for ev in evaluaciones.values()),
        "muestra_bloque": muestra,
        "casos": casos,
        "tipos": dict(Counter(c["tipo"] for c in casos)),
    }


# ---------------------------------------------------------------------- recomendaciones
def condiciones_demo(modelo, fecha: date = FECHA_DEMO) -> dict:
    """Lluvia IMERG y pleamar INOCAR reales del día, de la tabla histórica del modelo."""
    h = modelo.tabla_historica
    dia = h[[str(d)[:10] == fecha.isoformat() for d in h.dia]]
    if dia.empty:
        raise SystemExit(f"La tabla histórica no tiene el día {fecha}.")
    fila = dia.iloc[0]
    reportadas = sorted(dia.loc[dia.y == 1, "zona"])
    return {
        "fecha": fecha.isoformat(),
        "lluvia_mm": round(float(fila.lluvia_mm), 1),
        "pleamar_m": round(float(fila.pleamar_m), 2),
        "fuente_pronostico": FUENTE_LLUVIA_DEMO,
        "zonas_reportadas": reportadas,
    }


def datos_plan_demo(registros, modelo, grabacion: dict | None, fecha: date = FECHA_DEMO) -> dict:
    plan = construir_datos_plan(registros, True, fecha, modelo, None)
    # Solo lo conocido antes del día: historial, «a de b» y número de días por zona.
    from guayaquil_resiliente.aplicacion.exportar_plan import zonas_reales

    zonas, extra = zonas_reales(modelo, fecha, corte=True)
    zonas.sort(key=lambda z: -z["historial_dias"])
    plan["zonas"] = zonas
    plan["tabla_frecuencias"] = extra["tabla"]
    plan["esfuerzo"] = extra["esfuerzo"]
    plan["ejemplos"] = []
    plan["conteos_acciones"] = {"exitos": {}, "fracasos": {}}
    cond = condiciones_demo(modelo, fecha)
    nombres = {z["zona"]: z["nombre"] for z in zonas}
    plan["demo"] = {
        "condiciones": {k: v for k, v in cond.items() if k != "zonas_reportadas"},
        "reales": {
            "zonas": cond["zonas_reportadas"],
            "nombres": {z: nombres.get(z, z) for z in cond["zonas_reportadas"]},
        },
        "grabacion": grabacion,
    }
    return plan


def leer_grabacion(ruta: Path = RUTA_GRABACION) -> dict | None:
    return json.loads(ruta.read_text("utf-8")) if ruta.exists() else None


# ---------------------------------------------------------------------- construcción
def _escribir_js(ruta: Path, variable: str, datos: dict) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    texto = json.dumps(datos, ensure_ascii=False, separators=(",", ":"))
    ruta.write_text(f"window.{variable} = {texto};\n", "utf-8")


def insertar_marcas(html: str, nav: str, aviso: str = "") -> str:
    if MARCA_NAV not in html:
        raise SystemExit("Falta la marca de navegación de la demostración en una página.")
    html = html.replace(MARCA_NAV, nav)
    return html.replace(MARCA_AVISO, aviso)


def construir_demo(
    destino: Path,
    registros: list[EventoAnegacion],
    evaluaciones: dict[str, dict],
    modelo,
    zona_destacada: str | None = None,
    grabacion: dict | None = None,
) -> dict:
    if destino.exists():
        shutil.rmtree(destino)
    destino.mkdir(parents=True)
    for nombre in ARCHIVOS:
        origen = CARPETA_SITIO / nombre
        if nombre.endswith(".html"):
            html = insertar_marcas(origen.read_text("utf-8"), NAV_DEMO, AVISO_DEMO)
            (destino / nombre).write_text(html, "utf-8")
        else:
            shutil.copy2(origen, destino / nombre)
    # Todos los registros, pero de la marea y la lluvia solo el mismo extracto que el sitio
    # público (días con eventos; sin series del INAMHI).
    datos = construir_datos(registros, borrador=True)
    incluidos = [r for r in registros if not r.descartado]
    datos = recortar_para_publicar(datos, incluidos, date.fromisoformat(datos["generado"][:10]))
    datos["modo"] = "demostracion"
    datos["descargas"] = {"n": 0}
    _escribir_js(destino / "datos" / "datos.js", "GR_DATOS", datos)
    plan = datos_plan_demo(registros, modelo, grabacion)
    _escribir_js(destino / "datos" / "plan.js", "GR_PLAN", plan)
    revision = casos_revision(registros, evaluaciones, zona_destacada)
    _escribir_js(destino / "datos" / "revision.js", "GR_REVISION", revision)
    verificar_demo(destino)
    return {"registros": datos["estadisticas"]["n_registros"], "casos": len(revision["casos"])}


def verificar_demo(destino: Path) -> None:
    """La demostración no lleva texto libre de personas ni notas internas."""
    plan = json.loads(
        (destino / "datos" / "plan.js").read_text("utf-8")
        .removeprefix("window.GR_PLAN = ").rstrip().rstrip(";")
    )  # fmt: skip
    if plan["ejemplos"]:
        raise SystemExit("La demostración lleva ejemplos escritos por personas: no se sube.")
    datos = (destino / "datos" / "datos.js").read_text("utf-8")
    if '"notas"' in datos:
        raise SystemExit("La demostración lleva notas internas: no se sube.")
    for nombre in ARCHIVOS:
        if nombre.endswith(".html") and MARCA_NAV in (destino / nombre).read_text("utf-8"):
            raise SystemExit(f"{nombre}: quedó la marca de navegación sin reemplazar.")
