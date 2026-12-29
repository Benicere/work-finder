"""Guardián de recursos: decide CÓMO (y si) correr el modelo sin colgar la PC ni competir con un juego.

Tope duro: 75 % de la VRAM y 75 % de la RAM del sistema TOTAL, contando lo que ya usan
los demás programas. Se mide antes de cada llamada. Escalera:

    GPU (num_gpu = capas que entran bajo el tope)  ->  CPU (pocos hilos, prioridad baja)
    ->  DeepSeek (opcional, apagado por defecto)  ->  esperar y reintentar

Durante una partida (proceso "League of Legends.exe") o con un programa en pantalla
completa no se usa GPU (ni se consulta nvidia-smi).
"""
from __future__ import annotations

import ctypes
import json
import math
import subprocess
import sys
import time
import urllib.request
from dataclasses import dataclass, field

import psutil

from src.radar.config import RadarConfig
from src.radar.util import CREATE_NO_WINDOW
from src.settings import get_settings

MARGEN_VRAM_MB = 700     # caché KV (num_ctx 4096) + buffers de cómputo
MARGEN_RAM_MB = 1500
MIN_FRACCION_GPU = 0.25  # con menos de un cuarto de las capas en GPU no vale la pena
TIMEOUT_GPU = 180        # s por llamada a Ollama
TIMEOUT_CPU = 300        # en CPU una evaluación del 9B tarda minutos
TIMEOUT_CPU_PARTIDA = 600  # 2 hilos y prioridad mínima

GPU, CPU, DEEPSEEK, ESPERAR = "gpu", "cpu", "deepseek", "esperar"


@dataclass
class Medicion:
    vram_total_mb: float | None
    vram_usada_mb: float | None
    ram_total_mb: float
    ram_usada_mb: float
    cpus: int
    partida: bool = False
    pantalla_completa: bool = False
    ollama: list = field(default_factory=list, repr=False)   # procesos de Ollama (para bajarles la prioridad)
    cuando: float = 0.0


@dataclass
class Plan:
    modo: str
    options: dict = field(default_factory=dict)   # "options" de Ollama (num_gpu, num_thread, num_ctx...)
    motivo: str = ""
    prioridad: str = "baja"     # baja | minima
    keep_alive: str | None = None
    think: bool | None = None
    timeout: int | None = None

    @property
    def backend(self) -> str:
        return "deepseek" if self.modo == DEEPSEEK else "ollama"


# --- medición -------------------------------------------------------------------

_ultima: Medicion | None = None


def medir_vram() -> tuple[float | None, float | None]:
    try:
        r = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.total,memory.used", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=8, creationflags=CREATE_NO_WINDOW)
        total, usada = (float(x) for x in r.stdout.strip().splitlines()[0].split(","))
        return total, usada
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None, None


def procesos() -> tuple[set[str], list[psutil.Process]]:
    """Un solo recorrido de procesos: (nombres abiertos en minúscula, procesos de Ollama)."""
    nombres: set[str] = set()
    ollama: list[psutil.Process] = []
    for p in psutil.process_iter(["name"]):
        try:
            nombre = (p.info["name"] or "").lower()
        except (psutil.Error, KeyError):
            continue
        if nombre:
            nombres.add(nombre)
            if nombre.startswith("ollama"):
                ollama.append(p)
    return nombres, ollama


def hay_juego(nombres: set[str], juegos: list[str]) -> bool:
    return any(j.lower() in nombres for j in juegos)


def partida_en_curso(juegos: list[str]) -> bool:
    """Hay una partida abierta (el proceso del juego, no el cliente/launcher)."""
    return hay_juego(procesos()[0], juegos)


def pantalla_completa() -> bool:
    """Windows: un programa D3D en pantalla completa, o modo 'ocupado'/presentación."""
    if sys.platform != "win32":
        return False
    try:
        estado = ctypes.c_int(0)
        if ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(estado)) != 0:
            return False
        return estado.value in (2, 3, 4)   # BUSY, RUNNING_D3D_FULL_SCREEN, PRESENTATION_MODE
    except (AttributeError, OSError):
        return False


def medir(cfg: RadarConfig) -> Medicion:
    global _ultima
    nombres, ollama = procesos()
    partida = hay_juego(nombres, cfg.juegos)
    completa = pantalla_completa()
    # Con juego no se usa GPU: no hace falta preguntarle a nvidia-smi.
    vt, vu = (None, None) if (partida or completa) else medir_vram()
    mem = psutil.virtual_memory()
    _ultima = Medicion(
        vram_total_mb=vt, vram_usada_mb=vu,
        ram_total_mb=mem.total / 2**20, ram_usada_mb=(mem.total - mem.available) / 2**20,
        cpus=psutil.cpu_count(logical=True) or 4,
        partida=partida, pantalla_completa=completa, ollama=ollama, cuando=time.time(),
    )
    return _ultima


def ultima_medicion(max_edad: float = 90.0) -> Medicion | None:
    """La medición más reciente de este proceso, si tiene menos de `max_edad` segundos."""
    if _ultima and time.time() - _ultima.cuando <= max_edad:
        return _ultima
    return None


# --- modelo -----------------------------------------------------------------------

def _get_json(url: str, cuerpo: dict | None = None, timeout: int = 10):
    datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
    req = urllib.request.Request(url, data=datos, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


_info: dict[tuple[str, str], tuple[float, int]] = {}


def info_modelo(ollama_url: str, modelo: str) -> tuple[float, int] | None:
    """(tamaño en MB, capas) del modelo en Ollama, o None si no está/no responde.
    Se cachea por proceso: el tamaño y las capas no cambian (lo que falla no se cachea)."""
    clave = (ollama_url, modelo)
    if clave in _info:
        return _info[clave]
    try:
        tags = _get_json(f"{ollama_url}/api/tags")
        tam = next((m["size"] for m in tags.get("models", []) if m.get("name") in (modelo, f"{modelo}:latest")),
                   None)
        if tam is None:
            return None
        show = _get_json(f"{ollama_url}/api/show", {"model": modelo})
        capas = next((int(v) for k, v in (show.get("model_info") or {}).items()
                      if k.endswith(".block_count")), 36)
        _info[clave] = (tam / 2**20, capas)
        return _info[clave]
    except (OSError, ValueError, KeyError):
        return None


def memoria_del_modelo_cargado(ollama_url: str, modelo: str) -> tuple[float, float]:
    """(VRAM, RAM) en MB que ya ocupa el modelo si está cargado (/api/ps: size_vram y
    size - size_vram). Se liberan al recargarlo con otras opciones, así que cuentan como libres."""
    try:
        for m in _get_json(f"{ollama_url}/api/ps").get("models", []):
            if m.get("name") in (modelo, f"{modelo}:latest") or m.get("model") == modelo:
                total = float(m.get("size") or 0)
                vram = float(m.get("size_vram") or 0)
                return vram / 2**20, max(0.0, total - vram) / 2**20
    except (OSError, ValueError, AttributeError):
        pass
    return 0.0, 0.0


# --- plan -------------------------------------------------------------------------

def planificar(med: Medicion, tam_mb: float | None, capas: int | None, cfg: RadarConfig,
               vram_cargado_mb: float = 0.0, hay_deepseek: bool = False, ram_cargado_mb: float = 0.0) -> Plan:
    """Decide el modo y las opciones de Ollama. Función pura (se testea con mediciones inventadas)."""
    base = {"num_ctx": cfg.num_ctx, "temperature": 0.2}
    llamada = {"keep_alive": cfg.keep_alive, "think": False}
    ram_libre = cfg.ram_tope * med.ram_total_mb - med.ram_usada_mb + ram_cargado_mb - MARGEN_RAM_MB
    juego = med.partida or med.pantalla_completa

    if tam_mb is not None and capas:
        bloques = capas + 1                       # capas + salida
        por_capa = tam_mb / bloques
        # 1) GPU (parcial o total), si no hay juego y nvidia-smi respondió
        if not juego and med.vram_total_mb and med.vram_usada_mb is not None:
            disponible = (cfg.vram_tope * med.vram_total_mb - med.vram_usada_mb + vram_cargado_mb
                          - MARGEN_VRAM_MB)
            n = max(0, min(bloques, math.floor(disponible / por_capa)))
            resto_ram = tam_mb - n * por_capa
            if n >= bloques * MIN_FRACCION_GPU and resto_ram <= ram_libre:
                hilos = max(2, med.cpus // 2) if n < bloques else max(2, med.cpus // 4)
                return Plan(GPU, {**base, "num_gpu": n, "num_thread": hilos},
                            f"GPU {n}/{bloques} capas ({n * por_capa:.0f} MB de VRAM)",
                            timeout=TIMEOUT_GPU, **llamada)
        # 2) CPU, si la RAM alcanza
        if tam_mb <= ram_libre and (not med.partida or cfg.cpu_en_partida):
            # Sin juego, la mitad de los hilos: Ollama corre con prioridad baja y cede ante lo que
            # esté en primer plano. Con 4 hilos una evaluación del 9B tardaba ~4 min.
            hilos = 2 if juego else max(2, med.cpus // 2)
            return Plan(CPU, {**base, "num_gpu": 0, "num_thread": hilos},
                        "CPU " + ("(partida en curso: 2 hilos, prioridad mínima)" if juego else f"({hilos} hilos)"),
                        "minima" if juego else "baja",
                        timeout=TIMEOUT_CPU_PARTIDA if juego else TIMEOUT_CPU, **llamada)
    # 3) DeepSeek, solo si está habilitado y hay clave
    if cfg.deepseek and hay_deepseek:
        return Plan(DEEPSEEK, {}, "DeepSeek (la PC no tiene recursos libres)")
    motivo = "modelo no disponible en Ollama" if tam_mb is None else "sin VRAM/RAM libre bajo el 75 %"
    return Plan(ESPERAR, {}, motivo)


def bajar_prioridad_ollama(minima: bool = False, ollama: list | None = None) -> None:
    """Prioridad baja para Ollama (los procesos hijos la heredan en Windows).
    `ollama`: los procesos ya encontrados por medir(); si no vienen, se buscan."""
    clase = (psutil.IDLE_PRIORITY_CLASS if minima else psutil.BELOW_NORMAL_PRIORITY_CLASS) \
        if sys.platform == "win32" else (19 if minima else 10)
    for p in procesos()[1] if ollama is None else ollama:
        try:
            p.nice(clase)
        except psutil.Error:
            continue


def plan_actual(cfg: RadarConfig) -> tuple[Plan, Medicion]:
    """Mide y planifica. Se llama antes de CADA llamada al modelo."""
    s = get_settings()
    med = medir(cfg)
    info = info_modelo(s.ollama_url, cfg.modelo)
    vram, ram = memoria_del_modelo_cargado(s.ollama_url, cfg.modelo) if info else (0.0, 0.0)
    plan = planificar(med, info[0] if info else None, info[1] if info else None, cfg, vram,
                      bool(s.deepseek_api_key), ram)
    if plan.modo in (GPU, CPU):
        bajar_prioridad_ollama(minima=plan.prioridad == "minima", ollama=med.ollama)
    return plan, med
