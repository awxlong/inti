"""Control automático de la lluvia extraída de los boletines del INAMHI.

Cada fila de los boletines diarios recibe un `estado`:

- `valido_automatico`: pasó los controles; se usa sin intervención.
- `por_revisar`: algo es inusual (valor excepcional, estación nunca vista, boletín incompleto);
  aparece en la cola de revisión y no se usa hasta que una persona lo apruebe.
- `aprobado` / `descartado`: decisión humana, guardada en `revision_lluvia.json`.

No se corrige ningún valor: solo se marca. La «traza» (T) nunca se convierte en 0.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pandas as pd

from guayaquil_resiliente.configuracion import PROCESADOS, ZONA_HORARIA

RUTA_DECISIONES = PROCESADOS / "revision_lluvia.json"
MAXIMO_PLAUSIBLE_MM = 400.0  # por encima: casi seguro un error de lectura del PDF
EXCEPCIONAL_MM = 200.0  # posible pero excepcional en 24 h (el 1-nov-2026 hubo 233,6 mm)
FRACCION_MINIMA_ESTACIONES = 0.5  # boletín con menos de la mitad de estaciones habituales
DIAS_SIN_ACTUALIZAR = 3


def clave(fila: dict | pd.Series) -> str:
    return f"{pd.Timestamp(fila['inicio']).isoformat()}|{fila['estacion']}"


def leer_decisiones(ruta: Path = RUTA_DECISIONES) -> dict[str, dict]:
    return json.loads(ruta.read_text("utf-8")) if ruta.exists() else {}


def guardar_decision(
    k: str, estado: str, motivo: str | None = None, ruta: Path = RUTA_DECISIONES
) -> None:
    if estado not in ("aprobado", "descartado"):
        raise ValueError("estado debe ser «aprobado» o «descartado».")
    decisiones = leer_decisiones(ruta)
    decisiones[k] = {
        "estado": estado,
        "motivo": motivo,
        "fecha": datetime.now(ZONA_HORARIA).isoformat(timespec="seconds"),
    }
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(decisiones, ensure_ascii=False, indent=1), "utf-8")


def controlar_diarios(df: pd.DataFrame, decisiones: dict[str, dict] | None = None) -> pd.DataFrame:
    """Añade `estado` y `motivos` a las filas de los boletines diarios."""
    if df.empty:
        return df.assign(estado=pd.Series(dtype=str), motivos=pd.Series(dtype=str))
    decisiones = decisiones or {}
    df = df.sort_values("inicio", kind="stable").reset_index(drop=True)
    por_boletin = df.groupby("inicio")["estacion"].nunique()
    habitual = por_boletin.median()
    vistas: set[str] = set()
    estados, motivos = [], []
    for inicio, grupo in df.groupby("inicio", sort=True):
        incompleto = por_boletin[inicio] < FRACCION_MINIMA_ESTACIONES * habitual
        primer_boletin = not vistas
        for _, f in grupo.iterrows():
            m = []
            mm = f["precipitacion_mm"]
            if pd.notna(mm) and (mm < 0 or mm > MAXIMO_PLAUSIBLE_MM):
                m.append(f"valor imposible o casi imposible ({mm} mm en 24 h)")
            elif pd.notna(mm) and mm > EXCEPCIONAL_MM:
                m.append(f"valor excepcional ({mm} mm en 24 h): compruébelo en el PDF")
            if not primer_boletin and f["estacion"] not in vistas:
                m.append("estación que no aparecía en boletines anteriores")
            if incompleto:
                m.append(
                    f"el boletín trae {por_boletin[inicio]} estaciones (lo habitual: "
                    f"{habitual:.0f}); quizá se leyó mal el PDF"
                )
            d = decisiones.get(clave(f))
            if d:
                estados.append(d["estado"])
            else:
                estados.append("por_revisar" if m else "valido_automatico")
            motivos.append("; ".join(m))
        vistas.update(grupo["estacion"])
    # df ya está ordenado por inicio, así que los grupos recorren las filas en su orden.
    return df.assign(estado=estados, motivos=motivos)


def aviso_desactualizado(df: pd.DataFrame, hoy=None) -> str | None:
    """Mensaje si el último boletín diario archivado es demasiado antiguo."""
    if df.empty:
        return "Todavía no hay boletines diarios archivados."
    hoy = hoy or datetime.now(ZONA_HORARIA).date()
    ultimo = pd.Timestamp(df["fin"].max()).date()
    dias = (hoy - ultimo).days
    if dias > DIAS_SIN_ACTUALIZAR:
        return (
            f"El último boletín diario del INAMHI que publica su sitio termina el "
            f"{ultimo:%d-%m-%Y} ({dias} días). El INAMHI no lo ha actualizado; no es un "
            "fallo del proyecto."
        )
    return None
