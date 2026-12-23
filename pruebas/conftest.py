"""Accesorios comunes de las pruebas. Todo es ficticio y sin red."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest
from shapely.geometry import Point

from guayaquil_resiliente.configuracion import ZONA_HORARIA
from guayaquil_resiliente.esquemas import EventoAnegacion

DATOS_FICTICIOS = Path(__file__).parent / "datos_ficticios"


@pytest.fixture
def datos_ficticios() -> Path:
    return DATOS_FICTICIOS


@pytest.fixture
def ayer() -> datetime:
    return (datetime.now(ZONA_HORARIA) - timedelta(days=1)).replace(microsecond=0)


@pytest.fixture
def crear_evento(ayer):
    def _crear(**cambios) -> EventoAnegacion:
        base = dict(
            fecha_hora_corte=ayer,
            toponimo_original="Sector Ficticio Alfa",
            institucion_informante="SEGURA EP",
            url_fuente="https://ejemplo.invalid/boletin/1",
            fecha_consulta=datetime.now(ZONA_HORARIA).date(),
            tipo_fuente="boletin_oficial",
            tipo_ubicacion="sector",
            geometria=Point(620000.0, 9760000.0),
            precision_m=800,
            metodo_geocodificacion="diccionario",
            revisado_por_persona=True,
        )
        base.update(cambios)
        return EventoAnegacion(**base)

    return _crear


@pytest.fixture
def almacen(tmp_path):
    from guayaquil_resiliente.inventario.almacenamiento import Almacen

    with Almacen(tmp_path / "inventario.duckdb") as a:
        yield a
