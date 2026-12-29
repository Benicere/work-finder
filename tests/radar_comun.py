"""Datos y dobles compartidos por los tests del radar en la PC (no es un archivo de tests)."""

from pathlib import Path

from src.radar import ia, recursos
from src.radar.config import RadarConfig

FIX = Path(__file__).parent / "fixtures"
PERFIL = FIX / "perfil_match_prueba.yaml"
CFG = RadarConfig()


def oferta(i="1", **kw):
    base = {"id": f"getonbrd:{i}", "fuente": "getonbrd", "url": f"https://x/{i}", "titulo": "Junior Frontend Developer",
            "empresa": f"Acme {i}", "ubicacion": "LATAM", "remoto": True,
            "descripcion": "React, Next.js y Tailwind CSS. Media jornada, 4 horas diarias. Perfil junior.",
            "publicado": "2026-12-01T10:00:00+00:00", "tipo_fuente": "part_time"}
    return {**base, **kw}


def med(**kw):
    base = {"vram_total_mb": 8188, "vram_usada_mb": 2000, "ram_total_mb": 65536, "ram_usada_mb": 20000, "cpus": 16}
    return recursos.Medicion(**{**base, **kw})


class IAFalsa:
    """Reemplaza src.radar.ia: devuelve evaluaciones fijas sin llamar a ningún modelo."""

    def __init__(self, puntaje=85, decision="aplicar", esperar=False, **extra):
        """extra: campos de la evaluación que pisan los fijos (p. ej. trabajable_desde_argentina=False)."""
        self.puntaje, self.decision, self.esperar, self.llamadas = puntaje, decision, esperar, 0
        self.extra = extra

    def evaluar(self, o, perfil, cfg):
        self.llamadas += 1
        if self.esperar:
            return None, recursos.Plan(recursos.ESPERAR, motivo="ocupada")
        return ia.validar({"decision": self.decision, "puntaje": self.puntaje, "seniority": "junior",
                           "trabajable_desde_argentina": True, "motivos": ["Usa React"], "idioma": "es",
                           **self.extra}), \
            recursos.Plan(recursos.GPU, motivo="GPU de prueba")

    def resumir(self, o, perfil, cfg):
        return {"tareas": "Mantener sitios.", "horario": "4 horas", "contrato": "", "sueldo": ""}, \
            recursos.Plan(recursos.GPU)

    def generar_mensaje(self, o, perfil, cfg, motivos, idioma="es"):
        return "Hola, me interesa.", recursos.Plan(recursos.GPU)

    validar = staticmethod(ia.validar)
    rechazo = staticmethod(ia.rechazo)
    duda = staticmethod(ia.duda)
