"""Base local del radar (SQLite sincrónico, WAL: la pueden leer el ciclo y otros comandos a la vez)."""
from __future__ import annotations

import json
import sqlite3
import time
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

from servidor.filtro import GENERICAS, normalizar

ESQUEMA = """
CREATE TABLE IF NOT EXISTS ofertas (
    id TEXT PRIMARY KEY,
    clave TEXT,
    fuente TEXT, url TEXT, titulo TEXT, empresa TEXT, ubicacion TEXT, descripcion TEXT,
    publicado TEXT, encontrado REAL, tipo_fuente TEXT, solicitudes TEXT,
    jornada TEXT,                 -- JSON de filtro.detectar_jornada
    puntaje_rapido INTEGER, puntaje_ia INTEGER, puntaje INTEGER,
    motivos TEXT, alertas TEXT,   -- JSON list[str]
    ia TEXT,                      -- JSON de la evaluación validada
    ia_estado TEXT DEFAULT '',    -- pendiente | hecha | no_hace_falta
    ia_modo TEXT DEFAULT '',
    destino TEXT,                 -- evaluando | ventana | lista | descartada
    destino_motivo TEXT,
    estado TEXT DEFAULT 'nueva',  -- nueva | mostrar | abierta | descartada | vista_telegram
    mostrar_desde REAL DEFAULT 0, mostrada REAL,
    mensaje TEXT DEFAULT '', mensaje_estado TEXT DEFAULT '',
    telegram TEXT DEFAULT '',     -- '' | enviado | vista | descartada
    idioma TEXT DEFAULT 'es',
    resumen TEXT, resumen_estado TEXT DEFAULT ''   -- JSON de ia.ResumenIA
);
CREATE INDEX IF NOT EXISTS idx_ofertas_clave ON ofertas(clave);
CREATE INDEX IF NOT EXISTS idx_ofertas_destino ON ofertas(destino, estado);
CREATE TABLE IF NOT EXISTS feedback (
    id TEXT, cuando REAL, motivo TEXT, empresa TEXT, titulo TEXT
);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
"""

# Columnas sumadas después de crear la tabla: CREATE TABLE IF NOT EXISTS no las agrega a una base que ya existe.
COLUMNAS_NUEVAS = {"resumen": "TEXT", "resumen_estado": "TEXT DEFAULT ''"}

# Columnas de la tabla ofertas (las mismas que ESQUEMA; tests/test_radar_almacen.py lo verifica contra PRAGMA table_info).
COLUMNAS = frozenset((
    "id", "clave", "fuente", "url", "titulo", "empresa", "ubicacion", "descripcion", "publicado", "encontrado",
    "tipo_fuente", "solicitudes", "jornada", "puntaje_rapido", "puntaje_ia", "puntaje", "motivos", "alertas",
    "ia", "ia_estado", "ia_modo", "destino", "destino_motivo", "estado", "mostrar_desde", "mostrada",
    "mensaje", "mensaje_estado", "telegram", "idioma", "resumen", "resumen_estado",
))
_JSON = ("jornada", "motivos", "alertas", "ia", "resumen")
MOTIVOS_NO = ("no_encaja", "sueldo", "empresa", "estafa", "otro")


def _serializar(d: dict) -> dict:
    """Campos JSON (_JSON) a texto; ubicación en lista -> "a, b"."""
    d = dict(d)
    for k in _JSON:
        if k in d and not isinstance(d[k], str):
            d[k] = json.dumps(d[k], ensure_ascii=False)
    if isinstance(d.get("ubicacion"), list):
        d["ubicacion"] = ", ".join(d["ubicacion"])
    return d


class Almacen:
    def __init__(self, ruta: Path):
        ruta.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(ruta, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(ESQUEMA)
        self._agregar_columnas()

    def _agregar_columnas(self) -> None:
        def faltan() -> list[str]:
            hay = {f["name"] for f in self.db.execute("PRAGMA table_info(ofertas)")}
            return [c for c in COLUMNAS_NUEVAS if c not in hay]

        if not faltan():
            return
        with self.transaccion():   # se mira de nuevo con la base tomada: otro proceso pudo agregarlas recién
            for c in faltan():
                self.db.execute(f"ALTER TABLE ofertas ADD COLUMN {c} {COLUMNAS_NUEVAS[c]}")

    def cerrar(self):
        self.db.close()

    @contextmanager
    def transaccion(self):
        """Varias escrituras en un solo commit: o quedan todas o ninguna. Reentrante: los métodos que
        escriben se suman a la transacción abierta en vez de confirmar por su cuenta."""
        if self.db.in_transaction:
            yield
            return
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            yield

    # --- ofertas ---
    def existe(self, id_: str) -> bool:
        return self.db.execute("SELECT 1 FROM ofertas WHERE id = ?", (id_,)).fetchone() is not None

    def existe_clave(self, clave: str, desde: float = 0.0) -> str | None:
        """Id de una oferta con esa clave empresa+título encontrada después de `desde` (como el VPS,
        la dedup entre fuentes vence a los DIAS_DEDUP días). Clave vacía: nunca deduplica."""
        if not clave:
            return None
        # Los descartes previos a la IA conservan su ID, pero no bloquean otra fuente.
        f = self.db.execute(
            "SELECT id FROM ofertas WHERE clave = ? AND encontrado >= ? "
            "AND ia_estado IS NOT 'no_hace_falta' LIMIT 1",
            (clave, desde),
        ).fetchone()
        return f["id"] if f else None

    def insertar(self, datos: dict) -> None:
        d = _serializar(datos)
        cols = [c for c in d if c in COLUMNAS]
        with self.transaccion():
            self.db.execute(f"INSERT OR IGNORE INTO ofertas({', '.join(cols)}) VALUES({', '.join('?' * len(cols))})",
                            [d[c] for c in cols])

    def actualizar(self, id_: str, **campos) -> None:
        if not campos:
            return
        campos = _serializar(campos)
        with self.transaccion():
            self.db.execute(f"UPDATE ofertas SET {', '.join(f'{k} = ?' for k in campos)} WHERE id = ?",
                            [*campos.values(), id_])

    def obtener(self, id_: str) -> dict | None:
        f = self.db.execute("SELECT * FROM ofertas WHERE id = ?", (id_,)).fetchone()
        return decodificar(f) if f else None

    def buscar(self, where: str = "1=1", params=(), orden: str = "encontrado DESC", limite: int = 500) -> list[dict]:
        return [decodificar(f) for f in self.db.execute(
            f"SELECT * FROM ofertas WHERE {where} ORDER BY {orden} LIMIT ?", (*params, limite))]

    # --- meta ---
    def meta(self, k: str, defecto=None):
        f = self.db.execute("SELECT v FROM meta WHERE k = ?", (k,)).fetchone()
        return f["v"] if f else defecto

    def poner_meta(self, k: str, v) -> None:
        with self.transaccion():
            self.db.execute("INSERT INTO meta(k, v) VALUES(?, ?) ON CONFLICT(k) DO UPDATE SET v = excluded.v",
                            (k, str(v)))

    def borrar_meta(self, k: str) -> None:
        with self.transaccion():
            self.db.execute("DELETE FROM meta WHERE k = ?", (k,))

    def ventanas_hoy(self, fecha: str) -> int:
        return int(self.meta(f"ventanas_{fecha}", 0) or 0)

    def abrir_ventana(self, id_: str, fecha: str, **campos) -> None:
        """Actualiza la oferta y suma una ventana al tope del día: las dos cosas o ninguna."""
        campos = _serializar(campos)
        with self.transaccion():
            self.db.execute("INSERT INTO meta(k, v) VALUES(?, '1') "
                            "ON CONFLICT(k) DO UPDATE SET v = CAST(v AS INTEGER) + 1", (f"ventanas_{fecha}",))
            self.db.execute(f"UPDATE ofertas SET {', '.join(f'{k} = ?' for k in campos)} WHERE id = ?",
                            [*campos.values(), id_])

    # --- "No me interesa" -> ajustes del filtro, sin reentrenar nada ---
    def guardar_feedback(self, id_: str, motivo: str, cuando: float | None = None) -> None:
        o = self.obtener(id_) or {}
        motivo = motivo if motivo in MOTIVOS_NO else "otro"
        with self.transaccion():
            self.db.execute("INSERT INTO feedback(id, cuando, motivo, empresa, titulo) VALUES(?, ?, ?, ?, ?)",
                            (id_, cuando or time.time(), motivo, o.get("empresa", ""), o.get("titulo", "")))

    def aprendido(self) -> dict:
        """Exclusiones que salen de los "No me interesa":
        - motivo empresa o estafa: esa empresa no vuelve a aparecer;
        - motivo no_encaja: una palabra del título repetida en 2+ descartes (y que no esté en
          ningún aviso abierto) pasa a excluir títulos."""
        empresas, palabras = set(), Counter()
        for f in self.db.execute("SELECT motivo, empresa, titulo FROM feedback"):
            if f["motivo"] in ("empresa", "estafa") and f["empresa"]:
                empresas.add(f["empresa"])
            elif f["motivo"] == "no_encaja":
                for p in set(normalizar(f["titulo"]).replace("/", " ").split()):
                    if len(p) > 2 and p not in GENERICAS and not p.isdigit():
                        palabras[p] += 1
        abiertas = {p for f in self.db.execute("SELECT titulo FROM ofertas WHERE estado = 'abierta'")
                    for p in normalizar(f["titulo"]).split()}
        titulo = sorted(p for p, n in palabras.items() if n >= 2 and p not in abiertas)
        return {"empresas": sorted(empresas), "titulo": titulo}


def decodificar(f: sqlite3.Row) -> dict:
    d = dict(f)
    for k, vacio in zip(_JSON, ({}, [], [], None, None), strict=True):
        try:
            d[k] = json.loads(d[k]) if d.get(k) else vacio
        except ValueError:
            d[k] = vacio
    return d
