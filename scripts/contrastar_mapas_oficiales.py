"""Contrasta los reportes fechados con los mapas públicos de vulnerabilidad de SEGURA EP.

Escribe `datos/procesados/contraste_mapas.json` (lo usa la herramienta interna) y
`documentacion/contraste_mapas_oficiales.md`.

Uso: uv run python scripts/contrastar_mapas_oficiales.py [--corte AAAA-MM-DD] [--k 10]
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date

import pandas as pd

from guayaquil_resiliente.analisis import contraste_mapas as cm
from guayaquil_resiliente.analisis import pronostico as pr
from guayaquil_resiliente.configuracion import RAIZ
from guayaquil_resiliente.geografia.reproyeccion import a_web
from guayaquil_resiliente.ingesta import inocar, nasa_imerg
from guayaquil_resiliente.inventario.almacenamiento import Almacen

RUTA_INFORME = RAIZ / "documentacion" / "contraste_mapas_oficiales.md"


def _miles(x: float) -> str:
    return f"{x:,.0f}".replace(",", ".")


def _prop(p: dict) -> str:
    if not p["b"]:
        return "— (sin casos)"
    return f"{p['a']} de {p['b']} (IC {p['ic_inf']:.2f}–{p['ic_sup']:.2f})"


def informe(r: dict) -> str:
    m, c = r["mapa"], r["fuera_de_muestra"]
    capas = ", ".join(f"{k} ({v})" for k, v in r["marcas_por_capa"].items())
    anio = r["anio_mapa"]
    texto = f"""# Lo que el mapa estático no marca

Generado por `scripts/contrastar_mapas_oficiales.py` el {r["fecha"]}. **Estimación experimental
del proyecto: no es un pronóstico oficial ni una alerta.**

## Pregunta

¿Hay lugares con anegación reportada que **ninguna** capa pública de vulnerabilidad de SEGURA EP
marcaba? ¿Los habría puesto el pronóstico del proyecto en su lista **antes** de que el mapa los
incorporara?

- Marcas oficiales (capas públicas del visor de SEGURA EP, descargadas hoy): {capas}.
- **Mapa a la fecha de corte**: se comparan las predicciones de {anio + 1} en adelante con el mapa
  como estaba al final de {anio}. Las vías inundables traen su año; la capa de basura es de 2025;
  la señalética y los sitios de marea alta no declaran fecha y se suponen ya existentes (supuesto
  prudente: hace más difícil que un lugar quede fuera del mapa).
- Un registro queda «fuera del mapa» si la marca más cercana está a más de su precisión +
  {cm.MARGEN_M} m (700 m con la precisión típica de 200 m). Solo se comparan zonas de 1 km dentro
  del área que cubre hoy el mapa (envolvente convexa de sus marcas): fuera de ella, como en las
  parroquias rurales, el mapa no dice nada.

## Resultado

- Con el mapa de {anio}: {m["zonas_fuera_de_mapa"]} de {m["zonas_en_cobertura"]} zonas con
  reportes quedaban fuera de todas las marcas ({m["zonas_fuera_con_3_o_mas_dias"]} con 3 o más
  días con reportes). **{m["zonas_incorporadas_despues"]} de ellas fueron incorporadas después**
  al mapa de vías inundables. Con el mapa vigente quedan fuera {m["zonas_fuera_mapa_vigente"]}.
"""
    if c.get("suficiente"):
        texto += f"""- Validación temporal: modelo ajustado con días hasta el {c["corte"]}; cada día, lista de
  {c["k"]} zonas entre {c["zonas_por_dia"]}. De {c["reportes_evaluacion"]} zona-días reportados
  después del corte, **{c["en_top_k"]} estaban en la lista**, y **{c["en_top_k_fuera_de_mapa"]}
  de esos estaban en zonas que el mapa de {anio} no marcaba**.
- Referencia: {c["reportes_fuera_de_mapa"]} de los {c["reportes_evaluacion"]} zona-días reportados
  después del corte estaban fuera del mapa de {anio}. La lista encontró
  **{_prop(c["exhaustividad_fuera"])}** de los reportes fuera del mapa y
  {_prop(c["exhaustividad_dentro"])} de los reportes dentro del mapa (intervalos de Wilson 95 %).
  Es decir, el registro fechado aporta más justo donde el mapa estático no llega.

| zona (topónimo más frecuente) | primer reporte | marca más cercana en {anio} | añadida al mapa | días reportados tras el corte | días en la lista | mejor puesto |
|---|---|---|---|---|---|---|
"""
        for k in c["casos"]:
            incorporada = k["anio_incorporacion"] or "no (sigue fuera)"
            texto += (
                f"| {k['nombre']} | {k['primer_reporte']} | {_miles(k['dist_min_m'])} m | "
                f"{incorporada} | {k['dias_reportados']} | {k['dias_en_top_k']} | "
                f"{k['mejor_puesto']} |\n"
            )
    texto += """
## Cómo leerlo (y cómo no)

- **No significa que SEGURA EP desconozca esos lugares.** Los reportes provienen de su propia capa
  de eventos (SNGR / Sala Situacional GGRR), y que el mapa los incorpore después muestra que
  SEGURA EP actualiza su mapa con esos reportes. Lo que aporta el proyecto es unir el registro
  fechado con la lista de vigilancia de forma sistemática y verificable, sin esperar a la
  actualización del mapa.
- Solo se conoce el **año** en que se añadió cada tramo, no el mes: un caso puede haberse
  incorporado al mapa antes o después de algunos de los reportes de ese mismo año.
- Lo que pone esas zonas en la lista es sobre todo su **historial fechado**; la lluvia decide
  más bien *qué días* vigilar (ver `validacion_pronostico.md`).
- Están en la periferia oeste y noroeste (Chongón, Monte Sinaí, Ciudad de Dios), donde CLAUDE.md
  §6.3 ya advierte que puede haber subregistro. Allí faltan reportes, no anegaciones.
- No se compara con Amaru ni con Google Flood Hub: no hay archivo público de lo que mostraron en
  cada fecha. Flood Hub pronostica crecidas de ríos, no anegación calle por calle.
- Los registros aún no han sido revisados por una persona. Antes de citar un caso, revíselo en la
  herramienta interna.
"""
    return texto


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--corte", type=date.fromisoformat, default=pr.CORTE_POR_DEFECTO)
    p.add_argument("--k", type=int, default=10)
    args = p.parse_args(argv)
    marcas = cm.cargar_marcas()
    if not marcas.geometrias:
        print("Faltan las capas de SEGURA EP: ejecute scripts/descargar_capas_segura_ep.py.",
              file=sys.stderr)  # fmt: skip
        return 1
    with Almacen() as a:
        registros = a.leer()
    zonas_mapa = cm.zonas_frente_al_mapa(registros, marcas, anio_mapa=args.corte.year)
    resultado = {
        "fecha": date.today().isoformat(),
        "anio_mapa": args.corte.year,
        "marcas_por_capa": marcas.por_capa,
        "capas_faltantes": marcas.faltantes,
        "mapa": cm.resumen_mapa(zonas_mapa),
        "fuera_de_muestra": {"suficiente": False},
        "zonas": zonas_mapa.to_dict(orient="records"),
        # Solo para el mapa de la herramienta interna (este JSON no se publica).
        "marcas": [
            {"lon": round(w.x, 6), "lat": round(w.y, 6), "anio": a}
            for g, a in zip(marcas.geometrias, marcas.anios, strict=True)
            for w in [a_web(g.representative_point())]
        ],
    }
    if nasa_imerg.RUTA_DIARIA.exists() and inocar.RUTA_SERIE.exists():
        zonas, eventos = pr.zonas_y_eventos(registros)
        tabla = pr.construir_tabla(
            zonas, eventos,
            pr.lluvia_por_dia(pd.read_parquet(nasa_imerg.RUTA_DIARIA)),
            pr.marea_por_dia(pd.read_parquet(inocar.RUTA_SERIE)),
        )  # fmt: skip
        if not tabla.empty:
            resultado["fuera_de_muestra"] = cm.casos_fuera_de_muestra(
                tabla, zonas_mapa, args.corte, args.k
            )
    cm.RUTA_CONTRASTE.write_text(json.dumps(resultado, ensure_ascii=False, indent=2), "utf-8")
    RUTA_INFORME.write_text(informe(resultado), "utf-8")
    print(RUTA_INFORME.read_text("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
