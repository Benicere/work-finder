"""Configuración del radar (variables WF_* del .env). Todo tiene un default sensato."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from src.settings import DATA_DIR


def _int(nombre: str, defecto: int) -> int:
    try:
        return int(os.getenv(nombre, "").strip() or defecto)
    except ValueError:
        return defecto


def _float(nombre: str, defecto: float) -> float:
    try:
        return float(os.getenv(nombre, "").strip() or defecto)
    except ValueError:
        return defecto


def _bool(nombre: str, defecto: bool) -> bool:
    v = os.getenv(nombre, "").strip().lower()
    if not v:
        return defecto
    return v not in ("0", "false", "no", "off")


def _lista(nombre: str, defecto: list[str]) -> list[str]:
    v = os.getenv(nombre, "").strip()
    return [x.strip() for x in v.split(",") if x.strip()] if v else list(defecto)


@dataclass(frozen=True)
class RadarConfig:
    datos: Path = DATA_DIR / "radar"
    # VPS (usuario@host en WF_VPS; vacío = el radar no consulta el VPS)
    vps: str = ""
    ssh_clave: str = str(Path.home() / ".ssh" / "work_finder_ed25519")
    # criterio
    umbral: int = 72                   # puntaje final mínimo para ventana o lista
    umbral_sin_ia: int = 88            # si la IA no puede correr, ventana solo con puntaje rápido >= esto
    umbral_duda: int = 55              # la IA duda (no dice "aplicar", sin regla dura): lista si el final >= esto
    descarte_rapido: int = 25          # puntaje rápido por debajo de esto: ni se gasta IA
    tope_ventanas_dia: int = 5
    ventana_jornada_completa: bool = False
    max_anios: int | None = None       # None = según nivel_general del perfil
    # IA
    modelo: str = "qwen3.5:9b"
    vram_tope: float = 0.75
    ram_tope: float = 0.75
    num_ctx: int = 4096
    keep_alive: str = "30s"
    cpu_en_partida: bool = True        # CPU con 2 hilos y prioridad mínima durante una partida
    deepseek: bool = False             # opcional, apagado por defecto
    juegos: list[str] = field(default_factory=lambda: ["League of Legends.exe"])
    segundos_ia_por_ciclo: int = 75

    def max_anios_de(self, perfil) -> int:
        """Años de experiencia pedida que se aceptan: WF_MAX_ANIOS o, si no está, lo que respalda el perfil."""
        return self.max_anios if self.max_anios is not None else perfil.max_anios

    @classmethod
    def from_env(cls) -> RadarConfig:
        d = cls()
        datos = os.getenv("WF_DATOS", "").strip()
        max_anios = os.getenv("WF_MAX_ANIOS", "").strip()
        return cls(
            datos=Path(datos) if datos else d.datos,
            vps=os.getenv("WF_VPS", d.vps).strip(),
            ssh_clave=os.path.expandvars(os.getenv("WF_SSH_CLAVE", d.ssh_clave)),
            umbral=_int("WF_UMBRAL", d.umbral),
            umbral_sin_ia=_int("WF_UMBRAL_SIN_IA", d.umbral_sin_ia),
            umbral_duda=_int("WF_UMBRAL_DUDA", d.umbral_duda),
            descarte_rapido=_int("WF_DESCARTE_RAPIDO", d.descarte_rapido),
            tope_ventanas_dia=_int("WF_TOPE_VENTANAS_DIA", d.tope_ventanas_dia),
            ventana_jornada_completa=_bool("WF_VENTANA_JORNADA_COMPLETA", d.ventana_jornada_completa),
            max_anios=int(max_anios) if max_anios.isdigit() else None,
            modelo=os.getenv("WF_MODELO", d.modelo),
            vram_tope=_float("WF_VRAM_TOPE", d.vram_tope),
            ram_tope=_float("WF_RAM_TOPE", d.ram_tope),
            num_ctx=_int("WF_NUM_CTX", d.num_ctx),
            keep_alive=os.getenv("WF_KEEP_ALIVE", d.keep_alive),
            cpu_en_partida=_bool("WF_CPU_EN_PARTIDA", d.cpu_en_partida),
            deepseek=_bool("WF_DEEPSEEK", d.deepseek),
            juegos=_lista("WF_JUEGOS", d.juegos),
            segundos_ia_por_ciclo=_int("WF_SEGUNDOS_IA", d.segundos_ia_por_ciclo),
        )
