"""Gemeinsames für alle Tests."""
import pytest


@pytest.fixture(autouse=True)
def _werkzeuge_nativ(monkeypatch, request):
    """Die Attrappen-Server in den Tests verstehen Werkzeuge. Ohne das schickte das lokale Gehirn vor der ersten
    Frage zwei Prüfanfragen (werkzeuge: auto) und verbrauchte damit die vorbereiteten Antworten.
    Tests der Prüfung selbst setzen die Markierung @pytest.mark.werkzeuge_pruefen."""
    if request.node.get_closest_marker("werkzeuge_pruefen"):
        return
    from assistent.gehirn import GehirnLokal

    monkeypatch.setattr(GehirnLokal, "_werkzeuge_pruefen", lambda self: "nativ")


def pytest_configure(config):
    config.addinivalue_line("markers", "werkzeuge_pruefen: echte Prüfung, ob der Server Werkzeuge versteht")
