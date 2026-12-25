import json

import pandas as pd

from guayaquil_resiliente.aplicacion.exportar_sitio import exportar


def _leer_js(ruta):
    texto = ruta.read_text("utf-8")
    assert texto.startswith("window.GR_DATOS = ")
    return json.loads(texto[len("window.GR_DATOS = ") :].rstrip().rstrip(";"))


def prueba_modo_publicado_solo_revisados(tmp_path, crear_evento):
    regs = [crear_evento(), crear_evento(revisado_por_persona=False)]
    d = exportar(regs, borrador=False, carpeta=tmp_path)
    datos = _leer_js(tmp_path / "datos" / "datos.js")
    assert datos["modo"] == "publicado"
    assert datos["estadisticas"]["n_registros"] == 1
    assert "911" in datos["aviso"]
    assert d["descargas"]["n"] == 1


def prueba_borrador_incluye_sin_revisar_pero_descargas_no(tmp_path, crear_evento):
    regs = [
        crear_evento(revisado_por_persona=False),
        crear_evento(
            geometria=None, tipo_ubicacion=None, precision_m=None, metodo_geocodificacion=None
        ),
    ]
    exportar(regs, borrador=True, carpeta=tmp_path)
    datos = _leer_js(tmp_path / "datos" / "datos.js")
    assert datos["modo"] == "borrador"
    assert datos["estadisticas"]["n_registros"] == 2
    assert datos["estadisticas"]["n_sin_ubicacion"] == 1
    assert datos["puntos"][0]["registros"][0]["revisado"] is False
    assert datos["descargas"]["n"] == 0
    geo = json.loads((tmp_path / "descargas" / "inventario.geojson").read_text("utf-8"))
    assert geo["features"] == []


def prueba_descarga_csv_en_wgs84_sin_notas(tmp_path, crear_evento):
    exportar([crear_evento(notas="interna")], borrador=False, carpeta=tmp_path)
    df = pd.read_csv(tmp_path / "descargas" / "inventario.csv")
    assert "notas" not in df.columns
    assert -81 < df.longitud.iloc[0] < -79 and -3 < df.latitud.iloc[0] < -1


def prueba_descartados_nunca_se_exportan(tmp_path, crear_evento):
    r = crear_evento(descartado=True, motivo_descarte="Duplicado de otro registro")
    datos = exportar([r], borrador=True, carpeta=tmp_path)
    assert datos["estadisticas"]["n_registros"] == 0


def prueba_publicado_recorta_datos_de_terceros(crear_evento):
    # Error corregido: el modo publicado incluía la tabla completa del INOCAR y las series del
    # INAMHI, que no tienen autorización de redistribución (CLAUDE.md §11).
    from datetime import date

    from guayaquil_resiliente.aplicacion.exportar_sitio import recortar_para_publicar

    r = crear_evento(tipo_fuente="prensa")
    dia = r.fecha_hora_corte.date()
    hoy = date(2026, 12, 25)
    datos = {
        "mareas": {
            "disponible": True,
            "diario": [{"fecha": "2015-01-01"}, {"fecha": str(dia)}, {"fecha": "2026-12-26"}],
            "extremos": [{"t": "2015-01-01T03:00-05:00"}, {"t": f"{dia}T10:00-05:00"}],
        },
        "lluvia": {
            "diaria": [1],
            "mensual_boletin": [1],
            "mensual_historica": {},
            "imerg_diaria": {},
        },
    }
    d = recortar_para_publicar(datos, [r], hoy)
    assert [x["fecha"] for x in d["mareas"]["diario"]] == [str(dia), "2026-12-26"]
    assert [x["t"][:10] for x in d["mareas"]["extremos"]] == [str(dia)]
    assert set(d["lluvia"]) == {"imerg_diaria", "omitido"}  # sin series del INAMHI
