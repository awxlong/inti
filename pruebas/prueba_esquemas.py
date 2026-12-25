from datetime import UTC, datetime, timedelta

import pytest
from shapely.geometry import Point, Polygon

from guayaquil_resiliente.configuracion import ZONA_HORARIA
from guayaquil_resiliente.esquemas import (
    CausaMencionada,
    ErrorValidacion,
    TipoUbicacion,
    buscar_datos_personales,
)


def prueba_registro_valido_es_publicable(crear_evento):
    r = crear_evento()
    assert r.publicable
    assert r.tipo_ubicacion is TipoUbicacion.SECTOR
    assert r.fecha_hora_corte.tzinfo is not None


def prueba_fecha_sin_zona_horaria_se_rechaza(crear_evento, ayer):
    with pytest.raises(ErrorValidacion, match="zona horaria"):
        crear_evento(fecha_hora_corte=ayer.replace(tzinfo=None))


def prueba_zona_horaria_se_normaliza_a_guayaquil(crear_evento, ayer):
    en_utc = ayer.astimezone(UTC)
    r = crear_evento(fecha_hora_corte=en_utc)
    assert r.fecha_hora_corte.utcoffset() == timedelta(hours=-5)
    assert r.fecha_hora_corte == en_utc  # mismo instante


def prueba_fecha_futura_se_rechaza(crear_evento):
    manana = datetime.now(ZONA_HORARIA) + timedelta(days=1)
    with pytest.raises(ErrorValidacion, match="futuro"):
        crear_evento(fecha_hora_corte=manana)


@pytest.mark.parametrize("precision", [0, -50])
def prueba_precision_debe_ser_positiva(crear_evento, precision):
    with pytest.raises(ErrorValidacion, match="positiva"):
        crear_evento(precision_m=precision)


def prueba_profundidad_cero_se_rechaza_porque_nulo_no_es_cero(crear_evento):
    with pytest.raises(ErrorValidacion, match="None, nunca 0"):
        crear_evento(profundidad_cm=0)


def prueba_profundidad_imposible_se_rechaza(crear_evento):
    with pytest.raises(ErrorValidacion, match="fuera de rango"):
        crear_evento(profundidad_cm=1000)


def prueba_profundidad_desconocida_queda_none(crear_evento):
    assert crear_evento().profundidad_cm is None


def prueba_ubicacion_desconocida_es_valida_pero_no_publicable(crear_evento):
    r = crear_evento(
        geometria=None, tipo_ubicacion=None, precision_m=None, metodo_geocodificacion=None
    )
    assert not r.publicable
    assert "ubicación desconocida" in r.motivos_no_publicable()


def prueba_ubicacion_incompleta_se_rechaza(crear_evento):
    with pytest.raises(ErrorValidacion, match="incompleta"):
        crear_evento(precision_m=None)


def prueba_no_revisado_no_es_publicable(crear_evento):
    r = crear_evento(revisado_por_persona=False)
    assert not r.publicable


def prueba_coordenadas_en_grados_se_rechazan(crear_evento):
    with pytest.raises(ErrorValidacion, match="EPSG:4326"):
        crear_evento(geometria=Point(-79.89, -2.19))


def prueba_latitud_longitud_invertidas_se_rechazan(crear_evento):
    with pytest.raises(ErrorValidacion, match="fuera del cantón"):
        crear_evento(geometria=Point(9760000.0, 620000.0))


def prueba_poligono_invalido_se_rechaza(crear_evento):
    corbatin = Polygon([(620000, 9760000), (620100, 9760100), (620100, 9760000), (620000, 9760100)])
    with pytest.raises(ErrorValidacion, match="inválida"):
        crear_evento(geometria=corbatin)


def prueba_url_obligatoria(crear_evento):
    with pytest.raises(ErrorValidacion, match="url_fuente"):
        crear_evento(url_fuente="boletín de ayer")


def prueba_enum_invalido_lista_valores_permitidos(crear_evento):
    with pytest.raises(ErrorValidacion, match="Permitidos"):
        crear_evento(causa_mencionada="aguacero")
    assert crear_evento(causa_mencionada="marea").causa_mencionada is CausaMencionada.MAREA


@pytest.mark.parametrize(
    "texto",
    [
        "Reportado por vecino 0991234567",
        "contacto: alguien@correo.com",
        "según @usuario_particular",
    ],
)
def prueba_datos_personales_se_rechazan(crear_evento, texto):
    with pytest.raises(ErrorValidacion, match="datos personales"):
        crear_evento(notas=texto)


def prueba_cuenta_institucional_si_se_permite():
    assert buscar_datos_personales("Publicado por @segura_ep a las 14:00") == []
    assert buscar_datos_personales("Av. 9 de Octubre y Calle 40") == []


def prueba_resolucion_dia_exige_medianoche(crear_evento, ayer):
    from guayaquil_resiliente.esquemas import ResolucionTemporal

    medianoche = ayer.replace(hour=0, minute=0, second=0)
    r = crear_evento(fecha_hora_corte=medianoche, resolucion_temporal="dia")
    assert r.resolucion_temporal is ResolucionTemporal.DIA
    with pytest.raises(ErrorValidacion, match="00:00"):
        crear_evento(fecha_hora_corte=medianoche.replace(hour=14), resolucion_temporal="dia")


def prueba_capa_oficial_no_se_publica_sin_autorizacion(crear_evento):
    # Error corregido: un registro revisado de la capa pública de SEGURA EP era «publicable».
    r = crear_evento(tipo_fuente="capa_oficial_publica", revisado_por_persona=True)
    motivos = r.motivos_no_publicable(autorizados=frozenset())
    assert any("autoriza" in m for m in motivos)
    assert r.motivos_no_publicable(autorizados=frozenset({"capa_oficial_publica"})) == []
    assert crear_evento(tipo_fuente="prensa").motivos_no_publicable(frozenset()) == []


def prueba_autorizaciones_exigen_documento(tmp_path):
    from guayaquil_resiliente.configuracion import tipos_fuente_autorizados

    ruta = tmp_path / "aut.yaml"
    assert tipos_fuente_autorizados(ruta) == frozenset()  # sin archivo: ninguna
    ruta.write_text(
        "autorizaciones:\n"
        "  - tipo_fuente: capa_oficial_publica\n    documento: ''\n"
        "  - tipo_fuente: registro_oficial\n    documento: 'Oficio 123'\n",
        "utf-8",
    )
    assert tipos_fuente_autorizados(ruta) == frozenset({"registro_oficial"})
