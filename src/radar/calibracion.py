"""Calibración: corre el pipeline completo sobre una muestra REAL, sin mostrar ventanas ni tocar
la base del radar, y deja un informe en exports/ (cuántos llegaron, cuántos pasaron cada etapa,
cuáles habrían abierto ventana y por qué)."""
from __future__ import annotations

import dataclasses
import tempfile
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from servidor import filtro
from src.radar import puntaje, recursos
from src.radar.almacen import Almacen
from src.radar.config import RadarConfig
from src.radar.motor import Motor
from src.radar.perfil import Perfil
from src.settings import EXPORTS_DIR
from src.sources import SOURCES, read_board

# Las fuentes del VPS, en un solo lugar (CONSULTAS del script del VPS).
FUENTES_API = SOURCES


def traer_fuentes(nombres) -> tuple[dict[str, list], dict[str, str]]:
    llegadas, errores = {}, {}
    for n in nombres:
        try:
            llegadas[n] = read_board(n)
        except Exception as e:  # una fuente caída no frena la calibración
            errores[n] = repr(e)[:200]
        time.sleep(1)
    return llegadas, errores


def _md(t) -> str:
    return str(t or "").replace("|", "/").replace("\n", " ").strip()


def calibrar(cfg: RadarConfig, perfil: Perfil, fuentes=FUENTES_API, usar_ia: bool = True, max_ia: int = 8) -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="radar_calib_"))
    cfg = dataclasses.replace(cfg, datos=tmp)
    db = Almacen(tmp / "calibracion.db")
    motor = Motor(cfg, perfil, db, mostrar_ventanas=False)
    inicio = time.time()

    llegadas, errores = traer_fuentes(fuentes) if fuentes else ({}, {})
    todas = [o for lista in llegadas.values() for o in lista]
    ingreso = motor.ingresar(todas)

    plan_txt = "IA desactivada para esta calibración"
    st_ia: Counter = Counter()
    if usar_ia:
        plan, med = recursos.plan_actual(cfg)
        plan_txt = (f"{plan.modo}: {plan.motivo} (VRAM {med.vram_usada_mb}/{med.vram_total_mb} MB, "
                    f"RAM {med.ram_usada_mb:.0f}/{med.ram_total_mb:.0f} MB, partida={med.partida})")
        st_ia = motor.evaluar(segundos=900, maximo=max_ia)

    filas = db.buscar(limite=5000, orden="puntaje DESC")
    por_destino = Counter(o["destino"] for o in filas)
    motivos_pre = Counter(o["destino_motivo"].split(" (")[0].split("'")[0] for o in filas
                          if (o["destino_motivo"] or "").startswith("prefiltro"))
    rechazos_ia = Counter(o["destino_motivo"][:70] for o in filas if (o["destino_motivo"] or "").startswith("IA:"))
    ventanas = [o for o in filas if o["destino"] == puntaje.VENTANA or "tope diario" in (o["destino_motivo"] or "")]
    lista = [o for o in filas if o["destino"] == puntaje.LISTA and "tope diario" not in (o["destino_motivo"] or "")]
    sin_ia = [o for o in filas if o["destino"] == puntaje.EVALUANDO]
    medias_caidas = [o for o in filas if filtro.es_ventana_por_jornada(o["jornada"] or {})
                     and o["destino"] == puntaje.DESCARTADA]

    ahora = datetime.now()
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    ruta = EXPORTS_DIR / f"calibracion_{ahora:%Y-%m-%d_%H%M}.md"
    L = [f"# Calibración del radar — {ahora:%Y-%m-%d %H:%M}", "",
         f"Perfil: `{Path(perfil.origen).name if perfil.origen else '?'}` · umbral {cfg.umbral} · "
         f"umbral sin IA {cfg.umbral_sin_ia} · descarte rápido < {cfg.descarte_rapido} · "
         f"tope {cfg.tope_ventanas_dia} ventanas/día · máx. {motor.max_anios} años pedidos · "
         f"duración {time.time() - inicio:.0f} s", "",
         f"Guardián de recursos al evaluar: {plan_txt}", "", "## Embudo", "",
         "| Etapa | Cantidad |", "|---|---|"]
    for n, lst in llegadas.items():
        L.append(f"| Llegaron de {n} | {len(lst)} |")
    for etiqueta, clave in (("Nuevas (tras dedup por id)", "nuevas"), ("Duplicadas entre fuentes (empresa+título)", "duplicada"),
                            ("Descartadas por prefiltro", "prefiltro"), ("Descartadas por reglas del perfil", "regla_perfil"),
                            ("Puntaje rápido bajo (sin gastar IA)", "rapido_bajo"), ("Jornada completa no aceptada", "jornada"),
                            ("Pasaron a la IA", "a_evaluar")):
        L.append(f"| {etiqueta} | {ingreso.get(clave, 0)} |")
    L += [f"| Evaluadas por la IA (tope {max_ia}) | {st_ia.get('evaluadas', 0)} |",
          f"| Rechazadas por la IA / reglas duras | {st_ia.get('rechazo_ia', 0)} |",
          f"| La IA dudó: a la lista (final >= {cfg.umbral_duda}) / descartadas | "
          f"{st_ia.get('duda_lista', 0)} / {st_ia.get('duda_descartada', 0)} |",
          f"| Errores de IA | {st_ia.get('error', 0)} |",
          f"| **Habrían abierto ventana** | **{len(ventanas)}** |",
          f"| A la lista (sin ventana) | {len(lista)} |",
          f"| Quedaron sin evaluar (tope de la calibración) | {len(sin_ia)} |",
          f"| Descartadas en total | {por_destino.get(puntaje.DESCARTADA, 0)} |", ""]
    if errores:
        L += ["Fuentes con error: " + "; ".join(f"{k}: {v}" for k, v in errores.items()), ""]
    L += ["## Habrían abierto ventana", ""]
    if not ventanas:
        L += ["Ninguna en esta muestra.", ""]
    for o in ventanas:
        ev = o.get("ia") or {}
        L += [f"### {_md(o['titulo'])} — {_md(o['empresa'])} ({o['fuente']}, {o['puntaje']}/100)", "",
              f"- Jornada: {(o['jornada'] or {}).get('etiqueta')} (evidencia: «{_md((o['jornada'] or {}).get('evidencia'))}»)",
              f"- Por qué: {_md('; '.join(o['motivos'] or []))}",
              f"- IA: {_md(ev.get('justificacion') or 'sin IA (puntaje rápido)')}",
              f"- Destino: {o['destino']} — {_md(o['destino_motivo'])}",
              f"- {o['url']}", ""]
    L += ["## A la lista (sin ventana: jornada completa o la IA duda)", "",
          "| Puntaje | Puesto | Empresa | Fuente | Motivo |", "|---|---|---|---|---|"]
    L += [f"| {o['puntaje']} | [{_md(o['titulo'])}]({o['url']}) | {_md(o['empresa'])} | {o['fuente']} | "
          f"{_md(o['destino_motivo'])} |" for o in lista[:20]]
    L += ["", "## Media jornada que NO pasaron (para revisar el criterio)", ""]
    L += [f"- {_md(o['titulo'])} — {_md(o['empresa'])} ({o['fuente']}): {_md(o['destino_motivo'])}"
          for o in medias_caidas[:20]] or ["Ninguna."]
    L += ["", "## Motivos del prefiltro", "", "| Motivo | Cantidad |", "|---|---|"]
    L += [f"| {_md(m)} | {n} |" for m, n in motivos_pre.most_common(12)]
    if rechazos_ia:
        L += ["", "## Rechazos de la IA", "", "| Motivo | Cantidad |", "|---|---|"]
        L += [f"| {_md(m)} | {n} |" for m, n in rechazos_ia.most_common(10)]
    if sin_ia:
        L += ["", "## Quedaron sin evaluar por la IA (mejores por puntaje rápido)", ""]
        L += [f"- {o['puntaje_rapido']} · {_md(o['titulo'])} — {_md(o['empresa'])} ({o['fuente']}, "
              f"{(o['jornada'] or {}).get('etiqueta')})" for o in sorted(sin_ia, key=lambda x: -(x['puntaje_rapido'] or 0))[:15]]
    ruta.write_text("\n".join(L) + "\n", encoding="utf-8")
    db.cerrar()
    return ruta
