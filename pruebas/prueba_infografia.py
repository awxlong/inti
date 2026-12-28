"""Infografía del README: solo cifras agregadas, sin probabilidades del modelo."""

from __future__ import annotations

import importlib.util
import xml.etree.ElementTree as ET

from guayaquil_resiliente.configuracion import RAIZ

_spec = importlib.util.spec_from_file_location(
    "infografia_validacion", RAIZ / "scripts" / "infografia_validacion.py"
)
infografia = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(infografia)


def _variante(auc: float, exh: float) -> dict:
    return {"auc_dia": auc, "exhaustividad_10": exh}


def _resultados() -> dict:
    return {
        "corte": "2023-12-31", "dias_evaluacion": 100, "positivos_evaluacion": 20, "zonas": 50,
        "variantes": {
            "historial": _variante(0.5, 0.3), "solo_lluvia": _variante(0.9, 0.2),
            "solo_marea": _variante(0.6, 0.2), "completo": _variante(0.9, 0.3),
        },
        "efecto_marea": {
            "coef_pleamar_por_m": 0.3, "ic95": [-0.1, 0.8], "umbral_pleamar_alta_m": 4.36,
            "frecuencias": [
                {"lluvia_min_mm": 10, "pleamar_alta": alta, "a": 3, "b": 10, "ic_inf": 0.1,
                 "ic_sup": 0.6}
                for alta in (False, True)
            ],
        },
    }  # fmt: skip


def prueba_svg_valido_con_frecuencias_y_denominador():
    svg = infografia.construir(_resultados())
    raiz = ET.fromstring(svg)
    assert raiz.tag.endswith("svg")
    texto = " ".join(t.text or "" for t in raiz.iter() if t.tag.endswith("text"))
    assert "3 de 10 días" in texto
    assert "NO es concluyente" in texto
    assert "no oficial" in texto
    assert "probabilidad" not in texto.lower()
