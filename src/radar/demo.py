"""Ejemplo reproducible del radar con datos ficticios y el motor real."""
from pathlib import Path
from tempfile import TemporaryDirectory

from src.radar import perfil, puntaje
from src.radar.almacen import Almacen
from src.radar.config import RadarConfig
from src.radar.motor import Motor
from src.settings import ROOT_DIR


def ofertas() -> list[dict]:
    base = {
        "fuente": "demo", "empresa": "Estudio Pampa", "ubicacion": "LATAM", "remoto": True,
        "titulo": "Junior Frontend Developer", "tipo_fuente": "part_time",
        "descripcion": "React, Next.js, TypeScript y Tailwind CSS. Media jornada, 4 horas diarias.",
    }
    variantes = [
        {},
        {"empresa": "Sur Digital", "tipo_fuente": "full_time",
         "descripcion": "React, Next.js, TypeScript y Tailwind CSS. Jornada completa."},
        {"titulo": "Senior Frontend Developer", "empresa": "Puerto"},
        {"fuente": "otro portal"},
    ]
    return [{**base, **datos, "id": f"demo:{i}", "url": f"https://example.org/{i}"}
            for i, datos in enumerate(variantes, 1)]


def simular() -> tuple[list[dict], int]:
    candidato = perfil.cargar(ROOT_DIR / "config" / "profile.example.yaml")
    with TemporaryDirectory() as carpeta:
        cfg = RadarConfig(datos=Path(carpeta))
        almacen = Almacen(cfg.datos / "demo.db")
        try:
            motor = Motor(cfg, candidato, almacen, mostrar_ventanas=False)
            resumen = motor.ingresar(ofertas())
            # Simulamos la decisión de respaldo, sin invocar al modelo ni abrir la ventana.
            for fila in almacen.buscar("destino = ?", (puntaje.EVALUANDO,)):
                motor.decidir(fila, None)
            return almacen.buscar(orden="id"), resumen["duplicada"]
        finally:
            almacen.cerrar()


def mostrar(_args) -> None:
    filas, duplicadas = simular()
    print("Radar | Ofertas ficticias | Puntaje rápido sin IA")
    for fila in filas:
        puntos = fila["puntaje"] if fila["puntaje"] is not None else "-"
        print(f"{fila['destino'].upper():12} {puntos:>3}  {fila['titulo']} / {fila['empresa']}")
        print(f"                  {fila['destino_motivo']}")
    print(f"Duplicadas entre portales: {duplicadas}. No se guardaron ofertas.")
