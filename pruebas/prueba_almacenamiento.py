import pandas as pd
import pytest

from guayaquil_resiliente.inventario.almacenamiento import Almacen


@pytest.fixture
def almacen(tmp_path):
    with Almacen(tmp_path / "inventario.duckdb") as a:
        yield a


def prueba_guardar_y_leer_conserva_campos(almacen, crear_evento):
    original = crear_evento(profundidad_cm=30, notas="Boletín de las 14:00")
    almacen.guardar([original])
    [leido] = almacen.leer()
    assert leido.id_registro == original.id_registro
    assert leido.fecha_hora_corte == original.fecha_hora_corte
    assert leido.fecha_hora_corte.utcoffset() == original.fecha_hora_corte.utcoffset()
    assert leido.geometria.equals(original.geometria)
    assert leido.profundidad_cm == 30
    assert leido.tipo_ubicacion == original.tipo_ubicacion


def prueba_nulos_se_leen_como_none_y_no_como_cero(almacen, crear_evento):
    almacen.guardar(
        [
            crear_evento(
                geometria=None, tipo_ubicacion=None, precision_m=None, metodo_geocodificacion=None
            )
        ]
    )
    [leido] = almacen.leer()
    assert leido.profundidad_cm is None
    assert leido.precision_m is None
    assert leido.geometria is None
    assert leido.causa_mencionada is None


def prueba_guardar_dos_veces_no_duplica(almacen, crear_evento):
    r = crear_evento()
    almacen.guardar([r])
    almacen.guardar([r])
    assert almacen.contar() == 1


def prueba_exportacion_csv_solo_publicables_y_sin_notas(almacen, crear_evento, tmp_path):
    almacen.guardar(
        [
            crear_evento(notas="interna"),
            crear_evento(revisado_por_persona=False),
            crear_evento(
                geometria=None, tipo_ubicacion=None, precision_m=None, metodo_geocodificacion=None
            ),
        ]
    )
    df = pd.read_csv(almacen.exportar_csv(tmp_path / "inventario.csv"))
    assert len(df) == 1
    assert "notas" not in df.columns
    assert "revisado_por_persona" not in df.columns  # implícito: todo lo exportado está revisado
    assert -81 < df.loc[0, "longitud"] < -79 and -3 < df.loc[0, "latitud"] < -1
    assert df.loc[0, "fecha_hora_corte"].endswith("-05:00")


def prueba_exportacion_geoparquet_en_epsg_32717(almacen, crear_evento, tmp_path):
    import geopandas as gpd

    almacen.guardar([crear_evento()])
    gdf = gpd.read_parquet(almacen.exportar_geoparquet(tmp_path / "inv.parquet"))
    assert gdf.crs.to_epsg() == 32717
    assert len(gdf) == 1


def prueba_marcar_revisados(almacen, crear_evento):
    a, b = crear_evento(revisado_por_persona=False), crear_evento(revisado_por_persona=False)
    almacen.guardar([a, b])
    assert almacen.marcar_revisados([a.id_registro]) == 1
    assert almacen.marcar_revisados([a.id_registro]) == 0  # ya estaba
    estados = {r.id_registro: r.revisado_por_persona for r in almacen.leer()}
    assert estados == {a.id_registro: True, b.id_registro: False}


def prueba_migracion_de_base_antigua(tmp_path, crear_evento):
    import duckdb

    ruta = tmp_path / "antigua.duckdb"
    con = duckdb.connect(str(ruta))
    con.execute(
        "CREATE TABLE evento_anegacion (id_registro VARCHAR PRIMARY KEY, "
        "fecha_hora_corte TIMESTAMPTZ NOT NULL, toponimo_original VARCHAR NOT NULL, "
        "tipo_ubicacion VARCHAR, geometria_wkb BLOB, precision_m INTEGER, "
        "metodo_geocodificacion VARCHAR, institucion_informante VARCHAR NOT NULL, "
        "url_fuente VARCHAR NOT NULL, fecha_consulta DATE NOT NULL, "
        "tipo_fuente VARCHAR NOT NULL, profundidad_cm INTEGER, causa_mencionada VARCHAR, "
        "revisado_por_persona BOOLEAN NOT NULL, notas VARCHAR, id_boletin VARCHAR, "
        "licencia VARCHAR, calidad VARCHAR, fecha_ingesta TIMESTAMPTZ NOT NULL)"
    )
    con.close()
    with Almacen(ruta) as a:
        a.guardar([crear_evento()])
        assert a.leer()[0].resolucion_temporal == "hora"
