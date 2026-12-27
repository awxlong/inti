"""Borradores de «plan de vigilancia» para uso interno, con revisión humana y aprendizaje.

Flujo (parecido a cómo se evalúan modelos de lenguaje con personas):

1. La lista priorizada de zonas sale de `analisis/pronostico.py`, no del modelo de lenguaje.
2. Se generan dos borradores: uno por reglas (catálogo + condiciones) y otro con el modelo local
   (o dos del modelo con distinta temperatura). Ambos solo pueden usar acciones del catálogo
   cerrado `datos/referencia/acciones_vigilancia.yaml` y zonas de la lista.
3. Una persona los compara a ciegas (A/B), puntúa criterios y, si quiere, escribe la versión
   corregida. Después del evento registra si cada acción se hizo y si sirvió.
4. El sistema aprende de tres formas, sin reentrenar nada a escondidas:
   - pesos por acción (media de una Beta con éxitos y fracasos) que reordenan el catálogo;
   - las mejores versiones corregidas se usan como ejemplos en la instrucción del modelo;
   - las comparaciones se exportan como pares de preferencia (JSONL) para un ajuste futuro
     del modelo local (p. ej., DPO con LoRA), documentado pero no automático.

Límites (CLAUDE.md §2): sin alertas, sin «evacuar», sin «zona segura», sin rutas ni
transitabilidad, sin porcentajes. Todo texto del modelo pasa por un filtro y por la persona.
"""

from __future__ import annotations

import json
import random
import re
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

import duckdb
import yaml

from guayaquil_resiliente import llm_local
from guayaquil_resiliente.configuracion import PROCESADOS, REFERENCIA, ZONA_HORARIA

RUTA_CATALOGO = REFERENCIA / "acciones_vigilancia.yaml"
RUTA_PLANES = PROCESADOS / "planes_vigilancia.duckdb"
VERSION_INSTRUCCION = "2026-12-23"
MAX_ZONAS_POR_ACCION = 8
MAX_ZONAS_MODELO = 10  # zonas que se pasan al modelo de lenguaje (respuestas más cortas y fiables)

TERMINOS_PROHIBIDOS = re.compile(
    r"evacu|alerta\s+roja|zona\s+segura|transitab|\bruta|desv[ií]|atravies|atravesar|"
    r"se\s+inundar[aá]|\d+\s*%|por\s*ciento|probabilidad",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Accion:
    id: str
    texto: str
    destinatario: str
    momento: str
    aplica_si: dict


def cargar_catalogo(ruta: Path = RUTA_CATALOGO) -> tuple[str, dict[str, Accion]]:
    datos = yaml.safe_load(ruta.read_text("utf-8"))
    acciones = {a["id"]: Accion(**a) for a in datos["acciones"]}
    return str(datos["version"]), acciones


@dataclass
class Plan:
    origen: str  # reglas | modelo_local
    acciones: list[dict] = field(default_factory=list)  # id_accion, zonas, justificacion
    resumen: str = ""
    rechazos: list[str] = field(default_factory=list)  # lo que el filtro quitó (se muestra)

    def a_dict(self) -> dict:
        return asdict(self)


def texto_plan(plan: Plan | dict, catalogo: dict[str, Accion], contexto: dict) -> str:
    """Versión legible (Markdown) de un plan, para mostrar y para editar."""
    p = plan if isinstance(plan, dict) else plan.a_dict()
    nombres = {z["zona"]: z["nombre"] for z in contexto["zonas"]}
    lineas = [p.get("resumen") or "", ""]
    for i, a in enumerate(p["acciones"], 1):
        acc = catalogo[a["id_accion"]]
        lineas.append(f"{i}. **{acc.texto}** ({acc.destinatario}; {acc.momento})")
        if a.get("zonas"):
            lineas.append("   Zonas: " + "; ".join(nombres.get(z, z) for z in a["zonas"]))
        if a.get("justificacion"):
            lineas.append(f"   Por qué: {a['justificacion']}")
    return "\n".join(lineas).strip()


# ---------------------------------------------------------------------- generación
def _aplica(accion: Accion, ctx: dict) -> bool:
    c = accion.aplica_si or {}
    if c.get("siempre"):
        return True
    ok = True
    if "lluvia_min_mm" in c:
        ok &= (ctx.get("lluvia_mm") or 0) >= c["lluvia_min_mm"]
    if "pleamar_min_m" in c:
        ok &= (ctx.get("pleamar_m") or 0) >= c["pleamar_min_m"]
    if "zonas_min" in c:
        ok &= len(ctx["zonas"]) >= c["zonas_min"]
    return bool(ok)


def _evidencia(z: dict) -> str:
    previos = f"{z.get('n_dias', 0)} días con reportes desde 2011"
    if z.get("b"):
        return (f"{z['nombre']}: {previos}; reportada en {z['a']} de {z['b']} días con "
                "condiciones similares")  # fmt: skip
    return f"{z['nombre']}: {previos}"


def plan_por_reglas(ctx: dict, catalogo: dict[str, Accion], pesos: dict | None = None) -> Plan:
    pesos = pesos or {}
    aplicables = [a for a in catalogo.values() if _aplica(a, ctx)]
    aplicables.sort(key=lambda a: -pesos.get(a.id, 0.5))
    zonas = [z["zona"] for z in ctx["zonas"][:MAX_ZONAS_POR_ACCION]]
    acciones = []
    for a in aplicables:
        con_zonas = a.id not in ("difundir_solo_oficial", "registrar_resultado")
        acciones.append(
            {
                "id_accion": a.id,
                "zonas": zonas[:5] if a.id == "consultar_equipos_bombeo" else (zonas if con_zonas
                                                                              else []),
                "justificacion": _evidencia(ctx["zonas"][0]) if con_zonas and ctx["zonas"] else "",
            }
        )  # fmt: skip
    resumen = (
        f"Borrador para el {ctx['fecha']}: lluvia pronosticada {ctx['lluvia_mm']:g} mm (fuente: "
        f"{ctx.get('fuente_pronostico') or 'pronóstico oficial'}) y pleamar de "
        f"{ctx['pleamar_m']:.2f} m"
        + (f" a las {ctx['hora_pleamar']}" if ctx.get("hora_pleamar") else "")
        + ". Lista de zonas según el historial del inventario (estimación experimental)."
    )
    return Plan("reglas", acciones, resumen)


SISTEMA = """Eres un asistente que redacta BORRADORES INTERNOS de planes de vigilancia ante lluvias
en Guayaquil para personal técnico. Una persona revisará todo antes de usarlo.

Reglas obligatorias:
- Usa SOLO acciones del CATÁLOGO, por su "id". No inventes acciones.
- Usa SOLO zonas de la LISTA, por su "zona". No inventes lugares.
- Justifica con la evidencia dada (reportes previos «a de b días»), sin exagerar.
- Prohibido: emitir alertas, ordenar evacuar, declarar zonas seguras, sugerir rutas o decir que
  una calle es transitable, afirmar que una zona se inundará, dar porcentajes o probabilidades.
- Escribe en español, frases cortas.
Responde SOLO con JSON:
{"resumen": "...", "acciones": [{"id_accion": "...", "zonas": ["..."], "justificacion": "..."}]}"""


def instruccion_usuario(ctx: dict, catalogo: dict[str, Accion], pesos: dict, ejemplos: list) -> str:
    orden = sorted(catalogo.values(), key=lambda a: -pesos.get(a.id, 0.5))
    cat = [
        {"id": a.id, "texto": a.texto, "momento": a.momento,
         "valoracion_previa": round(pesos.get(a.id, 0.5), 2)}
        for a in orden
    ]  # fmt: skip
    lista = [
        {"zona": z["zona"], "nombre": z["nombre"], "orden": z["orden"], "evidencia": _evidencia(z)}
        for z in ctx["zonas"][:MAX_ZONAS_MODELO]
    ]
    partes = [
        "CONDICIONES: "
        + json.dumps(
            {k: ctx.get(k) for k in ("fecha", "lluvia_mm", "fuente_pronostico", "pleamar_m",
                                     "hora_pleamar")},
            ensure_ascii=False,
        ),
        "CATÁLOGO (valoracion_previa = qué tan útil la consideraron las personas revisoras):\n"
        + json.dumps(cat, ensure_ascii=False),
        "LISTA DE ZONAS (ya priorizada; no la reordenes):\n"
        + json.dumps(lista, ensure_ascii=False),
    ]  # fmt: skip
    for i, e in enumerate(ejemplos, 1):
        partes.append(f"EJEMPLO APROBADO {i} (versión corregida por una persona):\n{e}")
    return "\n\n".join(partes)


def validar_plan(datos: dict, ctx: dict, catalogo: dict[str, Accion], origen: str) -> Plan:
    """Filtra lo que viola el catálogo, la lista o los límites. Nada se corrige en silencio."""
    plan = Plan(origen)
    validas = {z["zona"] for z in ctx["zonas"]}
    resumen = str(datos.get("resumen") or "")
    if TERMINOS_PROHIBIDOS.search(resumen):
        plan.rechazos.append(f"Resumen eliminado por usar términos no permitidos: «{resumen}»")
        resumen = ""
    plan.resumen = resumen
    vistas = set()
    for a in datos.get("acciones") or []:
        if not isinstance(a, dict):
            continue
        ida = str(a.get("id_accion") or "")
        if ida not in catalogo:
            plan.rechazos.append(f"Acción fuera del catálogo descartada: «{ida}»")
            continue
        if ida in vistas:
            continue
        vistas.add(ida)
        zonas = [str(z) for z in (a.get("zonas") or [])]
        inventadas = [z for z in zonas if z not in validas]
        if inventadas:
            plan.rechazos.append(f"Zonas que no están en la lista, quitadas: {inventadas}")
        justificacion = str(a.get("justificacion") or "")
        if TERMINOS_PROHIBIDOS.search(justificacion):
            plan.rechazos.append(
                f"Justificación eliminada (términos no permitidos): «{justificacion}»"
            )
            justificacion = ""
        plan.acciones.append(
            {
                "id_accion": ida,
                "zonas": [z for z in zonas if z in validas][:MAX_ZONAS_POR_ACCION],
                "justificacion": justificacion,
            }
        )
    return plan


def plan_con_modelo(
    ctx: dict,
    catalogo: dict[str, Accion],
    pesos: dict | None = None,
    ejemplos: list | None = None,
    temperatura: float = 0.3,
) -> Plan:
    """Lanza llm_local.ErrorLLM si el modelo local no está disponible."""
    datos = llm_local.chat_json(
        SISTEMA,
        instruccion_usuario(ctx, catalogo, pesos or {}, ejemplos or []),
        temperatura,
        max_tokens=3000,
    )
    return validar_plan(datos, ctx, catalogo, "modelo_local")


def generar_par(
    ctx: dict, catalogo: dict[str, Accion], registro: RegistroPlanes | None = None, semilla=None
) -> tuple[Plan, Plan | None, str | None]:
    """(A, B, nota). El orden se baraja para comparar a ciegas. B es None si no hay modelo."""
    pesos = registro.pesos_acciones() if registro else {}
    ejemplos = registro.ejemplos(ctx, catalogo) if registro else []
    reglas = plan_por_reglas(ctx, catalogo, pesos)
    try:
        modelo = plan_con_modelo(ctx, catalogo, pesos, ejemplos)
    except llm_local.ErrorLLM as error:
        return reglas, None, f"{error} Solo se muestra el borrador por reglas."
    par = [reglas, modelo]
    random.Random(semilla).shuffle(par)
    return par[0], par[1], None


# ---------------------------------------------------------------------- retroalimentación
_DDL = """
CREATE TABLE IF NOT EXISTS comparacion (
    id               VARCHAR PRIMARY KEY,
    fecha_creacion   TIMESTAMPTZ NOT NULL,
    fecha_objetivo   DATE NOT NULL,
    contexto         VARCHAR NOT NULL,
    plan_a           VARCHAR NOT NULL,
    plan_b           VARCHAR,
    preferido        VARCHAR NOT NULL,   -- A | B | empate | ninguno | unico
    calificaciones   VARCHAR NOT NULL,   -- {criterio: 1-5}
    edicion          VARCHAR,            -- versión corregida por la persona
    comentario       VARCHAR,
    version_catalogo VARCHAR NOT NULL,
    version_instruccion VARCHAR NOT NULL
);
CREATE TABLE IF NOT EXISTS resultado (
    id_comparacion   VARCHAR NOT NULL,
    id_accion        VARCHAR NOT NULL,
    ejecutada        VARCHAR NOT NULL,   -- si | no | no_se
    util             VARCHAR NOT NULL,   -- si | no | no_se
    fecha_registro   TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (id_comparacion, id_accion)
);
CREATE TABLE IF NOT EXISTS resultado_zonas (
    id_comparacion   VARCHAR PRIMARY KEY,
    zonas_anegadas   VARCHAR NOT NULL,   -- con fuente, según la persona
    comentario       VARCHAR,
    fecha_registro   TIMESTAMPTZ NOT NULL
);
"""
PREFERENCIAS = {"A", "B", "empate", "ninguno", "unico"}
CRITERIOS = ("util", "basado_en_evidencia", "respeta_limites", "claro")


class RegistroPlanes:
    def __init__(self, ruta: Path = RUTA_PLANES):
        ruta.parent.mkdir(parents=True, exist_ok=True)
        self._con = duckdb.connect(str(ruta))
        self._con.execute("SET TimeZone = 'America/Guayaquil'")
        self._con.execute(_DDL)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self._con.close()

    def guardar_comparacion(
        self,
        ctx: dict,
        plan_a: Plan,
        plan_b: Plan | None,
        preferido: str,
        calificaciones: dict,
        version_catalogo: str,
        edicion: str | None = None,
        comentario: str | None = None,
        ident: str | None = None,
        fecha_creacion: datetime | None = None,
    ) -> str:
        """Guarda una comparación. `ident` y `fecha_creacion` sirven para importar evaluaciones
        hechas en el sitio (`scripts/importar_evaluaciones_sitio.py`)."""
        if preferido not in PREFERENCIAS:
            raise ValueError(f"Preferencia inválida: {preferido}")
        for k, v in calificaciones.items():
            if k not in CRITERIOS or not 1 <= int(v) <= 5:
                raise ValueError(f"Calificación inválida: {k}={v}")
        for texto in (edicion, comentario):
            if texto and TERMINOS_PROHIBIDOS.search(texto):
                raise ValueError(
                    "La versión corregida o el comentario usan términos no permitidos "
                    "(alertas, evacuación, rutas, porcentajes…). Reformule."
                )
        ident = ident or str(uuid.uuid4())
        self._con.execute(
            "INSERT INTO comparacion VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [ident, fecha_creacion or datetime.now(ZONA_HORARIA), ctx["fecha"],
             json.dumps(ctx, ensure_ascii=False),
             json.dumps(plan_a.a_dict(), ensure_ascii=False),
             json.dumps(plan_b.a_dict(), ensure_ascii=False) if plan_b else None,
             preferido, json.dumps(calificaciones), (edicion or "").strip() or None,
             (comentario or "").strip() or None, version_catalogo, VERSION_INSTRUCCION],
        )  # fmt: skip
        return ident

    def guardar_resultado(
        self, ident: str, acciones: dict[str, tuple[str, str]], zonas_anegadas: list[str],
        comentario: str | None = None,
    ) -> None:  # fmt: skip
        ahora = datetime.now(ZONA_HORARIA)
        for ida, (ejecutada, util) in acciones.items():
            if ejecutada not in ("si", "no", "no_se") or util not in ("si", "no", "no_se"):
                raise ValueError("Use si / no / no_se.")
            self._con.execute(
                "INSERT OR REPLACE INTO resultado VALUES (?, ?, ?, ?, ?)",
                [ident, ida, ejecutada, util, ahora],
            )
        self._con.execute(
            "INSERT OR REPLACE INTO resultado_zonas VALUES (?, ?, ?, ?)",
            [ident, json.dumps(zonas_anegadas), comentario, ahora],
        )

    def comparaciones(self) -> list[dict]:
        filas = self._con.execute(
            "SELECT id, fecha_objetivo, contexto, plan_a, plan_b, preferido, calificaciones, "
            "edicion, comentario FROM comparacion ORDER BY fecha_creacion"
        ).fetchall()
        claves = ("id", "fecha_objetivo", "contexto", "plan_a", "plan_b", "preferido",
                  "calificaciones", "edicion", "comentario")  # fmt: skip
        salida = []
        for f in filas:
            d = dict(zip(claves, f, strict=True))
            for k in ("contexto", "plan_a", "plan_b", "calificaciones"):
                d[k] = json.loads(d[k]) if d[k] else None
            salida.append(d)
        return salida

    def pendientes_de_resultado(self, hoy) -> list[dict]:
        hechos = {f[0] for f in self._con.execute("SELECT id_comparacion FROM resultado_zonas")
                  .fetchall()}  # fmt: skip
        return [c for c in self.comparaciones()
                if c["id"] not in hechos and c["fecha_objetivo"] <= hoy]  # fmt: skip

    def elegido(self, c: dict) -> dict | None:
        if c["preferido"] in ("A", "unico"):
            return c["plan_a"]
        if c["preferido"] == "B":
            return c["plan_b"]
        return None

    def existe(self, ident: str) -> bool:
        return bool(
            self._con.execute("SELECT count(*) FROM comparacion WHERE id = ?", [ident]).fetchone()[
                0
            ]
        )

    def pesos_acciones(self) -> dict[str, float]:
        """Media posterior Beta(1 + éxitos, 1 + fracasos) por acción.

        Éxitos: «sirvió» tras el evento (peso 1) y estar en el plan preferido (peso 0,5).
        Fracasos: «no sirvió» (peso 1) y estar solo en el plan rechazado (peso 0,5).
        """
        exitos, fracasos = self.conteos_acciones()
        return {
            k: (1 + exitos.get(k, 0)) / (2 + exitos.get(k, 0) + fracasos.get(k, 0))
            for k in set(exitos) | set(fracasos)
        }

    def conteos_acciones(self) -> tuple[dict[str, float], dict[str, float]]:
        """(éxitos, fracasos) por acción, con los pesos descritos en `pesos_acciones`."""
        exitos: dict[str, float] = {}
        fracasos: dict[str, float] = {}
        for ida, util in self._con.execute("SELECT id_accion, util FROM resultado").fetchall():
            if util == "si":
                exitos[ida] = exitos.get(ida, 0) + 1
            elif util == "no":
                fracasos[ida] = fracasos.get(ida, 0) + 1
        for c in self.comparaciones():
            if c["preferido"] not in ("A", "B") or not c["plan_b"]:
                continue
            ganador = c["plan_a"] if c["preferido"] == "A" else c["plan_b"]
            perdedor = c["plan_b"] if c["preferido"] == "A" else c["plan_a"]
            g = {a["id_accion"] for a in ganador["acciones"]}
            p = {a["id_accion"] for a in perdedor["acciones"]}
            for ida in g:
                exitos[ida] = exitos.get(ida, 0) + 0.5
            for ida in p - g:
                fracasos[ida] = fracasos.get(ida, 0) + 0.5
        return exitos, fracasos

    def ejemplos(self, ctx: dict, catalogo: dict[str, Accion], n: int = 2) -> list[str]:
        """Versiones corregidas (o elegidas) con mejor puntuación de «útil», las más recientes."""
        candidatos = []
        for c in self.comparaciones():
            texto = c["edicion"]
            if not texto:
                elegido = self.elegido(c)
                if not elegido:
                    continue
                texto = texto_plan(elegido, catalogo, c["contexto"])
            util = (c["calificaciones"] or {}).get("util", 3)
            if util >= 4:
                candidatos.append((util, str(c["fecha_objetivo"]), texto))
        candidatos.sort(reverse=True)
        return [t for _, _, t in candidatos[:n]]

    def resumen_semanal(self, hoy, dias: int = 7) -> dict:
        """Lo que la retroalimentación humana enseñó en la última semana, y lo que falta.

        Es lo que muestra el ciclo semanal (`scripts/ciclo_semanal_plan.py`): cuántas
        comparaciones nuevas hubo, cuántos planes esperan su resultado tras el evento y cómo
        quedaron los pesos de las acciones. No reentrena el modelo de lenguaje.
        """
        from datetime import timedelta

        desde = hoy - timedelta(days=dias)
        filas = self._con.execute(
            "SELECT preferido, CAST(fecha_creacion AS DATE) FROM comparacion"
        ).fetchall()
        nuevas = [p for p, f in filas if f > desde]
        pesos = self.pesos_acciones()
        orden = sorted(pesos.items(), key=lambda kv: kv[1], reverse=True)
        return {
            "fecha": str(hoy),
            "comparaciones_totales": len(filas),
            "comparaciones_semana": len(nuevas),
            "preferencias_semana": {p: nuevas.count(p) for p in sorted(set(nuevas))},
            "pares_preferencia": sum(1 for p, _ in filas if p in ("A", "B")),
            "planes_sin_resultado": len(self.pendientes_de_resultado(hoy)),
            "acciones_mejor_valoradas": [
                {"id_accion": k, "peso": round(v, 3)} for k, v in orden[:5]
            ],
            "acciones_peor_valoradas": [
                {"id_accion": k, "peso": round(v, 3)} for k, v in orden[::-1][:5] if v < 0.5
            ],
        }

    def exportar_preferencias(self, ruta: Path, catalogo: dict[str, Accion]) -> int:
        """Pares (instrucción, elegido, rechazado) en JSONL para un ajuste futuro (DPO)."""
        n = 0
        with ruta.open("w", encoding="utf-8") as f:
            for c in self.comparaciones():
                if c["preferido"] not in ("A", "B") or not c["plan_b"]:
                    continue
                ctx = c["contexto"]
                gan = c["plan_a"] if c["preferido"] == "A" else c["plan_b"]
                per = c["plan_b"] if c["preferido"] == "A" else c["plan_a"]
                elegido = c["edicion"] or texto_plan(gan, catalogo, ctx)
                fila = {
                    "prompt": SISTEMA + "\n\n" + instruccion_usuario(ctx, catalogo, {}, []),
                    "chosen": elegido,
                    "rejected": texto_plan(per, catalogo, ctx),
                }
                f.write(json.dumps(fila, ensure_ascii=False) + "\n")
                n += 1
        return n
