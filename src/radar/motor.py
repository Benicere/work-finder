"""Orquestación del radar en la PC.

    VPS (cola) ──> ingresar: dedup entre fuentes + prefiltro + jornada + puntaje rápido
                           │
                           v
                 evaluar: IA con esquema estricto (si el guardián lo permite) + reglas duras
                           │
                 decidir: ventana (remoto + media jornada + puntaje >= umbral, tope diario)
                          | lista | descartada
                           │
                 mostrar: ventana YA (salvo partida en curso)  ->  resumen y mensaje para el reclutador en 2º plano
"""
from __future__ import annotations

import time
from collections import Counter
from datetime import datetime

from servidor import filtro
from src.ai import AIError
from src.logging_config import get_logger
from src.radar import puntaje, recursos, ventana, vps
from src.radar.almacen import Almacen
from src.radar.config import RadarConfig
from src.radar.perfil import Perfil
from src.validation import LLMValidationError

log = get_logger("radar")

# src/ai.py envuelve toda falla del backend (red, timeout, HTTP, forma inesperada) en AIError.
ERRORES_IA = (AIError, LLMValidationError)

# Fallas de la IA con la misma oferta antes de dejar de insistir (evaluación, resumen o mensaje).
MAX_ERRORES_IA = 3


def hoy(ts: float | None = None) -> str:
    return datetime.fromtimestamp(ts or time.time()).strftime("%Y-%m-%d")


class Motor:
    def __init__(self, cfg: RadarConfig, perfil: Perfil, almacen: Almacen, reloj=time.time,
                 mostrar_ventanas: bool = True, ia_mod=None):
        self.cfg = cfg
        self.perfil = perfil
        self.db = almacen
        self.reloj = reloj
        self.mostrar_ventanas = mostrar_ventanas
        self._ia = ia_mod
        self._fcfg: dict | None = None
        # Si en este ciclo el guardián dijo "esperar", no se vuelve a medir hasta el próximo
        # (no hay llamada al modelo que proteger). Antes de cada llamada real sí se mide.
        self._espera: recursos.Plan | None = None

    @property
    def ia(self):
        """src.radar.ia se importa recién cuando hay algo para la IA (pydantic, generador...)."""
        if self._ia is None:
            from src.radar import ia

            self._ia = ia
        return self._ia

    @ia.setter
    def ia(self, modulo) -> None:
        self._ia = modulo

    @property
    def max_anios(self) -> int:
        return self.cfg.max_anios_de(self.perfil)

    def filtro_cfg(self) -> dict:
        if self._fcfg is None:
            self._fcfg = puntaje.filtro_cfg(self.perfil, self.db.aprendido(), self.max_anios)
        return self._fcfg

    # --- 1. ingreso ---------------------------------------------------------------
    def ingresar(self, ofertas: list[dict]) -> Counter:
        st: Counter = Counter()
        fcfg = self.filtro_cfg()
        ahora = self.reloj()
        for o in ofertas:
            if not o.get("id") or not o.get("titulo"):
                continue
            tg = (o.get("telegram") or {}).get("estado", "") if isinstance(o.get("telegram"), dict) else ""
            if self.db.existe(o["id"]):
                st["repetida"] += 1
                continue
            clave = filtro.clave_dedup(o["titulo"], o.get("empresa"))   # "" sin empresa: solo por id
            if self.db.existe_clave(clave, ahora - filtro.DIAS_DEDUP * 86400):
                st["duplicada"] += 1       # el mismo aviso ya llegó por otra fuente
                continue
            st["nuevas"] += 1
            jornada = filtro.detectar_jornada(f"{o['titulo']}\n{o.get('descripcion', '')}", o.get("tipo_fuente"))
            fila = {
                "id": o["id"], "clave": clave or None, "fuente": o.get("fuente", ""),
                "url": filtro.url_segura(o.get("url")),
                "titulo": o["titulo"], "empresa": o.get("empresa", ""), "ubicacion": o.get("ubicacion", ""),
                "descripcion": (o.get("descripcion") or "")[:8000], "publicado": o.get("publicado"),
                "encontrado": ahora, "tipo_fuente": str(o.get("tipo_fuente") or ""),
                "solicitudes": o.get("solicitudes", ""), "jornada": jornada, "telegram": tg,
                "estado": {"vista": "vista_telegram", "descartada": "descartada"}.get(tg, "nueva"),
            }
            motivo = filtro.prefiltro(o, fcfg)
            if motivo:
                st["prefiltro"] += 1
                self.db.insertar({**fila, "destino": puntaje.DESCARTADA, "destino_motivo": f"prefiltro: {motivo}",
                                  "ia_estado": "no_hace_falta"})
                continue
            r = puntaje.puntuar(self.perfil, o, jornada, self.max_anios)
            fila.update(puntaje_rapido=r["puntaje"], puntaje=r["puntaje"], motivos=r["motivos"], alertas=r["alertas"])
            if r["descartar"]:
                destino, motivo, ia_estado = puntaje.DESCARTADA, "; ".join(r["alertas"]), "no_hace_falta"
                st["regla_perfil"] += 1
            elif r["puntaje"] < self.cfg.descarte_rapido:
                destino, motivo, ia_estado = puntaje.DESCARTADA, f"puntaje rápido {r['puntaje']}", "no_hace_falta"
                st["rapido_bajo"] += 1
            elif jornada["tipo"] == filtro.COMPLETA and not self.perfil.acepta_jornada_completa_remota:
                destino, motivo, ia_estado = puntaje.DESCARTADA, "jornada completa", "no_hace_falta"
                st["jornada"] += 1
            else:
                destino, motivo, ia_estado = puntaje.EVALUANDO, "", "pendiente"
                st["a_evaluar"] += 1
            self.db.insertar({**fila, "destino": destino, "destino_motivo": motivo, "ia_estado": ia_estado})
        return st

    # --- 2. evaluación con IA ----------------------------------------------------------
    def _orden_evaluacion(self) -> list[dict]:
        pend = self.db.buscar("destino = ? AND ia_estado IN ('pendiente', 'error')", (puntaje.EVALUANDO,),
                              orden="encontrado", limite=300)
        # Primero lo que puede abrir ventana (media jornada), y dentro de eso el mejor puntaje.
        return sorted(pend, key=lambda o: (not filtro.es_ventana_por_jornada(o["jornada"]), -(o["puntaje_rapido"] or 0)))

    def evaluar(self, segundos: float, maximo: int | None = None) -> Counter:
        st: Counter = Counter()
        self._recuperar_trabadas(st)
        inicio = self.reloj()
        for o in self._orden_evaluacion():
            if self.reloj() - inicio >= segundos or (maximo is not None and st["evaluadas"] >= maximo):
                break
            media = filtro.es_ventana_por_jornada(o["jornada"])
            t0 = self.reloj()
            try:
                if self._espera:
                    ev, plan = None, self._espera
                else:
                    ev, plan = self.ia.evaluar(o, self.perfil, self.cfg)
            except ERRORES_IA as e:
                log.warning("IA falló con %s: %s", o["id"], e)
                errores = int(self.db.meta(f"err_{o['id']}", 0) or 0) + 1
                self.db.poner_meta(f"err_{o['id']}", errores)
                if errores >= MAX_ERRORES_IA:   # el modelo no logra evaluarla: decide el puntaje rápido
                    self.decidir(o, None)
                else:
                    self.db.actualizar(o["id"], ia_estado="error")
                st["error"] += 1
                continue
            if ev is None:
                self._espera = plan
                st["sin_recursos"] += 1
                if media and (o["puntaje_rapido"] or 0) >= self.cfg.umbral_sin_ia:
                    self.decidir(o, None)          # demasiado clara para esperar
                    continue
                log.info("IA en espera: %s", plan.motivo)
                break                                # la PC está ocupada: se reintenta en el próximo ciclo
            st["evaluadas"] += 1
            log.info("IA %s · %s — %s: puntaje %s, %s (%.0f s)", plan.motivo, o["titulo"], o["empresa"],
                     ev.puntaje, ev.decision, self.reloj() - t0)
            self._cerrar_evaluacion(self.db.obtener(o["id"]), ev, plan.motivo, st)
        return st

    def _cerrar_evaluacion(self, o: dict, ev, modo: str, st: Counter) -> None:
        """Guarda la evaluación junto con el destino, en una sola escritura: "hecha" con destino
        "evaluando" es una fila que _orden_evaluacion no retoma (C04)."""
        evaluacion = {"ia": ev.model_dump(), "puntaje_ia": ev.puntaje, "ia_estado": "hecha",
                      "ia_modo": modo, "idioma": ev.idioma}
        # Reglas duras (estafa, no trabajable desde Argentina, seniority, años): descartan siempre.
        rech = self.ia.rechazo(ev, self.max_anios)
        if rech:
            st["rechazo_ia"] += 1
            self.db.actualizar(o["id"], **evaluacion, destino=puntaje.DESCARTADA, destino_motivo=f"IA: {rech}",
                               puntaje=puntaje.combinar(o["puntaje_rapido"] or 0, ev.puntaje))
            return
        # Duda blanda (la IA no dice "aplicar"): la decide el puntaje final, nunca abre ventana.
        duda = self.ia.duda(ev)
        destino = self.decidir(o, ev, duda=duda, evaluacion=evaluacion)
        if duda:
            st["duda_lista" if destino == puntaje.LISTA else "duda_descartada"] += 1

    def _recuperar_trabadas(self, st: Counter) -> None:
        """Decide las filas que un corte dejó evaluadas y sin destino (versiones anteriores a C04).
        Reusa la evaluación guardada, validada de nuevo; si no sirve, la oferta vuelve a la cola."""
        for o in self.db.buscar("destino = ? AND ia_estado = 'hecha'", (puntaje.EVALUANDO,)):
            try:
                ev = self.ia.validar(o["ia"])
            except LLMValidationError as e:
                log.warning("Evaluación guardada inválida de %s, se repite: %s", o["id"], e)
                self.db.actualizar(o["id"], ia_estado="pendiente")
                continue
            log.info("Se retoma %s: estaba evaluada y sin destino", o["id"])
            st["recuperadas"] += 1
            self._cerrar_evaluacion(o, ev, o["ia_modo"], st)

    def decidir(self, o: dict, ev, duda: str | None = None, evaluacion: dict | None = None) -> str:
        """Destino final de una oferta ya evaluada (o sin IA, con ev=None).

        duda: el porqué de la IA cuando no recomienda aplicar y no hubo regla dura. Ahí el umbral es
        WF_UMBRAL_DUDA y lo mejor que puede pasar es la lista: un "descartar" del modelo es una
        opinión, alcanza para no interrumpir con una ventana pero no para esconder la oferta.
        evaluacion: columnas de la IA, que se guardan en la misma escritura que el destino."""
        final = puntaje.combinar(o.get("puntaje_rapido") or 0, ev.puntaje if ev else None)
        motivos = (ev.motivos if ev and ev.motivos else o.get("motivos") or [])[:3]
        etiqueta = (o.get("jornada") or {}).get("etiqueta")
        if etiqueta and filtro.es_ventana_por_jornada(o.get("jornada") or {}) and etiqueta not in motivos:
            motivos = (motivos[:2] + [etiqueta])
        umbral = self.cfg.umbral_duda if duda else self.cfg.umbral
        destino, motivo = puntaje.destino_final(final, o.get("jornada") or {}, umbral,
                                                self.cfg.ventana_jornada_completa,
                                                self.perfil.acepta_jornada_completa_remota)
        if duda:
            if final < umbral:
                motivo = f"IA: la IA no lo recomienda ({final} < {umbral}): {duda}"
            elif destino != puntaje.DESCARTADA:      # ventana o lista -> lista, nunca ventana
                destino, motivo = puntaje.LISTA, f"la IA duda: {duda}"
        elif ev and self.cfg.umbral_duda <= final < self.cfg.umbral:
            # La IA dice "aplicar" pero no alcanza WF_UMBRAL: lista, no descarte (si no, una aprobada
            # con 67 quedaría peor que una dudosa con 60). Las demás reglas de destino siguen mandando.
            d2, _ = puntaje.destino_final(final, o.get("jornada") or {}, self.cfg.umbral_duda,
                                          self.cfg.ventana_jornada_completa,
                                          self.perfil.acepta_jornada_completa_remota)
            if d2 != puntaje.DESCARTADA:
                destino, motivo = puntaje.LISTA, f"la IA la aprueba, puntaje {final} < {self.cfg.umbral}"
        campos = {**(evaluacion or {}), "puntaje": final, "motivos": motivos, "destino": destino,
                  "destino_motivo": motivo}
        if not ev:
            campos["ia_estado"] = "sin_ia"
        else:
            # Las contras de la IA van como alertas (⚠ en la ventana), no mezcladas con los motivos (✔).
            previas = list(o.get("alertas") or [])
            campos["alertas"] = previas + [f for f in ev.faltantes if f and f not in previas]
        if destino == puntaje.VENTANA:
            fecha = hoy(self.reloj())
            if o.get("estado") in ("vista_telegram", "descartada", "abierta"):
                campos.update(destino=puntaje.LISTA, destino_motivo="ya atendida desde Telegram")
            elif self.db.ventanas_hoy(fecha) >= self.cfg.tope_ventanas_dia:
                campos.update(destino=puntaje.LISTA, destino_motivo=f"tope diario de {self.cfg.tope_ventanas_dia} ventanas")
            else:
                campos.update(estado="mostrar", resumen_estado="pendiente", mensaje_estado="pendiente")
                self.db.abrir_ventana(o["id"], fecha, **campos)
                return destino
        self.db.actualizar(o["id"], **campos)
        return campos["destino"]

    # --- 3. ventana ----------------------------------------------------------------------
    def aplicar_acciones(self) -> int:
        """Cada lote va en una transacción junto con su marca de aplicado: si el proceso se corta, el
        lote se repite entero o, si ya estaba guardado, solo se borra. Nunca se duplica el feedback."""
        n = 0
        for lote, acciones in ventana.lotes_de_acciones(self.cfg.datos):
            marca = f"acciones_{lote.name}"
            with self.db.transaccion():
                if not self.db.meta(marca):
                    n += sum(self._aplicar_accion(a) for a in acciones)
                    self.db.poner_meta(marca, 1)
            if ventana.borrar_lote(lote):
                self.db.borrar_meta(marca)
        return n

    def _aplicar_accion(self, a: dict) -> bool:
        if not self.db.existe(a["id"]):
            return False
        if a["accion"] == "abrir":
            self.db.actualizar(a["id"], estado="abierta")
        elif a["accion"] == "descartar":
            self.db.actualizar(a["id"], estado="descartada")
            self.db.guardar_feedback(a["id"], a.get("motivo") or "otro")
            self._fcfg = None
        elif a["accion"] == "posponer":
            self.db.actualizar(a["id"], estado="mostrar", mostrar_desde=self.reloj() + 3600)
        return True

    def para_mostrar(self) -> list[dict]:
        return self.db.buscar("estado = 'mostrar' AND mostrar_desde <= ?", (self.reloj(),),
                              orden="puntaje DESC", limite=20)

    def _escribir_ventana(self, ofertas: list[dict]) -> None:
        ventana.escribir(self.cfg.datos, ofertas, self.cfg.juegos)

    def mostrar(self) -> str:
        if not self.mostrar_ventanas:
            return "desactivado"
        ofertas = self.para_mostrar()
        self._escribir_ventana(ofertas)
        if not ofertas:
            return "nada"
        # Si este ciclo ya midió recursos (evaluar), se reusa: no se recorren los procesos otra vez.
        med = recursos.ultima_medicion(max_edad=self.cfg.segundos_ia_por_ciclo + 30)
        partida = med.partida if med else recursos.partida_en_curso(self.cfg.juegos)
        if partida:
            return "partida en curso: espera"
        for o in ofertas:
            if not o.get("mostrada"):
                self.db.actualizar(o["id"], mostrada=self.reloj())
        ventana.lanzar(self.cfg.datos)
        return f"{len(ofertas)} en ventana"

    # "generando" también: si un ciclo anterior se cortó a mitad del texto, se retoma. "fallo" no: ya
    # se intentó MAX_ERRORES_IA veces, y la ventana puede quedar minimizada durante horas.
    _TEXTO_A_HACER = ("pendiente", "sin_recursos", "error", "generando")

    def completar_textos(self, segundos: float) -> int:
        """Lo que la ventana no espera para salir: por cada oferta, primero el resumen (sirve para
        decidir) y después el mensaje para el reclutador. Devuelve cuántos textos hizo."""
        hechos, inicio = 0, self.reloj()
        ofertas = self.para_mostrar()
        for o, campo in [(o, campo) for o in ofertas for campo in ("resumen", "mensaje")]:
            estado = f"{campo}_estado"
            if o.get(estado) not in self._TEXTO_A_HACER:
                continue
            if self.reloj() - inicio >= segundos:
                break
            if self._espera:                       # el guardián ya dijo "esperar" en este ciclo
                self._marcar_texto(o, **{estado: "sin_recursos"})
                break
            self._marcar_texto(o, **{estado: "generando"})
            self._escribir_ventana(ofertas)
            try:
                valor, plan = self._pedir_texto(campo, o)
            except ERRORES_IA as e:
                log.warning("No se pudo generar el %s de %s: %s", campo, o["id"], e)
                clave = f"err_{campo}_{o['id']}"
                errores = int(self.db.meta(clave, 0) or 0) + 1
                self.db.poner_meta(clave, errores)
                self._marcar_texto(o, **{estado: "fallo" if errores >= MAX_ERRORES_IA else "error"})
                continue
            if not valor:
                self._espera = plan
                self._marcar_texto(o, **{estado: "sin_recursos"})
                break
            self._marcar_texto(o, **{campo: valor, estado: "listo"})
            hechos += 1
        self._escribir_ventana(ofertas)
        return hechos

    def _pedir_texto(self, campo: str, o: dict) -> tuple[dict | str | None, recursos.Plan]:
        if campo == "resumen":
            return self.ia.resumir(o, self.perfil, self.cfg)
        return self.ia.generar_mensaje(o, self.perfil, self.cfg, o.get("motivos") or [], o.get("idioma") or "es")

    def _marcar_texto(self, o: dict, **campos) -> None:
        """Actualiza la base y la copia en memoria (la que se vuelca a ventana.json)."""
        self.db.actualizar(o["id"], **campos)
        o.update(campos)

    # --- 4. fuentes ------------------------------------------------------------------------
    def traer_vps(self) -> Counter:
        if not self.cfg.vps:
            if not self.db.meta("aviso_sin_vps"):     # se avisa una sola vez, no cada minuto
                log.warning("WF_VPS no está configurado (.env): el radar no consulta el VPS.")
                self.db.poner_meta("aviso_sin_vps", 1)
            return Counter()
        r = vps.pendientes(self.cfg)
        if not r.get("ok"):
            raise RuntimeError(f"VPS: {r.get('error')} {r.get('detalle', '')}")
        st = self.ingresar(r.get("ofertas") or [])
        for id_, est in (r.get("telegram") or {}).items():
            if self.db.existe(id_):
                o = self.db.obtener(id_)
                campos = {"telegram": est}
                if o.get("estado") in ("nueva", "mostrar"):
                    campos["estado"] = "vista_telegram" if est == "vista" else "descartada"
                self.db.actualizar(id_, **campos)
        if r.get("lote"):
            vps.entregado(self.cfg, r["lote"])
        return st
