"""Tests de los scripts de PowerShell (no se ejecutan: se revisa el archivo)."""

from pathlib import Path


def test_ps1_tienen_bom_utf8():
    """PowerShell 5.1 lee mal los acentos de un .ps1 sin BOM."""
    root = Path(__file__).parents[1]
    for ps1 in [root / "setup.ps1", *(root / "pc").glob("*.ps1")]:
        assert ps1.read_bytes().startswith(b"\xef\xbb\xbf"), ps1.name
