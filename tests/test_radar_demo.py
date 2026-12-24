"""El ejemplo usa el motor de producción y descarta su base temporal."""

from src.radar import demo


def test_demo_no_necesita_configuracion_personal(monkeypatch, tmp_path):
    monkeypatch.setenv("WF_DATOS", str(tmp_path))
    monkeypatch.setenv("WF_PERFIL", str(tmp_path / "inexistente.yaml"))
    monkeypatch.setenv("WF_UMBRAL", "100")
    filas, duplicadas = demo.simular()
    assert [f["destino"] for f in filas] == ["ventana", "lista", "descartada"]
    assert duplicadas == 1
    assert not list(tmp_path.iterdir())
