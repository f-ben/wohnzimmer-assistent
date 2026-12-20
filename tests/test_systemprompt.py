"""Systemprompt: eigene Vorlage, Zusatzregeln, Befehl zum Anlegen."""
from __future__ import annotations

from assistent.config import STANDARD, _mischen
from assistent.gehirn import SYSTEM_VORLAGE, GehirnBasis, vorlage_fuellen, vorlage_laden
from assistent.werkzeuge import Werkzeuge


def _cfg(tmp_path):
    c = _mischen(STANDARD, {})
    c["daten_ordner"] = tmp_path / "daten"
    c["basis_ordner"] = tmp_path
    return c


def _prompt(c):
    return GehirnBasis(c, Werkzeuge(c, ansage=print), c["claude"], websuche=False)._system_texte()[0]


def test_eingebaute_vorlage_und_zusatzregeln(tmp_path):
    c = _cfg(tmp_path)
    assert vorlage_laden(c) == (SYSTEM_VORLAGE, None)
    c["assistent"]["zusatz_regeln"] = "Nenn mich Chef."
    p = _prompt(c)
    assert p.startswith("Du bist Jarvis") and p.endswith("Zusätzliche Regeln vom Haushalt:\nNenn mich Chef.")
    assert "{" not in p


def test_eigene_datei_ersetzt_vorlage_und_wird_live_gelesen(tmp_path):
    c = _cfg(tmp_path)
    datei = tmp_path / "systemprompt.txt"
    datei.write_text("# Kopf\n# noch ein Kommentar\n\nIch bin {name}. JSON wie {\"a\": 1} bleibt.\n{notizen}",
                     encoding="utf-8")
    p = _prompt(c)
    assert p.startswith('Ich bin Jarvis. JSON wie {"a": 1} bleibt.') and "Kopf" not in p
    datei.write_text("Neu: {name}", encoding="utf-8")
    assert _prompt(c) == "Neu: Jarvis"                 # ohne Neustart


def test_leere_datei_nimmt_eingebaute(tmp_path):
    c = _cfg(tmp_path)
    (tmp_path / "systemprompt.txt").write_text("# nur Kommentar\n", encoding="utf-8")
    assert vorlage_laden(c)[1] is None


def test_vorlage_fuellen_unbekannte_platzhalter_bleiben():
    assert vorlage_fuellen("{name} {unbekannt}", {"name": "Jarvis"}) == "Jarvis {unbekannt}"


def test_anlegen_befehl(tmp_path, capsys):
    from assistent.__main__ import systemprompt_befehl

    c = _cfg(tmp_path)
    systemprompt_befehl(c, anlegen=True)
    datei = tmp_path / "systemprompt.txt"
    assert datei.exists() and SYSTEM_VORLAGE in datei.read_text(encoding="utf-8")
    assert vorlage_laden(c)[0].strip() == SYSTEM_VORLAGE.strip()   # Kopf wird abgeschnitten
    systemprompt_befehl(c, anlegen=True)
    assert "nicht überschrieben" in capsys.readouterr().out
    systemprompt_befehl(c, anlegen=False)
    aus = capsys.readouterr().out
    assert "Vorlage:" in aus and "Du bist Jarvis" in aus and "Jetzt ist" in aus


def test_link_regel_nur_in_app_und_web_chat(tmp_path):
    # Test 21.12.2026: mit „lies keine Adressen vor“ nannten Nemotron und Gemma auf „verlink mir das erste Rezept“
    # keine Adresse – in der App sind Links aber gewünscht; vorgelesen bleiben sie verboten
    from assistent.gehirn import LINK_REGEL, GehirnLokal

    cfg = _cfg(tmp_path)
    cfg["websuche"]["anbieter"] = "duckduckgo"
    cfg["gehirn"] = "lokal"   # sonst sucht Claude selbst und es gibt keine eigene Websuche
    cfg["lokal"]["url"] = "http://modell.invalid/v1"
    for modell in ("Qwen4-35B-A3B", "unsloth/NVIDIA-Nemotron-3.5-Bolt-E4B-GGUF"):   # voller und Kompakt-Prompt
        cfg["lokal"]["modell"] = modell
        g = GehirnLokal(cfg, Werkzeuge(cfg, ansage=lambda t: None))
        assert LINK_REGEL not in g._system_texte()[0]
        g.app = True
        fest = g._system_texte()[0]
        assert LINK_REGEL in fest and "lies keine Adressen vor" not in fest
