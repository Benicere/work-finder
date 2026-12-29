"""Radar de ofertas: entrada de la PC.

    python radar.py demo             ejemplo local sin red, IA ni perfil personal
    python radar.py ciclo            lo corre la tarea programada cada minuto (rápido)
    python radar.py calibrar         pipeline completo sobre una muestra real, sin ventanas -> exports/
    python radar.py lista            ofertas en la lista (remoto, buen puntaje, sin ventana)
    python radar.py estado           resumen: cola, ventanas de hoy, guardián de recursos
    python radar.py exportar-filtro  arma data/radar/filtro.json para copiar al VPS
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

# pythonw no tiene consola: el logging (rich) necesita un stdout donde escribir.
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115

from dotenv import load_dotenv

from src.settings import DATA_DIR, ROOT_DIR  # solo rutas: el entorno se lee después (get_settings)

load_dotenv(ROOT_DIR / ".env")

from src.logging_config import get_logger  # noqa: E402
from src.radar import demo, perfil, puntaje, recursos  # noqa: E402
from src.radar.almacen import Almacen  # noqa: E402
from src.radar.config import RadarConfig  # noqa: E402
from src.radar.motor import Motor  # noqa: E402
from src.radar.util import escribir_json_atomico  # noqa: E402

log = get_logger("radar")


class Candado:
    """Candado de archivo no bloqueante (que no corran dos ciclos a la vez)."""

    def __init__(self, ruta: Path):
        self.ruta, self.fh = ruta, None

    def __enter__(self):
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        self.fh = open(self.ruta, "a+")  # noqa: SIM115
        try:
            if sys.platform == "win32":
                import msvcrt
                self.fh.seek(0)
                msvcrt.locking(self.fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.fh.close()
            self.fh = None
        return self.fh is not None

    def __exit__(self, *exc):
        if self.fh:
            self.fh.close()


def armar(mostrar: bool = True, cfg: RadarConfig | None = None) -> tuple[RadarConfig, Motor]:
    cfg = cfg or RadarConfig.from_env()
    p = perfil.cargar()
    if p.umbral and not os.getenv("WF_UMBRAL"):
        import dataclasses
        cfg = dataclasses.replace(cfg, umbral=max(cfg.umbral, p.umbral))
    return cfg, Motor(cfg, p, Almacen(cfg.datos / "radar.db"), mostrar_ventanas=mostrar)


def cmd_ciclo(_args) -> None:
    cfg = RadarConfig.from_env()
    # El candado va antes de armar(): si ya hay un ciclo corriendo, no se carga perfil ni base.
    with Candado(cfg.datos / "ciclo.lock") as libre:
        if not libre:
            return
        cfg, m = armar(cfg=cfg)
        m.aplicar_acciones()
        try:
            st = m.traer_vps()
            if st:
                log.info("VPS: %s", dict(st))
        except Exception as e:  # sin VPS el resto sigue (ventana, IA)
            log.warning("VPS: %s", e)
        # Un solo plazo para las tres fases: lo que una no usa queda para las siguientes. Decide si
        # empieza otra llamada a la IA; la que está en curso no se corta y puede terminar tarde.
        mitad = cfg.segundos_ia_por_ciclo / 2
        fin = m.reloj() + cfg.segundos_ia_por_ciclo
        m.evaluar(mitad)              # primero lo que puede abrir ventana
        m.mostrar()                   # la ventana sale YA
        m.completar_textos(min(mitad, fin - m.reloj()))   # resumen y mensaje para el reclutador, después
        m.evaluar(fin - m.reloj())
        m.mostrar()


def cmd_calibrar(args) -> None:
    from src.radar.calibracion import FUENTES_API, calibrar

    cfg, m = armar(mostrar=False)
    if args.fuentes is None:
        fuentes = list(FUENTES_API)
    else:
        fuentes = [f for f in args.fuentes.split(",") if f]
    with Candado(DATA_DIR / "feeds" / "calibrar.lock") as libre:
        if not libre:
            print("Ya hay una calibración en curso.")
            return
        ruta = calibrar(cfg, m.perfil, fuentes, not args.sin_ia, args.max_ia)
    print(f"Informe: {ruta}")


def cmd_lista(args) -> None:
    _, m = armar(mostrar=False)
    for o in m.db.buscar("destino IN ('lista', 'ventana')", orden="encontrado DESC", limite=args.n):
        print(f"{o['puntaje']:>3}  {o['estado']:<14} {o['titulo'][:60]} — {o['empresa'][:30]} ({o['fuente']})\n"
              f"     {(o['jornada'] or {}).get('etiqueta', '')} · {o['url']}")


def cmd_estado(_args) -> None:
    cfg, m = armar(mostrar=False)
    from collections import Counter

    from src.radar.motor import hoy

    filas = m.db.buscar(limite=100000)
    plan, med = recursos.plan_actual(cfg)
    print(json.dumps({
        "perfil": m.perfil.origen,
        "destinos": Counter(o["destino"] for o in filas),
        "ventanas_hoy": m.db.ventanas_hoy(hoy()),
        "aprendido": m.db.aprendido(),
        "vps": cfg.vps or "(sin configurar: WF_VPS)",
        "guardian": {"modo": plan.modo, "motivo": plan.motivo, "options": plan.options,
                     "keep_alive": plan.keep_alive, "timeout": plan.timeout,
                     "vram": [med.vram_usada_mb, med.vram_total_mb], "ram": [round(med.ram_usada_mb), round(med.ram_total_mb)],
                     "partida": med.partida, "pantalla_completa": med.pantalla_completa},
    }, indent=1, ensure_ascii=False, default=str))


def cmd_exportar_filtro(_args) -> None:
    cfg, m = armar(mostrar=False)
    datos = puntaje.filtro_cfg(m.perfil, m.db.aprendido(), m.max_anios)
    datos["palabras_fuertes"] = puntaje.palabras_fuertes(m.perfil)
    ruta = cfg.datos / "filtro.json"
    escribir_json_atomico(ruta, datos)
    print(f"Listo: {ruta}  (copialo a ~/work-finder/filtro.json del VPS)")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="Radar de ofertas (PC)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("demo", help="ejemplo local con ofertas ficticias").set_defaults(f=demo.mostrar)
    sub.add_parser("ciclo").set_defaults(f=cmd_ciclo)
    p = sub.add_parser("calibrar")
    p.add_argument("--fuentes", default=None,
                   help="separadas por coma (por defecto, todas las del VPS); vacío = ninguna")
    p.add_argument("--max-ia", type=int, default=8)
    p.add_argument("--sin-ia", action="store_true")
    p.set_defaults(f=cmd_calibrar)
    p = sub.add_parser("lista")
    p.add_argument("-n", type=int, default=30)
    p.set_defaults(f=cmd_lista)
    sub.add_parser("estado").set_defaults(f=cmd_estado)
    sub.add_parser("exportar-filtro").set_defaults(f=cmd_exportar_filtro)
    args = ap.parse_args(argv)
    try:
        args.f(args)
    except Exception:
        log.exception("radar %s falló", args.cmd)
        raise


if __name__ == "__main__":
    main()
