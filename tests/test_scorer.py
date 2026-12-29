"""Tests del filtro de exclusión barato (pre-IA) del scorer."""

from src.matcher.scorer import _excluded_by_filters


def test_rejects_senior_title():
    """Un título senior se excluye antes de gastar una llamada de IA."""
    job = {"title": "Senior Full Stack Developer", "description": "..."}
    assert _excluded_by_filters(job) is not None


def test_rejects_many_years_in_description():
    """La descripción que pide muchos años de experiencia se excluye."""
    job = {
        "title": "Web Developer",
        "description": "Requisito excluyente: 10+ years of experience with React.",
    }
    assert _excluded_by_filters(job) is not None


def test_accepts_junior_job():
    """Un aviso junior limpio NO es excluido por el filtro."""
    job = {
        "title": "Junior Frontend Developer",
        "description": "Buscamos perfil junior con ganas de aprender React y Next.js.",
    }
    assert _excluded_by_filters(job) is None
