"""Tests de src/radar/almacen.py: feedback aprendido, dedup por clave y esquema de la tabla."""

import sqlite3

from src.radar.almacen import COLUMNAS, COLUMNAS_NUEVAS, ESQUEMA, Almacen


def test_dos_no_encaja_aprenden_palabra_del_titulo(tmp_path):
    db = Almacen(tmp_path / "r.db")
    for i, t in enumerate(("Shopify Developer", "Shopify Theme Dev", "React Developer")):
        db.insertar({"id": f"x:{i}", "titulo": t, "empresa": f"E{i}", "estado": "descartada"})
        db.guardar_feedback(f"x:{i}", "no_encaja")
    assert db.aprendido()["titulo"] == ["shopify"]


def test_clave_vacia_no_deduplica(tmp_path):
    assert Almacen(tmp_path / "radar.db").existe_clave("") is None


def test_dedup_por_clave_vence(tmp_path):
    """La dedup por empresa+título solo mira lo encontrado después del corte (el motor lo calcula con
    filtro.DIAS_DEDUP, el mismo valor que usa el VPS)."""
    db = Almacen(tmp_path / "radar.db")
    db.insertar({"id": "x:1", "clave": "acme|react developer", "titulo": "React Developer", "encontrado": 1000.0})
    assert db.existe_clave("acme|react developer", 0) == "x:1"
    assert db.existe_clave("acme|react developer", 1000.0 + 1) is None


def test_columnas_coincide_con_la_tabla(tmp_path):
    db = Almacen(tmp_path / "radar.db")
    assert COLUMNAS == {r["name"] for r in db.db.execute("PRAGMA table_info(ofertas)")}


def test_base_anterior_recibe_las_columnas_nuevas_sin_perder_filas(tmp_path):
    """CREATE TABLE IF NOT EXISTS no cambia una tabla que ya existe: radar.db es anterior al resumen."""
    ruta = tmp_path / "radar.db"
    vieja = sqlite3.connect(ruta)
    vieja.executescript(ESQUEMA)
    for c in COLUMNAS_NUEVAS:
        vieja.execute(f"ALTER TABLE ofertas DROP COLUMN {c}")
    vieja.execute("INSERT INTO ofertas(id, titulo) VALUES('x:1', 'React Developer')")
    vieja.commit()
    vieja.close()
    Almacen(ruta).cerrar()
    db = Almacen(ruta)               # abrirla otra vez no vuelve a agregarlas
    assert COLUMNAS == {r["name"] for r in db.db.execute("PRAGMA table_info(ofertas)")}
    o = db.obtener("x:1")
    assert o["titulo"] == "React Developer" and o["resumen"] is None and o["resumen_estado"] == ""


def test_resumen_vuelve_de_la_base_como_diccionario(tmp_path):
    db = Almacen(tmp_path / "radar.db")
    db.insertar({"id": "x:1", "titulo": "React Developer"})
    db.actualizar("x:1", resumen={"sueldo": "USD 900"})
    assert db.obtener("x:1")["resumen"] == {"sueldo": "USD 900"}
