"""Infografía de la validación del pronóstico para el README (SVG estático).

Uso:
    uv run python scripts/infografia_validacion.py

Lee `datos/procesados/validacion_pronostico.json` (lo escribe `entrenar_pronostico.py`) y escribe
`documentacion/figuras/validacion_pronostico.svg`. Solo contiene cifras agregadas, sin registros.
Responde tres preguntas: ¿qué días vigilar?, ¿qué zonas primero?, ¿importa la marea?
"""

from __future__ import annotations

import json
import sys
from html import escape
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
ENTRADA = RAIZ / "datos" / "procesados" / "validacion_pronostico.json"
SALIDA = RAIZ / "documentacion" / "figuras" / "validacion_pronostico.svg"

# Paleta de referencia (validada): azul = magnitud / pleamar baja; naranja = pleamar alta.
AZUL, NARANJA = "#257de0", "#f47230"
TEXTO, SUAVE, LINEA, FONDO, REJILLA = "#191919", "#666666", "#c9c9c9", "#ffffff", "#ececec"
FUENTE = "system-ui,-apple-system,'Segoe UI',Helvetica,Arial,sans-serif"
ANCHO = 900
X0, X1 = 250, 820  # zona de barras


def num(x: float, d: int = 0) -> str:
    return f"{x:.{d}f}".replace(".", ",")


class Lienzo:
    def __init__(self) -> None:
        self.partes: list[str] = []

    def texto(self, x, y, t, tam=14, color=TEXTO, peso=400, ancla="start") -> None:
        self.partes.append(
            f'<text x="{x}" y="{y}" font-size="{tam}" fill="{color}" font-weight="{peso}" '
            f'text-anchor="{ancla}">{escape(t)}</text>'
        )

    def linea(self, x1, y1, x2, y2, color=LINEA, grosor=1, guiones="") -> None:
        g = f' stroke-dasharray="{guiones}"' if guiones else ""
        self.partes.append(
            f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" '
            f'stroke-width="{grosor}"{g}/>'
        )

    def barra(self, x, y, ancho, alto, color) -> None:
        # Extremo de datos redondeado (4 px), anclado a la línea base.
        r = min(4, ancho / 2, alto / 2)
        self.partes.append(
            f'<path d="M{x},{y} H{x + ancho - r} Q{x + ancho},{y} {x + ancho},{y + r} '
            f'V{y + alto - r} Q{x + ancho},{y + alto} {x + ancho - r},{y + alto} H{x} Z" '
            f'fill="{color}"/>'
        )

    def punto(self, x, y, color, r=5) -> None:
        self.partes.append(
            f'<circle cx="{x}" cy="{y}" r="{r}" fill="{color}" stroke="{FONDO}" stroke-width="2"/>'
        )

    def svg(self, alto: int) -> str:
        cuerpo = "\n".join(self.partes)
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{ANCHO}" height="{alto}" '
            f'viewBox="0 0 {ANCHO} {alto}" font-family="{FUENTE}" role="img" '
            f'aria-label="Resultados de la validación del pronóstico experimental">\n'
            f'<rect width="{ANCHO}" height="{alto}" fill="{FONDO}"/>\n{cuerpo}\n</svg>\n'
        )


def panel_barras(c: Lienzo, y: int, titulo, pregunta, filas, maximo, referencia, nota) -> int:
    """Barras horizontales «X de cada 100», con una línea de referencia (azar)."""
    c.texto(30, y, titulo, 20, peso=700)
    c.texto(30, y + 24, pregunta, 14, SUAVE)
    y += 48
    escala = (X1 - X0) / maximo
    alto_fila, alto_barra = 34, 18
    y_fin = y + alto_fila * len(filas)
    for v in range(0, maximo + 1, 20 if maximo > 50 else 10):
        x = X0 + v * escala
        c.linea(x, y - 6, x, y_fin, REJILLA)
        c.texto(x, y_fin + 16, str(v), 11, SUAVE, ancla="middle")
    for i, (etiqueta, valor, destacada) in enumerate(filas):
        yy = y + i * alto_fila
        c.texto(X0 - 12, yy + 14, etiqueta, 14, TEXTO, 600 if destacada else 400, "end")
        c.barra(X0, yy, max(valor * escala, 2), alto_barra, AZUL if destacada else "#9dc3ef")
        c.texto(X0 + valor * escala + 8, yy + 14, num(valor), 14, TEXTO, 700)
    xr = X0 + referencia[1] * escala
    c.linea(xr, y - 10, xr, y_fin + 2, TEXTO, 1.5, "4 3")
    c.texto(xr + 5, y - 12, f"{referencia[0]}: {num(referencia[1])}", 12, SUAVE)
    yy = y_fin + 40
    for linea in nota:
        c.texto(30, yy, linea, 14)
        yy += 20
    return yy + 24


def panel_marea(c: Lienzo, y: int, efecto: dict) -> int:
    c.texto(30, y, "3 · ¿Importa la marea?", 20, peso=700)
    c.texto(30, y + 24, "Días con algún reporte de anegación, según la lluvia del día y la pleamar "
            f"(alta = ≥ {num(efecto['umbral_pleamar_alta_m'], 2)} m). Punto = observado; "
            "línea = intervalo 95 %.", 14, SUAVE)  # fmt: skip
    y += 62
    # Leyenda (dos series): marca + nombre, el texto en tinta de texto.
    for i, (nombre, color) in enumerate((("pleamar baja", AZUL), ("pleamar alta", NARANJA))):
        x = X0 + i * 150
        c.punto(x, y - 5, color)
        c.texto(x + 12, y, nombre, 13)
    y += 22
    maximo = 0.6
    escala = (X1 - X0) / maximo
    filas = {}
    for f in efecto["frecuencias"]:
        filas.setdefault(f["lluvia_min_mm"], {})[f["pleamar_alta"]] = f
    alto_grupo = 58
    y_fin = y + alto_grupo * len(filas)
    for v in (0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6):
        x = X0 + v * escala
        c.linea(x, y - 4, x, y_fin - 8, REJILLA)
        c.texto(x, y_fin + 8, f"{round(v * 100)} %", 11, SUAVE, ancla="middle")
    for i, (mm, par) in enumerate(sorted(filas.items())):
        yy = y + i * alto_grupo
        c.texto(X0 - 12, yy + 22, f"lluvia ≥ {mm} mm", 14, ancla="end")
        for j, alta in enumerate((False, True)):
            f = par[alta]
            color = NARANJA if alta else AZUL
            ym = yy + 12 + j * 20
            c.linea(X0 + f["ic_inf"] * escala, ym, X0 + f["ic_sup"] * escala, ym, color, 2)
            c.punto(X0 + f["a"] / f["b"] * escala, ym, color)
            c.texto(X0 + f["ic_sup"] * escala + 8, ym + 4, f"{f['a']} de {f['b']} días", 12, SUAVE)
    lo, hi = efecto["ic95"]
    yy = y_fin + 34
    for linea in (
        "Con lluvia fuerte (≥ 40 mm), la pleamar alta coincide con más días con reportes, "
        "pero los intervalos se solapan.",
        f"En el modelo por día: +{num(efecto['coef_pleamar_por_m'], 2)} por metro de pleamar "
        f"(IC 95 % {num(lo, 2)} a +{num(hi, 2)}). Con estos datos, el efecto de la marea "
        "NO es concluyente.",
        "Falta lluvia por hora para saber si el pico de lluvia coincidió con la pleamar.",
    ):
        c.texto(30, yy, linea, 14)
        yy += 20
    return yy + 20


def construir(r: dict) -> str:
    v = r["variantes"]
    c = Lienzo()
    c.texto(30, 40, "¿Funciona el pronóstico experimental? Validación temporal", 24, peso=700)
    c.texto(
        30,
        66,
        f"Ajustado con datos hasta el {r['corte']} y congelado; evaluado con los "
        f"{r['dias_evaluacion']} días posteriores ({r['positivos_evaluacion']} zona-días con "
        f"reportes, {r['zonas']} zonas de 1 km).",
        13,
        SUAVE,
    )
    c.texto(30, 85, "Estimación experimental del proyecto, no oficial. «No reportado» no significa "
            "«no anegado».", 13, SUAVE)  # fmt: skip
    y = 130
    y = panel_barras(
        c, y, "1 · ¿Qué días vigilar?",
        "De cada 100 pares (un día con reportes, un día sin reportes), ¿en cuántos el modelo "
        "pone primero el día con reportes?",
        [
            ("solo historial de la zona", 100 * v["historial"]["auc_dia"], False),
            ("solo marea", 100 * v["solo_marea"]["auc_dia"], False),
            ("solo lluvia", 100 * v["solo_lluvia"]["auc_dia"], True),
            ("lluvia + marea + historial", 100 * v["completo"]["auc_dia"], True),
        ],
        100, ("azar", 50),
        ["La LLUVIA es la que distingue qué días habrá reportes. Agregar la marea no mejora "
         "este resultado."],
    )  # fmt: skip
    zonas = r["zonas"]
    y = panel_barras(
        c, y, "2 · ¿Qué zonas inspeccionar primero?",
        "De cada 100 zonas que sí tuvieron reportes, ¿cuántas estaban entre las 10 primeras de "
        "la lista de ese día?",
        [
            ("solo historial de la zona", 100 * v["historial"]["exhaustividad_10"], True),
            ("lluvia + marea + historial", 100 * v["completo"]["exhaustividad_10"], True),
        ],
        50, ("azar", 100 * 10 / zonas),
        [f"Elegir 10 de {zonas} zonas al azar encontraría ≈{num(100 * 10 / zonas)} de cada 100. "
         "La lista encuentra ≈4 veces más.",
         "Lo que ordena las zonas es su HISTORIAL: la lluvia y la marea son iguales para toda la "
         "ciudad en estos datos."],
    )  # fmt: skip
    y = panel_marea(c, y, r["efecto_marea"])
    return c.svg(int(y))


def main() -> int:
    if not ENTRADA.exists():
        print(f"Falta {ENTRADA}: ejecute antes scripts/entrenar_pronostico.py")
        return 1
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    SALIDA.write_text(construir(json.loads(ENTRADA.read_text("utf-8"))), "utf-8")
    print(f"Infografía: {SALIDA.relative_to(RAIZ)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
