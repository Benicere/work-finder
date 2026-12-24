"""Tests del ATS optimizer determinístico."""

from src.ats_optimizer import coverage, find_keywords, merge_keywords


def test_find_keywords_finds_listed_terms():
    """Encuentra las keywords que están en el texto, ignorando acentos."""
    text = "Buscamos perfil con React y Next.js. Valoramos diseño web y trabajo en equipo."
    kws = ["React", "Next.js", "diseño web", "Java"]
    found = find_keywords(text, kws)
    assert "React" in found
    assert "Next.js" in found
    assert "diseño web" in found  # matchea aunque el acento varíe
    assert "Java" not in found  # no debe matchear dentro de 'JavaScript' inexistente aquí


def test_find_keywords_respects_word_boundaries():
    """'react' no debe matchear dentro de 'reactivo'."""
    assert find_keywords("entorno reactivo", ["react"]) == []


def test_coverage_returns_fraction_found():
    """coverage devuelve la proporción correcta 0.0-1.0."""
    assert coverage(["a", "b"], ["a", "b", "c", "d"]) == 0.5
    assert coverage([], ["a"]) == 0.0
    assert coverage([], []) == 0.0  # sin keywords no rompe


def test_merge_keywords_keeps_order_without_duplicates():
    """merge_keywords pone primero las determinísticas y no duplica."""
    merged = merge_keywords(["React", "Next.js"], ["react", "TypeScript"])
    assert merged == ["React", "Next.js", "TypeScript"]  # 'react' no se duplica
