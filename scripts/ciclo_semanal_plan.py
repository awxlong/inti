"""Ciclo semanal de retroalimentación del plan de vigilancia (uso interno).

Uso:
    uv run python scripts/ciclo_semanal_plan.py

Lo ejecuta cada semana la actualización automática. Hace tres cosas, sin reentrenar nada:
1. Exporta los pares de preferencia (A/B elegidos por personas) a
   `datos/procesados/preferencias_plan.jsonl`, listos para un ajuste futuro del modelo local.
2. Escribe `datos/procesados/resumen_plan_semanal.json`: comparaciones de la semana, planes que
   esperan su resultado tras el evento y acciones mejor y peor valoradas.
3. Avisa (vía la notificación de la actualización) si hay planes sin resultado: registrar qué
   sirvió después de cada evento es lo que más enseña al sistema.

Los pesos por acción y los ejemplos para el modelo se actualizan en el acto, con cada
evaluación; este ciclo solo los resume y deja listo el material para un ajuste manual.
"""

from __future__ import annotations

import json
from datetime import datetime

from guayaquil_resiliente.analisis import plan_vigilancia as pv
from guayaquil_resiliente.configuracion import PROCESADOS, ZONA_HORARIA

RUTA_RESUMEN = PROCESADOS / "resumen_plan_semanal.json"
RUTA_PREFERENCIAS = PROCESADOS / "preferencias_plan.jsonl"


def main() -> int:
    if not pv.RUTA_PLANES.exists():
        print("Aún no hay planes evaluados: nada que resumir.")
        return 0
    hoy = datetime.now(ZONA_HORARIA).date()
    _, catalogo = pv.cargar_catalogo()
    with pv.RegistroPlanes() as reg:
        resumen = reg.resumen_semanal(hoy)
        resumen["pares_exportados"] = reg.exportar_preferencias(RUTA_PREFERENCIAS, catalogo)
    RUTA_RESUMEN.write_text(json.dumps(resumen, ensure_ascii=False, indent=1), "utf-8")
    print(
        f"Semana al {hoy}: {resumen['comparaciones_semana']} comparaciones nuevas, "
        f"{resumen['pares_exportados']} pares de preferencia en total, "
        f"{resumen['planes_sin_resultado']} planes esperan su resultado."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
