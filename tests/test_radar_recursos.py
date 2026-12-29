"""Tests de src/radar/recursos.py, el guardián: 75 % de VRAM/RAM, num_gpu, juegos, DeepSeek apagado."""

from radar_comun import CFG, med

from src.radar import recursos
from src.radar.config import RadarConfig

TAM, CAPAS = 6247.0, 32
LLENA = med(vram_usada_mb=7000, ram_usada_mb=60000)


def test_gpu_no_pasa_el_75_por_ciento_de_vram():
    """num_gpu se calcula contando lo que ya usan los demás programas."""
    plan = recursos.planificar(med(), TAM, CAPAS, CFG)
    assert plan.modo == recursos.GPU
    usado = plan.options["num_gpu"] * TAM / (CAPAS + 1)
    assert 2000 + usado + recursos.MARGEN_VRAM_MB <= 0.75 * 8188 + 1


def test_plan_gpu_lleva_keep_alive_think_y_timeout_aparte():
    plan = recursos.planificar(med(), TAM, CAPAS, CFG)
    assert plan.keep_alive == "30s" and plan.think is False and plan.options["num_ctx"] == 4096
    assert "keep_alive" not in plan.options and plan.timeout == recursos.TIMEOUT_GPU


def test_modelo_chico_entra_entero_en_gpu():
    assert recursos.planificar(med(), 3000.0, 32, CFG).options["num_gpu"] == 33


def test_con_partida_o_pantalla_completa_usa_cpu_minima():
    for juego in (med(partida=True), med(pantalla_completa=True)):
        pl = recursos.planificar(juego, TAM, CAPAS, CFG)
        assert pl.modo == recursos.CPU and pl.options["num_gpu"] == 0 and pl.options["num_thread"] == 2
        assert pl.prioridad == "minima" and pl.timeout > recursos.TIMEOUT_GPU   # en CPU, más tiempo


def test_sin_ram_ni_vram_espera():
    assert recursos.planificar(LLENA, TAM, CAPAS, CFG).modo == recursos.ESPERAR


def test_deepseek_solo_si_esta_habilitado():
    assert recursos.planificar(LLENA, TAM, CAPAS, CFG, hay_deepseek=True).modo == recursos.ESPERAR   # apagado
    con_ds = RadarConfig(deepseek=True)
    assert recursos.planificar(LLENA, TAM, CAPAS, con_ds, hay_deepseek=True).modo == recursos.DEEPSEEK


def test_sin_cpu_en_partida_espera():
    sin_cpu_en_partida = RadarConfig(cpu_en_partida=False)
    assert recursos.planificar(med(partida=True), TAM, CAPAS, sin_cpu_en_partida).modo == recursos.ESPERAR


def test_sin_modelo_espera():
    assert recursos.planificar(med(), None, None, CFG).modo == recursos.ESPERAR


def test_memoria_del_modelo_cargado_cuenta_como_libre(monkeypatch):
    """Lo que ya ocupa el mismo modelo (/api/ps: size - size_vram) se libera al recargarlo."""
    def ps(url, cuerpo=None, timeout=10):
        return {"models": [{"name": "m:latest", "size": 6000 * 2**20, "size_vram": 2000 * 2**20}]}

    monkeypatch.setattr(recursos, "_get_json", ps)
    assert recursos.memoria_del_modelo_cargado("u", "m") == (2000.0, 4000.0)
    sin_vram = med(vram_total_mb=None, vram_usada_mb=None, ram_total_mb=16000, ram_usada_mb=10000)
    assert recursos.planificar(sin_vram, 3000.0, 32, CFG).modo == recursos.ESPERAR
    assert recursos.planificar(sin_vram, 3000.0, 32, CFG, ram_cargado_mb=4000).modo == recursos.CPU


def test_info_modelo_se_consulta_una_vez_por_proceso(monkeypatch):
    llamadas = []

    def api(url, cuerpo=None, timeout=10):
        llamadas.append(url)
        if url.endswith("tags"):
            return {"models": [{"name": "x:1", "size": 2**30}]}
        return {"model_info": {"q.block_count": 28}}

    recursos._info.clear()
    monkeypatch.setattr(recursos, "_get_json", api)
    assert recursos.info_modelo("u", "x:1") == (1024.0, 28) == recursos.info_modelo("u", "x:1")
    assert len(llamadas) == 2
    recursos._info.clear()
