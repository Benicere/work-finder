"""Tests de src/radar/motor.py: ingreso -> IA -> ventana -> notas, con IA falsa y sin ventanas reales."""

import json
import os
import sqlite3
import time
from pathlib import Path

import pytest
from radar_comun import IAFalsa, oferta

from src.radar import recursos
from src.radar.almacen import Almacen
from src.radar.config import RadarConfig
from src.radar.motor import Motor, hoy

# --- ingreso --------------------------------------------------------------------------------

def test_ingreso_deduplica_y_prefiltra_antes_de_la_ia(motor):
    """Dedup por id y entre fuentes (empresa+título), prefiltro antes de gastar IA y puntaje rápido bajo
    descartado sin IA."""
    st = motor.ingresar([
        oferta("1"),
        oferta("1"),                                                     # mismo id
        oferta("2", id="remotive:9", fuente="remotive", empresa="Acme 1"),   # mismo aviso, otra fuente
        oferta("3", titulo="Senior Frontend Developer"),
        oferta("4", ubicacion="US Only"),
        oferta("5", titulo="Customer Support Agent", descripcion="Zendesk tickets. Some React and Next.js."),
    ])
    assert st["nuevas"] == 4 and st["repetida"] == 1 and st["duplicada"] == 1 and st["prefiltro"] == 2
    assert st["a_evaluar"] == 1 and st["rapido_bajo"] == 1
    assert motor.db.obtener("getonbrd:1")["destino"] == "evaluando"


@pytest.mark.parametrize("motivo, cambios", [
    ("prefiltro", {"ubicacion": "US Only"}),
    ("rapido_bajo", {"descripcion": "Some React and Next.js.", "tipo_fuente": ""}),
    ("regla_perfil", {"descripcion": "React, Next.js y Tailwind CSS. Solo facturación mensual."}),
    ("jornada", {"descripcion": "React, Next.js y Tailwind CSS. Perfil junior. 40 hours per week.",
                 "tipo_fuente": "full_time"}),
])
def test_descarte_previo_a_ia_no_oculta_otra_vacante(motor, motivo, cambios):
    motor.perfil.acepta_jornada_completa_remota = False
    motor.perfil.dealbreakers = ["solo facturacion mensual"]
    primera = oferta("1", titulo="Developer", **cambios)
    segunda = oferta("2", titulo="Developer", empresa=primera["empresa"], fuente="remotive", id="remotive:2")
    assert motor.ingresar([primera])[motivo] == 1
    assert motor.db.obtener(primera["id"])["ia_estado"] == "no_hace_falta"
    assert motor.ingresar([primera])["repetida"] == 1
    assert motor.ingresar([segunda])["a_evaluar"] == 1
    # Una vez aceptada la segunda, sí bloquea un duplicado real de otra fuente.
    tercera = oferta("3", titulo="Developer", empresa=primera["empresa"])
    assert motor.ingresar([tercera])["duplicada"] == 1


def test_sin_empresa_no_deduplica_en_la_pc(motor):
    st = motor.ingresar([oferta("7", empresa=""), oferta("8", empresa="")])
    assert st["nuevas"] == 2 and st["duplicada"] == 0


def test_sin_wf_vps_no_consulta_el_vps_y_avisa_una_vez(motor):
    assert motor.cfg.vps == "" and motor.traer_vps() == {} and motor.db.meta("aviso_sin_vps") == "1"


# --- evaluación y ventana -------------------------------------------------------------------

def test_tope_diario_manda_el_resto_a_la_lista(motor):
    """La IA aprueba tres de media jornada con tope 2: dos a la ventana y una a la lista."""
    motor.ingresar([oferta(str(i)) for i in range(1, 4)])
    st = motor.evaluar(60)
    assert st["evaluadas"] == 3
    destinos = sorted(o["destino"] for o in motor.db.buscar())
    assert destinos == ["lista", "ventana", "ventana"]             # tope 2
    assert "tope diario" in motor.db.buscar("destino = 'lista'")[0]["destino_motivo"]


def test_ventana_sale_ya_y_los_textos_despues(motor, tmp_path):
    """La ventana se escribe sin esperar el resumen ni la nota para el reclutador: llegan en otro paso."""
    motor.ingresar([oferta(str(i)) for i in range(1, 4)])
    motor.evaluar(60)
    assert motor.mostrar() == "2 en ventana"
    datos = json.loads((tmp_path / "ventana.json").read_text(encoding="utf-8"))
    assert len(datos["ofertas"]) == 2 and datos["ofertas"][0]["jornada"].startswith("Media jornada")
    assert not any(o["resumen"] for o in datos["ofertas"])
    assert {o["resumen_estado"] for o in datos["ofertas"]} == {"pendiente"}
    assert motor.completar_textos(60) == 4       # resumen y nota de cada una
    datos = json.loads((tmp_path / "ventana.json").read_text(encoding="utf-8"))
    assert all(o["mensaje"] and o["resumen"] and o["resumen_estado"] == "listo" for o in datos["ofertas"])


def test_el_resumen_se_pide_antes_que_la_nota(motor):
    """Sirve para decidir si vale la pena postularse; la nota, recién después."""
    motor.ingresar([oferta("1")])
    motor.evaluar(60)
    pedidos, real = [], motor._pedir_texto
    motor._pedir_texto = lambda campo, o: pedidos.append(campo) or real(campo, o)
    motor.completar_textos(60)
    assert pedidos == ["resumen", "mensaje"]


def test_texto_que_falla_tres_veces_no_se_reintenta(motor):
    """La ventana puede quedar minimizada durante horas: sin tope, la IA correría cada minuto."""
    from src import ai

    pedidos = []

    class IARota(IAFalsa):
        def resumir(self, *_a):
            pedidos.append(1)
            raise ai.AIError("respuesta ilegible")

    motor.ia = IARota()
    motor.ingresar([oferta("1")])
    motor.evaluar(60)
    for _ in range(5):
        motor.completar_textos(60)
    o = motor.db.obtener("getonbrd:1")
    assert len(pedidos) == 3 and o["resumen_estado"] == "fallo"
    assert o["mensaje_estado"] == "listo"        # la falla de uno no frena al otro


def test_pc_ocupada_deja_la_oferta_para_el_proximo_ciclo(motor):
    motor.ia = IAFalsa(esperar=True)
    motor.ingresar([oferta("9", empresa="Otra")])
    assert motor.evaluar(60)["sin_recursos"] == 1
    assert motor.db.obtener("getonbrd:9")["destino"] == "evaluando"


# Duda blanda = la IA dice "descartar" sin ninguna regla dura. Umbral normal 90 para que el
# puntaje final (~66 con IA 60) quede entre WF_UMBRAL_DUDA y WF_UMBRAL: solo la duda lo deja pasar.

def _con_umbrales(motor, tmp_path, umbral=90, umbral_duda=55):
    motor.cfg = RadarConfig(datos=tmp_path, tope_ventanas_dia=2, umbral=umbral, umbral_duda=umbral_duda)


def test_duda_de_la_ia_con_puntaje_sobre_umbral_duda_va_a_la_lista(motor, tmp_path):
    _con_umbrales(motor, tmp_path)
    motor.ia = IAFalsa(puntaje=60, decision="descartar", justificacion="Pide Go y Kubernetes.")
    motor.ingresar([oferta("1")])
    st = motor.evaluar(60)
    o = motor.db.obtener("getonbrd:1")
    assert 55 <= o["puntaje"] < 90
    assert o["destino"] == "lista" and o["destino_motivo"] == "la IA duda: Pide Go y Kubernetes."
    assert st["duda_lista"] == 1 and st["rechazo_ia"] == 0


def test_duda_de_la_ia_con_puntaje_bajo_umbral_duda_se_descarta(motor, tmp_path):
    _con_umbrales(motor, tmp_path)
    motor.ia = IAFalsa(puntaje=10, decision="descartar", justificacion="No usa React.")
    motor.ingresar([oferta("1")])
    st = motor.evaluar(60)
    o = motor.db.obtener("getonbrd:1")
    assert o["puntaje"] < 55 and o["destino"] == "descartada"
    assert o["destino_motivo"].startswith("IA: la IA no lo recomienda") and "No usa React." in o["destino_motivo"]
    assert st["duda_descartada"] == 1


def test_duda_de_la_ia_nunca_abre_ventana_aunque_sea_media_jornada(motor, tmp_path):
    """Con puntaje final sobre WF_UMBRAL y media jornada, igual va a la lista sin gastar ventana del día."""
    _con_umbrales(motor, tmp_path, umbral=60)
    motor.ia = IAFalsa(puntaje=95, decision="descartar")
    motor.ingresar([oferta("1")])
    motor.evaluar(60)
    o = motor.db.obtener("getonbrd:1")
    assert o["jornada"]["tipo"] == "media" and o["puntaje"] >= 60
    assert o["destino"] == "lista" and o["estado"] != "mostrar"
    assert motor.db.ventanas_hoy(hoy(motor.reloj())) == 0


def test_aprobada_por_la_ia_entre_umbral_duda_y_umbral_va_a_la_lista(motor, tmp_path):
    """Una aprobada no puede quedar peor que una dudosa con el mismo puntaje."""
    _con_umbrales(motor, tmp_path)
    motor.ia = IAFalsa(puntaje=60, decision="aplicar")
    motor.ingresar([oferta("1")])
    motor.evaluar(60)
    o = motor.db.obtener("getonbrd:1")
    assert 55 <= o["puntaje"] < 90
    assert o["destino"] == "lista" and o["destino_motivo"].startswith("la IA la aprueba")


def test_faltantes_de_la_ia_llegan_a_la_ventana_como_alertas(motor, tmp_path):
    """Caso real (24/12/2026): las contras quedaban mezcladas con los motivos, con tilde verde."""
    motor.ia = IAFalsa(faltantes=["No menciona Firebase", "Jornada completa"])
    motor.ingresar([oferta("1")])
    motor.evaluar(60)
    assert motor.mostrar() == "1 en ventana"
    datos = json.loads((tmp_path / "ventana.json").read_text(encoding="utf-8"))
    assert datos["ofertas"][0]["motivos"] == ["Usa React", "Media jornada (4 h por día)"]
    assert datos["ofertas"][0]["alertas"] == ["No menciona Firebase", "Jornada completa"]


def test_aprobada_por_la_ia_bajo_umbral_duda_se_descarta(motor, tmp_path):
    _con_umbrales(motor, tmp_path)
    motor.ia = IAFalsa(puntaje=10, decision="aplicar")
    motor.ingresar([oferta("1")])
    motor.evaluar(60)
    o = motor.db.obtener("getonbrd:1")
    assert o["puntaje"] < 55 and o["destino"] == "descartada"


def test_rechazo_duro_de_la_ia_descarta_aunque_el_puntaje_sea_alto(motor, tmp_path):
    _con_umbrales(motor, tmp_path, umbral=60)
    motor.ia = IAFalsa(puntaje=95, decision="aplicar", trabajable_desde_argentina=False)
    motor.ingresar([oferta("1")])
    st = motor.evaluar(60)
    o = motor.db.obtener("getonbrd:1")
    assert o["puntaje"] >= 60 and o["destino"] == "descartada"
    assert o["destino_motivo"] == "IA: no se puede hacer desde Argentina" and st["rechazo_ia"] == 1


def test_acciones_de_la_ventana_vuelven_por_jsonl(motor, tmp_path):
    """Abrir / No me interesa / Recordarme llegan por acciones.jsonl; 'No me interesa' por empresa
    excluye esa empresa en adelante."""
    motor.ingresar([oferta("2"), oferta("3"), oferta("4", empresa="Acme 9")])
    motor.cfg = RadarConfig(datos=tmp_path, tope_ventanas_dia=10)
    motor.evaluar(60)
    acciones = [{"id": "getonbrd:2", "accion": "abrir"}, {"id": "getonbrd:3", "accion": "descartar", "motivo": "empresa"},
                {"id": "getonbrd:4", "accion": "posponer"}]
    (tmp_path / "acciones.jsonl").write_text("\n".join(json.dumps(a) for a in acciones) + "\n", encoding="utf-8")
    assert motor.aplicar_acciones() == 3
    assert motor.db.obtener("getonbrd:2")["estado"] == "abierta"
    assert motor.db.obtener("getonbrd:3")["estado"] == "descartada"
    assert motor.db.obtener("getonbrd:4")["mostrar_desde"] > time.time() + 3000
    assert motor.para_mostrar() == []
    assert motor.db.aprendido()["empresas"] == ["Acme 3"]
    st = motor.ingresar([oferta("30", empresa="Acme 3", titulo="Junior Web Developer")])
    assert st["prefiltro"] == 1                                     # empresa excluida por el feedback


def _anotar(ruta, *acciones):
    """Como la ventana: una línea por clic. Un str va tal cual (línea rota)."""
    with open(ruta, "a", encoding="utf-8") as f:
        f.writelines((a if isinstance(a, str) else json.dumps(a)) + "\n" for a in acciones)


def _descartar(i):
    return {"id": f"getonbrd:{i}", "accion": "descartar", "motivo": "empresa"}


def _feedback(motor):
    return [f["id"] for f in motor.db.db.execute("SELECT id FROM feedback ORDER BY rowid")]


def _reiniciar(motor):
    """Otro proceso sobre los mismos archivos: lo que no se confirmó en la base no existe."""
    motor.db.cerrar()
    return Motor(motor.cfg, motor.perfil, Almacen(motor.cfg.datos / "radar.db"), ia_mod=IAFalsa())


@pytest.mark.parametrize("corte", [
    "UPDATE ON ofertas WHEN NEW.id = 'getonbrd:1'",
    "INSERT ON feedback WHEN NEW.id = 'getonbrd:1'",
    "UPDATE ON ofertas WHEN NEW.id = 'getonbrd:2'",
    "INSERT ON feedback WHEN NEW.id = 'getonbrd:2'",
], ids=["primera_escritura", "primer_feedback", "segunda_oferta", "ultimo_feedback"])
def test_corte_al_aplicar_no_pierde_ni_duplica_clics(motor, tmp_path, corte):
    """C05: el lote se borraba antes de guardar; un corte perdía los clics."""
    motor.ingresar([oferta("1"), oferta("2")])
    _anotar(tmp_path / "acciones.jsonl", _descartar(1), _descartar(2))
    # TEMP: el disparador muere con la conexión, así que el "reinicio" ya no lo tiene.
    motor.db.db.execute(f"CREATE TEMP TRIGGER corte BEFORE {corte} BEGIN SELECT RAISE(ABORT, 'corte'); END")
    with pytest.raises(sqlite3.Error, match="corte"):
        motor.aplicar_acciones()
    otro = _reiniciar(motor)
    assert otro.aplicar_acciones() == 2
    assert [otro.db.obtener(f"getonbrd:{i}")["estado"] for i in (1, 2)] == ["descartada"] * 2
    assert _feedback(otro) == ["getonbrd:1", "getonbrd:2"]
    assert otro.aplicar_acciones() == 0 and not list(tmp_path.glob("acciones*"))


def test_lote_guardado_sin_borrar_no_se_reaplica(motor, tmp_path, monkeypatch):
    """Corte entre la confirmación en la base y el borrado del archivo."""
    motor.ingresar([oferta("1")])
    _anotar(tmp_path / "acciones.jsonl", _descartar(1))

    def en_uso(self, missing_ok=False):
        raise PermissionError("en uso")

    with monkeypatch.context() as m:
        m.setattr(Path, "unlink", en_uso)
        assert motor.aplicar_acciones() == 1
    otro = _reiniciar(motor)
    assert otro.aplicar_acciones() == 0
    assert _feedback(otro) == ["getonbrd:1"] and not list(tmp_path.glob("acciones*"))
    assert otro.db.db.execute("SELECT COUNT(*) FROM meta WHERE k LIKE 'acciones%'").fetchone()[0] == 0


def test_lote_huerfano_se_aplica_antes_que_los_clics_nuevos(motor, tmp_path):
    motor.ingresar([oferta("1")])
    huerfano = tmp_path / "acciones.4321.tomado"
    _anotar(huerfano, {"id": "getonbrd:1", "accion": "posponer"})
    os.utime(huerfano, (time.time() - 60,) * 2)
    _anotar(tmp_path / "acciones.jsonl", {"id": "getonbrd:1", "accion": "abrir"})
    assert motor.aplicar_acciones() == 2
    assert motor.db.obtener("getonbrd:1")["estado"] == "abierta"


def test_linea_invalida_no_traba_el_lote(motor, tmp_path):
    """Rota, de otro tipo, con un id que SQLite no acepta o de una oferta que no existe: se saltea."""
    motor.ingresar([oferta("1")])
    _anotar(tmp_path / "acciones.jsonl", '{"id": "getonb', "[1]", {"id": ["x"], "accion": "abrir"},
            {"id": "\ud800", "accion": "abrir"}, _descartar(99), _descartar(1))
    assert motor.aplicar_acciones() == 1
    assert _feedback(motor) == ["getonbrd:1"] and not list(tmp_path.glob("acciones*"))


def test_durante_una_partida_la_ventana_espera(motor, monkeypatch):
    motor.ingresar([oferta("1")])
    motor.evaluar(60)
    monkeypatch.setattr(recursos, "partida_en_curso", lambda _j: True)
    assert motor.mostrar().startswith("partida")


# --- cortes a mitad de la evaluación (C04) --------------------------------------------------

class Corte(BaseException):
    """El proceso muere: no es Exception, así que el motor no puede atraparlo."""


def _reabrir(motor, tmp_path):
    motor.db.cerrar()
    motor.db = Almacen(tmp_path / "radar.db")


@pytest.mark.parametrize("ia_falsa, destino, ventanas", [
    ({}, "ventana", 1),
    ({"puntaje": 60, "decision": "descartar"}, "lista", 0),
    ({"trabajable_desde_argentina": False}, "descartada", 0),
], ids=["ventana", "duda", "rechazo"])
def test_corte_tras_guardar_la_evaluacion_conserva_el_destino(motor, tmp_path, monkeypatch, ia_falsa, destino, ventanas):
    """El proceso muere justo después de la primera escritura sobre la oferta, sea cual sea."""
    motor.ia = IAFalsa(**ia_falsa)
    motor.ingresar([oferta("1")])

    def y_muere(metodo):
        def envuelto(*a, **k):
            metodo(*a, **k)
            raise Corte
        return envuelto

    with monkeypatch.context() as m:
        for nombre in ("actualizar", "abrir_ventana"):
            if hasattr(Almacen, nombre):
                m.setattr(Almacen, nombre, y_muere(getattr(Almacen, nombre)))
        with pytest.raises(Corte):
            motor.evaluar(60)
    _reabrir(motor, tmp_path)
    o = motor.db.obtener("getonbrd:1")
    assert (o["ia_estado"], o["destino"]) == ("hecha", destino)
    assert o["ia"]["puntaje"] == o["puntaje_ia"] == motor.ia.puntaje
    assert motor.db.ventanas_hoy(hoy(motor.reloj())) == ventanas


def test_corte_antes_de_guardar_el_destino_reintenta_la_oferta(motor, tmp_path, monkeypatch):
    motor.ingresar([oferta("1")])

    def muere(*_a, **_k):
        raise Corte

    with monkeypatch.context() as m:
        m.setattr(motor, "decidir", muere)
        with pytest.raises(Corte):
            motor.evaluar(60)
    _reabrir(motor, tmp_path)
    assert motor.db.obtener("getonbrd:1")["ia_estado"] == "pendiente"
    assert motor.evaluar(60)["evaluadas"] == 1
    assert motor.db.obtener("getonbrd:1")["destino"] == "ventana"


def test_falla_al_guardar_la_ventana_no_gasta_el_tope(motor):
    motor.ingresar([oferta("1")])
    motor.db.db.execute("CREATE TRIGGER falla BEFORE UPDATE OF destino ON ofertas "
                        "BEGIN SELECT RAISE(ABORT, 'disco lleno'); END")
    with pytest.raises(sqlite3.IntegrityError):
        motor.evaluar(60)
    assert motor.db.ventanas_hoy(hoy(motor.reloj())) == 0


def _trabar(motor, tmp_path, **campos):
    """Deja la oferta 1 como la dejaba el corte: evaluada por la IA y con destino "evaluando"."""
    motor.ingresar([oferta("1")])
    ev, _ = motor.ia.evaluar({}, None, None)
    motor.db.actualizar("getonbrd:1", **{"ia": ev.model_dump(), "puntaje_ia": ev.puntaje, "ia_estado": "hecha",
                                         "ia_modo": "GPU de prueba", "idioma": "es", **campos})
    _reabrir(motor, tmp_path)
    motor.ia.llamadas = 0


def test_oferta_trabada_se_decide_sin_volver_a_llamar_a_la_ia(motor, tmp_path):
    _trabar(motor, tmp_path)
    motor.ia.esperar = True                    # ni siquiera necesita que la IA esté disponible
    st = motor.evaluar(60)
    o = motor.db.obtener("getonbrd:1")
    assert o["destino"] == "ventana" and o["estado"] == "mostrar" and o["ia_modo"] == "GPU de prueba"
    assert st["recuperadas"] == 1 and motor.ia.llamadas == 0
    assert motor.evaluar(60)["recuperadas"] == 0
    assert motor.db.ventanas_hoy(hoy(motor.reloj())) == 1


def test_oferta_trabada_revalida_la_evaluacion_guardada(motor, tmp_path):
    """El tope por requisito excluyente lo pone el modelo Pydantic: leída cruda, abriría ventana con 95."""
    _trabar(motor, tmp_path, puntaje_ia=95, ia={"decision": "aplicar", "puntaje": 95, "motivos": ["Usa React"],
                                                "faltantes": ["Firebase excluyente"]})
    motor.evaluar(60)
    o = motor.db.obtener("getonbrd:1")
    assert o["puntaje_ia"] == o["ia"]["puntaje"] == 60 and motor.ia.llamadas == 0


@pytest.mark.parametrize("guardada", ['{"puntaje": 80, "senio', "[1]"], ids=["truncada", "no_es_objeto"])
def test_oferta_trabada_con_evaluacion_ilegible_se_reevalua(motor, tmp_path, guardada):
    _trabar(motor, tmp_path, ia=guardada)
    st = motor.evaluar(60)
    assert st["evaluadas"] == 1 and motor.ia.llamadas == 1
    assert motor.db.obtener("getonbrd:1")["destino"] == "ventana"


# --- fallas y recursos ----------------------------------------------------------------------

def test_error_de_ia_se_cuenta_y_el_ciclo_sigue(motor):
    """El motor atrapa AIError: cuenta el error y sigue, sin cortar el ciclo."""
    from src import ai

    class IARota(IAFalsa):
        def evaluar(self, o, perfil, cfg):
            raise ai.AIError("Ollama respondió 500")

    motor.ia = IARota()
    motor.ingresar([oferta("1")])
    assert motor.evaluar(60)["error"] == 1
    assert motor.db.obtener("getonbrd:1")["ia_estado"] == "error"


@pytest.mark.parametrize("segundos", [0, -1])
def test_sin_tiempo_no_empieza_otra_llamada_a_la_ia(motor, segundos):
    """Con el reloj quieto: comparar con ">" dejaba pasar una llamada con 0 segundos."""
    motor.reloj = lambda: 1_800_000_000.0
    motor.ingresar([oferta("1"), oferta("2")])
    motor.evaluar(60, maximo=1)
    assert motor.ia.llamadas == 1 and len(motor.para_mostrar()) == 1
    motor.evaluar(segundos)
    assert motor.ia.llamadas == 1
    assert motor.completar_textos(segundos) == 0


def test_nota_que_quedo_generando_se_retoma(motor):
    """Si un ciclo se cortó a mitad de la nota, el siguiente la termina."""
    motor.ingresar([oferta("1")])
    motor.evaluar(60)
    motor.db.actualizar("getonbrd:1", resumen_estado="listo", mensaje_estado="generando")
    assert motor.completar_textos(60) == 1 and motor.db.obtener("getonbrd:1")["mensaje_estado"] == "listo"


def test_espera_del_guardian_no_se_vuelve_a_medir(motor):
    """Si el guardián dijo "esperar", el resto del ciclo (más ofertas, segunda evaluación y notas)
    no vuelve a medir ni a llamar a la IA."""
    espera = IAFalsa(esperar=True)
    motor.ia = espera
    motor.ingresar([oferta("1"), oferta("2"), oferta("3")])
    assert motor.evaluar(60)["sin_recursos"] == 1 and espera.llamadas == 1
    motor.evaluar(60)
    motor.db.actualizar("getonbrd:2", estado="mostrar", mensaje_estado="pendiente")
    llamadas_mensaje = []
    espera.generar_mensaje = lambda *a, **k: llamadas_mensaje.append(1)
    assert motor.completar_textos(60) == 0 and not llamadas_mensaje and espera.llamadas == 1
    assert motor.db.obtener("getonbrd:2")["mensaje_estado"] == "sin_recursos"
