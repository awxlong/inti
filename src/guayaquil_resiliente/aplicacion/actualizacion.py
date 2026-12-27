"""Actualización automática de todas las fuentes, con estado y aviso al usuario.

Cada paso se ejecuta como proceso aparte (si uno falla, los demás siguen) y solo cuando le toca
según su frecuencia. El resultado se guarda en `datos/procesados/estado_actualizacion.json`, que
la herramienta de revisión muestra, y se avisa con una notificación de macOS cuando hay algo que
requiere a una persona.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from guayaquil_resiliente import configuracion
from guayaquil_resiliente.configuracion import RAIZ, ZONA_HORARIA

TIEMPO_MAXIMO_PASO_S = 3 * 3600


def ruta_estado() -> Path:
    return configuracion.PROCESADOS / "estado_actualizacion.json"


def ruta_registros() -> Path:
    return RAIZ / "datos" / "registros"


@dataclass
class Paso:
    nombre: str
    argumentos: list[str]  # script y argumentos, relativos a la raíz del proyecto
    cada_horas: float
    descripcion: str
    codigos_omitido: tuple[int, ...] = ()  # códigos de salida que significan «no aplica»


def pasos_por_defecto(hoy=None) -> list[Paso]:
    hoy = hoy or datetime.now(ZONA_HORARIA).date()
    return [
        Paso(
            "inamhi",
            ["scripts/actualizar_inamhi.py"],
            4,
            "Boletines diario y mensual del INAMHI (el diario solo muestra el último día).",
        ),
        Paso(
            "inocar",
            [
                "scripts/descargar_mareas_inocar.py",
                "--desde",
                str(hoy - timedelta(days=10)),
                "--hasta",
                str(hoy + timedelta(days=400)),
            ],
            24 * 7,
            "Predicciones de marea nuevas del INOCAR.",
        ),
        Paso(
            "segura_ep",
            ["scripts/descargar_capas_segura_ep.py", "--capas", "eventos_inundaciones"],
            24 * 7,
            "Capa pública «Eventos de Inundaciones» de SEGURA EP.",
        ),
        Paso(
            "importar",
            ["scripts/importar_fuentes_publicas.py"],
            4,
            "Importación al inventario y verificación automática.",
        ),
        Paso(
            "imerg",
            [
                "scripts/actualizar_imerg.py",
                "--solo-diario",
                "--dias-recientes",
                "5",
                "--hilos",
                "3",
            ],
            12,
            "Lluvia satelital NASA IMERG (si hay credenciales).",
            codigos_omitido=(2,),
        ),
        Paso(
            "pronostico",
            ["scripts/entrenar_pronostico.py"],
            24 * 7,
            "Revalida y reentrena el pronóstico experimental (informe en documentacion/).",
        ),
        Paso(
            "contraste_mapas",
            ["scripts/contrastar_mapas_oficiales.py"],
            24 * 7,
            "Compara los reportes con el mapa oficial de vulnerabilidad a la fecha de corte.",
        ),
        Paso(
            "plan_semanal",
            ["scripts/ciclo_semanal_plan.py"],
            24 * 7,
            "Resume la retroalimentación humana del plan de vigilancia y exporta los pares A/B.",
        ),
        Paso(
            "sitio",
            ["scripts/exportar_sitio.py", "--borrador"],
            4,
            "Regenera el sitio local en modo borrador.",
        ),
    ]


def leer_estado() -> dict:
    ruta = ruta_estado()
    return json.loads(ruta.read_text("utf-8")) if ruta.exists() else {}


def toca(paso: Paso, estado: dict, ahora: datetime, forzar: bool = False) -> bool:
    if forzar:
        return True
    ultimo = estado.get("ultimo_exito", {}).get(paso.nombre)
    if not ultimo:
        return True
    return ahora - datetime.fromisoformat(ultimo) >= timedelta(hours=paso.cada_horas) - timedelta(
        minutes=10
    )


def ejecutar_paso(paso: Paso, registro) -> tuple[int, str]:  # pragma: no cover - subproceso
    try:
        r = subprocess.run(
            [sys.executable, *paso.argumentos],
            cwd=RAIZ,
            capture_output=True,
            text=True,
            # En Windows la salida se decodificaría con la página de códigos local (cp1252) y las
            # tildes llegarían rotas: se fuerza UTF-8 en el hijo y al leer.
            encoding="utf-8",
            errors="replace",
            env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
            timeout=TIEMPO_MAXIMO_PASO_S,
        )
    except subprocess.TimeoutExpired:
        return 124, "tiempo agotado"
    registro.write(f"\n=== {paso.nombre} ({' '.join(paso.argumentos)}) → {r.returncode}\n")
    registro.write(r.stdout[-20000:])
    registro.write(r.stderr[-20000:])
    lineas = [x for x in (r.stderr or r.stdout).strip().splitlines() if x.strip()]
    return r.returncode, (lineas[-1] if lineas else "")[:300]


def actualizar(
    pasos: list[Paso] | None = None,
    ejecutor: Callable[[Paso, object], tuple[int, str]] = ejecutar_paso,
    forzar: bool = False,
    ahora: datetime | None = None,
) -> dict:
    ahora = ahora or datetime.now(ZONA_HORARIA)
    pasos = pasos if pasos is not None else pasos_por_defecto(ahora.date())
    estado = leer_estado()
    ultimo_exito = dict(estado.get("ultimo_exito", {}))
    resultado = {"inicio": ahora.isoformat(timespec="seconds"), "pasos": []}
    ruta_registros().mkdir(parents=True, exist_ok=True)
    with open(
        ruta_registros() / f"actualizacion_{ahora:%Y-%m-%d}.log", "a", encoding="utf-8"
    ) as reg:
        reg.write(f"\n##### {ahora.isoformat(timespec='seconds')}\n")
        for paso in pasos:
            if not toca(paso, estado, ahora, forzar):
                continue
            codigo, mensaje = ejecutor(paso, reg)
            omitido = codigo in paso.codigos_omitido
            ok = codigo == 0 or omitido
            if codigo == 0:
                ultimo_exito[paso.nombre] = ahora.isoformat(timespec="seconds")
            resultado["pasos"].append(
                {
                    "nombre": paso.nombre,
                    "ok": ok,
                    "omitido": omitido,
                    "codigo": codigo,
                    "mensaje": mensaje,
                }
            )
    resultado["fin"] = datetime.now(ZONA_HORARIA).isoformat(timespec="seconds")
    resultado["ultimo_exito"] = ultimo_exito
    resultado["pendientes"] = contar_pendientes()
    resultado["pendientes_previos"] = estado.get("pendientes", {})
    ruta_estado().parent.mkdir(parents=True, exist_ok=True)
    ruta_estado().write_text(json.dumps(resultado, ensure_ascii=False, indent=1), "utf-8")
    return resultado


def contar_pendientes() -> dict:
    from guayaquil_resiliente.aplicacion.pagina_lluvia import filas_por_revisar
    from guayaquil_resiliente.aplicacion.pagina_revision import clasificar
    from guayaquil_resiliente.inventario.almacenamiento import Almacen

    planes = planes_sin_resultado()
    if not configuracion.RUTA_INVENTARIO.exists():
        return {"bloque": 0, "casos": 0, "lluvia": len(filas_por_revisar()), "planes": planes}
    with Almacen(configuracion.RUTA_INVENTARIO) as almacen:
        p = clasificar(almacen)
    return {
        "bloque": len(p.lote),
        "casos": len(p.casos),
        "lluvia": len(filas_por_revisar()),
        "planes": planes,
    }


def planes_sin_resultado() -> int:
    """Planes de vigilancia cuya fecha ya pasó y aún no tienen «qué sirvió» registrado."""
    from guayaquil_resiliente.analisis import plan_vigilancia as pv

    ruta = configuracion.PROCESADOS / pv.RUTA_PLANES.name
    if not ruta.exists():
        return 0
    with pv.RegistroPlanes(ruta) as reg:
        return len(reg.pendientes_de_resultado(datetime.now(ZONA_HORARIA).date()))


def texto_notificacion(resultado: dict) -> str | None:
    """Texto del aviso, o None si no hay nada nuevo (no se repite el mismo aviso)."""
    p = resultado.get("pendientes", {})
    fallos = [x["nombre"] for x in resultado.get("pasos", []) if not x["ok"]]
    if not fallos and p == resultado.get("pendientes_previos"):
        return None
    partes = []
    if p.get("casos"):
        partes.append(f"{p['casos']} casos para decidir")
    if p.get("bloque"):
        partes.append(f"{p['bloque']} registros para aprobar en bloque")
    if p.get("lluvia"):
        partes.append(f"{p['lluvia']} datos de lluvia por revisar")
    if p.get("planes"):
        partes.append(f"{p['planes']} planes de vigilancia esperan su resultado")
    if fallos:
        partes.append(f"fallaron: {', '.join(fallos)}")
    return "; ".join(partes) or None


def notificar(texto: str) -> None:  # pragma: no cover - depende del sistema
    """Aviso del sistema en macOS. En Windows y Linux el aviso queda en el registro y en la barra
    lateral de la herramienta («Estado de la actualización»)."""
    if sys.platform != "darwin":
        return
    seguro = texto.replace("\\", "").replace('"', "'")
    subprocess.run(
        [
            "osascript",
            "-e",
            f'display notification "{seguro}" with title "Inti" '
            'subtitle "Abra la herramienta de revisión"',
        ],
        check=False,
        timeout=30,
    )
