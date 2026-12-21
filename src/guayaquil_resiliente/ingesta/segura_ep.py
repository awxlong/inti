"""Capas públicas de ArcGIS Online que alimentan el visor de riesgos de SEGURA EP.

Identificadas el 20-dic-2026 a partir de la configuración pública del visor
(ítem b8701ea0edba4f8fa188447aefab8087, acceso «public»). Se consultan en solo lectura por su
servicio REST, sin automatizar el visor. Ninguna declara licencia: uso local y análisis; no
redistribuir los datos crudos sin autorización de SEGURA EP.
"""

from __future__ import annotations

from dataclasses import dataclass

from guayaquil_resiliente.configuracion import ORIGINALES

BASE_SEGURA = "https://services1.arcgis.com/ESOnuLz5X3I3J4At/arcgis/rest/services"
BASE_SEGURA_2 = "https://services7.arcgis.com/NWWHhu45fOJtCgG3/arcgis/rest/services"
CARPETA_SEGURA = ORIGINALES / "segura_ep"


@dataclass(frozen=True)
class CapaSegura:
    nombre: str
    url_servicio: str  # FeatureServer
    capa_id: int
    atribucion: str
    uso: str


CAPAS_SEGURA: dict[str, CapaSegura] = {
    c.nombre: c
    for c in [
        CapaSegura(
            "eventos_inundaciones",
            f"{BASE_SEGURA}/Eventos_de_Inundaciones/FeatureServer",
            4,
            "SNGR, Sala Situacional GGRR - SEGURA EP",
            "inventario: reportes fechados de inundación 2011-2026",
        ),
        CapaSegura(
            "vias_inundables",
            f"{BASE_SEGURA}/V%C3%ADas_Inundables/FeatureServer",
            5,
            "Reportes de vías inundadas de ATM y GGRR - SEGURA EP",
            "contexto: tramos de vía reportados como inundables, con año",
        ),
        CapaSegura(
            "sitios_vulnerables_marea_alta",
            f"{BASE_SEGURA}/Sitios_vulnerables_por_marea_alta/FeatureServer",
            8,
            "GGRR - SEGURA EP, INTERAGUA y EMAPAG",
            "contexto: sitios vulnerables por marea alta",
        ),
        CapaSegura(
            "senaletica_amenaza_inundacion",
            f"{BASE_SEGURA}/Se%C3%B1al%C3%A9tica_Zona_de_Amenaza_por_Inundaci%C3%B3n/FeatureServer",
            7,
            "SEGURA EP y ATM (puntos señalizados como vulnerables a inundación)",
            "puntos críticos oficiales (CLAUDE.md §6.2); la ATM remite a este visor",
        ),
        CapaSegura(
            "puntos_vulnerables_basura_2025",
            f"{BASE_SEGURA_2}/Puntos_vulnerables_a_inundaciones_por_acumulacion_de_basura_2025/FeatureServer",
            1,
            "Visor de SEGURA EP (sin atribución declarada)",
            "contexto: puntos vulnerables por acumulación de basura",
        ),
    ]
}
