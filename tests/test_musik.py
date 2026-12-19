"""Musik vom NAS: Bibliothek (Einlesen, Suche), Abspieler (mpv-Attrappe) und das Mpv-Protokoll."""
from __future__ import annotations

import json
import random
import socket
import threading
from pathlib import Path

import pytest

from assistent.bibliothek import Bibliothek, _aus_pfad, normalisieren
from assistent.musik import Mpv, MpvFehler, Musik, mpv_lautstaerke

# Pfad → Tags (wie tinytag sie liefern würde); None = Datei ohne lesbare Tags
SAMMLUNG = {
    "Die Ärzte/Die Bestie in Menschengestalt/01 Inside Out.mp3": ("Die Ärzte", "Die Bestie in Menschengestalt", "Inside Out", 1),
    "Die Ärzte/Die Bestie in Menschengestalt/02 Schrei nach Liebe.mp3": ("Die Ärzte", "Die Bestie in Menschengestalt", "Schrei nach Liebe", 2),
    "Die Ärzte/Die Bestie in Menschengestalt/03 Mein Baby war beim Frisör.mp3": ("Die Ärzte", "Die Bestie in Menschengestalt", "Mein Baby war beim Frisör", 3),
    "Die Ärzte/Planet Punk/01 Super drei.mp3": ("Die Ärzte", "Planet Punk", "Super drei", 1),
    "Die Ärzte/Planet Punk/02 Schunder-Song.mp3": ("Die Ärzte", "Planet Punk", "Schunder-Song", 2),
    "Queen/A Night at the Opera/11 Bohemian Rhapsody.ogg": ("Queen", "A Night at the Opera", "Bohemian Rhapsody", 11),
    "Queen/A Night at the Opera/02 Lazing on a Sunday Afternoon.ogg": ("Queen", "A Night at the Opera", "Lazing on a Sunday Afternoon", 2),
    "Queen/Greatest Hits/01 Bohemian Rhapsody.mp3": ("Queen", "Greatest Hits", "Bohemian Rhapsody", 1),
    "Hörspiele/Die drei Fragezeichen/Folge 1.mp3": None,
}


def _anlegen(ordner, dateien=SAMMLUNG):
    for rel in dateien:
        p = ordner / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x")


def _tags_aus(sammlung):
    def lesen(pfad):
        for rel, tags in sammlung.items():
            if pfad.replace("\\", "/").endswith(rel):
                if tags is None:
                    raise ValueError("keine Tags")
                k, a, t, n = tags
                return {"kuenstler": k, "album": a, "titel": t, "nummer": n, "cd": 0, "dauer": 180.0}
        raise AssertionError(pfad)
    return lesen


@pytest.fixture
def bib(tmp_path):
    ordner = tmp_path / "musik"
    _anlegen(ordner)
    (ordner / "Listen").mkdir()
    (ordner / "Listen" / "Party Mix.m3u").write_text(
        "#EXTM3U\n../Queen/A Night at the Opera/11 Bohemian Rhapsody.ogg\n"
        "D:\\Musik\\Die Ärzte\\Planet Punk\\01 Super drei.mp3\n", encoding="utf-8")
    b = Bibliothek(ordner, tmp_path / "daten" / "musik.db", tags_lesen=_tags_aus(SAMMLUNG))
    b.einlesen()
    yield b
    b.schliessen()


# ---------------------------------------------------------------- Bibliothek

def test_normalisieren():
    assert normalisieren("Die Ärzte – Schrei nach Liebe!") == "die aerzte schrei nach liebe"
    assert normalisieren("Simon & Garfunkel") == "simon und garfunkel"


def test_ohne_tags_zaehlt_der_pfad():
    assert _aus_pfad("Queen/Innuendo/03 Headlong.mp3") == {
        "kuenstler": "Queen", "album": "Innuendo", "titel": "Headlong", "nummer": 3, "cd": 0, "dauer": 0.0}


def test_einlesen(bib):
    info = bib.info()
    assert info["titel"] == 9 and info["listen"] == 1 and info["neu"] == 9 and not info["fehler"]
    assert info["eingelesen_um"] > 0


def test_erneut_einlesen_liest_nur_neues_und_entfernt_geloeschtes(tmp_path):
    ordner = tmp_path / "m"
    _anlegen(ordner)
    gelesen = []
    lesen = _tags_aus(SAMMLUNG)
    b = Bibliothek(ordner, tmp_path / "db", tags_lesen=lambda p: gelesen.append(p) or lesen(p))
    b.einlesen()
    assert len(gelesen) == 9
    gelesen.clear()
    (ordner / "Queen/Greatest Hits/01 Bohemian Rhapsody.mp3").unlink()
    info = b.einlesen()
    assert gelesen == [] and info["titel"] == 8
    b.schliessen()


def test_fehlender_ordner_meldet_fehler(tmp_path):
    b = Bibliothek(tmp_path / "gibtsnicht", tmp_path / "db")
    assert "nicht gefunden" in b.einlesen()["fehler"]
    b.schliessen()


def test_suche_album_in_reihenfolge(bib):
    e = bib.suchen("Die Bestie in Menschengestalt", "auto")
    assert e["art"] == "album" and e["name"] == "Die Bestie in Menschengestalt von Die Ärzte"
    assert [t["nummer"] for t in e["titel"]] == [1, 2, 3]


def test_suche_kuenstler_alles_von_ihm(bib):
    e = bib.suchen("die ärzte", "auto", zufall=random.Random(1))
    assert e["art"] == "kuenstler" and e["name"] == "Die Ärzte" and len(e["titel"]) == 5


def test_suche_titel_zuerst_dann_mehr_vom_kuenstler(bib):
    e = bib.suchen("Schrei nach Liebe", "titel")
    assert e["titel"][0]["titel"] == "Schrei nach Liebe" and e["name"] == "Schrei nach Liebe von Die Ärzte"
    assert len(e["titel"]) == 5


def test_suche_fuellwoerter_werden_ignoriert(bib):
    e = bib.suchen("das Album Planet Punk", "album")
    assert e["name"] == "Planet Punk von Die Ärzte" and len(e["titel"]) == 2


def test_suche_ganze_woerter_vorn(bib):
    """'unk' steckt in 'Punk', ist aber kein Wortanfang."""
    assert bib.suchen("unk", "auto")["titel"] == []


def test_suche_ordner_ohne_tags(bib):
    e = bib.suchen("drei fragezeichen", "auto")
    assert e["titel"] and e["titel"][0]["pfad"].startswith("Hörspiele/")


def test_suche_liste_aus_m3u(bib):
    e = bib.suchen("party mix", "auto")
    assert e["art"] == "liste" and [t["titel"] for t in e["titel"]] == ["Bohemian Rhapsody", "Super drei"]


def test_suche_alles(bib):
    assert len(bib.suchen("", "alles")["titel"]) == 9
    assert len(bib.suchen("", "auto", max_titel=3)["titel"]) == 3
    # „Spiel Musik“ / „spiel mal was“: nur Füllwörter → Zufall aus allem statt „nichts gefunden“
    assert bib.suchen("Musik", "auto")["art"] == "alles"
    assert bib.suchen("mal was", "auto")["art"] == "alles"


def test_durchsuchen_fuer_die_app(bib):
    e = bib.durchsuchen("queen")
    assert e["kuenstler"] == [{"name": "Queen", "titel": 3}]
    assert {a["name"] for a in e["alben"]} == {"A Night at the Opera", "Greatest Hits"}
    assert len(e["titel"]) == 3
    assert bib.durchsuchen("party")["listen"] == ["Party Mix"]


# ---------------------------------------------------------------- Abspieler (mpv-Attrappe)

class MpvAttrappe:
    def __init__(self):
        self.an = False
        self.liste: list[str] = []
        self.pos = -1
        self.pause = False
        self.volume = None
        self.befehle: list[tuple] = []
        self.starts = 0
        self.ao = "pipewire"

    def laeuft(self):
        return self.an

    def starten(self, lautstaerke):
        if not self.an:
            self.an, self.volume, self.starts = True, lautstaerke, self.starts + 1

    def befehl(self, *a):
        self.befehle.append(a)
        if a[0] == "loadlist":
            self.liste = open(a[1], encoding="utf-8").read().split("\n")[:-1]
            self.pos = 0
        elif a[0] == "playlist-next":
            self.pos += 1
        elif a[0] == "playlist-prev":
            self.pos -= 1
        elif a[0] == "playlist-remove":
            self.liste.pop(a[1])
        elif a[0] == "loadfile":
            self.liste.append(a[1])
        elif a[0] == "set_property":
            self.setzen(a[1], a[2])

    def lesen(self, name, standard=None):
        if not self.an:
            return standard
        return {"playlist-pos": self.pos, "pause": self.pause, "idle-active": self.pos < 0,
                "volume": self.volume, "time-pos": 12.0, "duration": 180.0, "current-ao": self.ao,
                "mute": False, "path": self.liste[self.pos] if 0 <= self.pos < len(self.liste) else None,
                }.get(name, standard)

    def setzen(self, name, wert):
        if name == "pause":
            self.pause = wert
        elif name == "volume":
            self.volume = wert
        elif name == "playlist-pos":
            self.pos = wert

    def beenden(self):
        self.an, self.pos = False, -1


@pytest.fixture
def musik(bib, tmp_path):
    cfg = {"daten_ordner": str(tmp_path / "daten"),
           "musik": {"ordner": str(bib.ordner), "lautstaerke": 40, "schritt": 10, "freigabe": "//nas/musik"}}
    return Musik(cfg, bibliothek=bib, mpv=MpvAttrappe(), zufall=random.Random(3), beobachten=False)


def test_album_abspielen(musik):
    text = musik.abspielen("Planet Punk", "album")
    assert text == "Spiele das Album Planet Punk von Die Ärzte (2 Titel)."
    assert musik.mpv.liste[0].endswith("01 Super drei.mp3") and musik.mpv.pause is False
    assert musik.status()["zustand"] == "spielt" and musik.status()["titel"]["titel"] == "Super drei"


def test_nichts_gefunden(musik):
    assert "nichts gefunden" in musik.abspielen("Helene Fischer")
    assert not musik.mpv.an


def test_leere_bibliothek_startet_einlesen(tmp_path):
    b = Bibliothek(tmp_path / "leer", tmp_path / "db")
    (tmp_path / "leer").mkdir()
    gestartet = []
    b.im_hintergrund_einlesen = lambda: gestartet.append(1) or True
    m = Musik({"daten_ordner": str(tmp_path), "musik": {"ordner": str(tmp_path / "leer")}}, bibliothek=b,
              mpv=MpvAttrappe(), beobachten=False)
    assert "lese sie jetzt ein" in m.abspielen("Queen") and gestartet == [1]
    b.schliessen()


def test_naechstes_vorheriges_nochmal(musik):
    musik.abspielen("Die Bestie in Menschengestalt", "album")
    assert musik.steuern("naechstes") == "Nächster Titel: Schrei nach Liebe von Die Ärzte."
    assert musik.steuern("naechstes").startswith("Nächster Titel: Mein Baby")
    assert musik.steuern("naechstes") == "Das war der letzte Titel."
    # „das letzte Lied nochmal“
    assert musik.steuern("vorheriges") == "Noch einmal: Schrei nach Liebe von Die Ärzte."
    assert musik.steuern("nochmal").startswith("Noch einmal von vorn: Schrei nach Liebe")
    assert musik.mpv.befehle[-1] == ("seek", 0, "absolute")
    musik.mpv.pos = 0
    assert musik.steuern("vorheriges").startswith("Das ist der erste Titel")


def test_lauter_leiser_wird_gemerkt(musik, tmp_path):
    musik.abspielen("Queen", "kuenstler")
    assert musik.steuern("lauter") == "Musik auf 50 Prozent." and musik.mpv.volume == mpv_lautstaerke(50)
    assert musik.steuern("leiser", 30) == "Musik auf 20 Prozent."
    assert musik.steuern("lautstaerke", 150) == "Musik auf 100 Prozent."
    assert musik.steuern("lautstaerke") == "Die Musik steht auf 100 Prozent."
    assert json.loads((tmp_path / "daten" / "musik.json").read_text())["lautstaerke"] == 100


def test_pause_weiter_stopp(musik):
    assert musik.steuern("pause") == "Es läuft gerade keine Musik."
    musik.abspielen("Planet Punk")
    musik.steuern("naechstes")
    assert musik.steuern("pause") == "Musik pausiert." and musik.mpv.pause
    assert musik.status()["zustand"] == "pause"
    assert musik.steuern("weiter") == "Musik läuft weiter." and not musik.mpv.pause
    assert musik.steuern("stopp") == "Musik gestoppt." and not musik.mpv.an
    assert musik.status()["zustand"] == "gestoppt"
    # weiter nach stopp: mpv neu, am selben Titel
    assert musik.steuern("weiter") == "Weiter mit Schunder-Song von Die Ärzte."
    assert musik.mpv.an and musik.mpv.pos == 1 and musik.mpv.starts == 2


def test_info(musik):
    assert musik.steuern("info") == "Es läuft gerade keine Musik."
    musik.abspielen("Bohemian Rhapsody", "titel")
    assert musik.steuern("info").startswith("Gerade läuft: Bohemian Rhapsody von Queen aus dem Album")


def test_mischen_laesst_laufenden_titel(musik):
    musik.abspielen("Die Ärzte", "kuenstler")
    erster = musik.liste[0]
    assert musik.steuern("mischen") == "Die nächsten Titel sind gemischt."
    assert musik.liste[0] == erster and len(musik.liste) == 5 and len(musik.mpv.liste) == 5


def test_unbekannte_aktion(musik):
    musik.abspielen("Queen")
    assert musik.steuern("rueckwaerts").startswith("Unbekannte Aktion")


# ---------------------------------------------------------------- Zusammenspiel mit dem Assistenten

def test_gespraech_pausiert_und_setzt_fort(musik):
    musik.abspielen("Queen")
    musik.assistent_beginnt()
    assert musik.mpv.pause
    assert musik.status()["zustand"] == "pause"
    musik.assistent_fertig()
    assert not musik.mpv.pause


def test_pause_im_gespraech_bleibt_pause(musik):
    """„Alexa, Pause“: nach der Antwort darf die Musik nicht wieder loslaufen."""
    musik.abspielen("Queen")
    musik.assistent_beginnt()
    musik.steuern("pause")
    musik.assistent_fertig()
    assert musik.mpv.pause


def test_naechstes_im_gespraech_spielt_erst_danach(musik):
    musik.abspielen("Planet Punk")
    musik.steuern("pause")
    musik.assistent_beginnt()                   # Musik war pausiert
    musik.steuern("naechstes")                  # „nächstes Lied“ heißt auch: spiel
    assert musik.mpv.pause                      # solange der Assistent spricht, noch still
    musik.assistent_fertig()
    assert not musik.mpv.pause and musik.mpv.pos == 1


def test_abspielen_im_gespraech_startet_nach_der_antwort(musik):
    musik.assistent_beginnt()
    musik.abspielen("Queen")
    assert musik.mpv.pause
    musik.assistent_fertig()
    assert not musik.mpv.pause


def test_gespraech_ohne_musik_aendert_nichts(musik):
    musik.assistent_beginnt()
    musik.assistent_fertig()
    assert not musik.mpv.an


def test_gespraech_leiser_statt_pause(musik):
    musik.m["beim_sprechen"] = "leiser"
    musik.m["leiser_prozent"] = 25
    musik.abspielen("Queen")
    musik.assistent_beginnt()
    assert not musik.mpv.pause and musik.mpv.volume == mpv_lautstaerke(10)
    musik.steuern("lauter")                     # gilt für die echte Lautstärke
    assert musik.mpv.volume == mpv_lautstaerke(12)
    musik.assistent_fertig()
    assert musik.mpv.volume == mpv_lautstaerke(50)


def test_doppelter_beginn_zaehlt_einmal(musik):
    """Wake Word während der Antwort (Unterbrechen): ein zweites beginnt darf nichts verschlucken."""
    musik.abspielen("Queen")
    musik.assistent_beginnt()
    musik.assistent_beginnt()
    musik.assistent_fertig()
    assert not musik.mpv.pause


def test_wachhund_beendet_mpv_nach_dem_ende(musik):
    jetzt = [0.0]
    musik._zeit = lambda: jetzt[0]
    musik.abspielen("Queen")
    musik.mpv.pos = -1                          # Liste zu Ende → mpv im Leerlauf
    musik.pruefen()
    jetzt[0] = 400
    musik.pruefen()
    assert not musik.mpv.an


def test_app_spielt_eintraege(musik, bib):
    titel = bib.durchsuchen("queen")["titel"]
    s = musik.eintraege_abspielen(titel, start=1, name="Queen")
    assert s["zustand"] == "spielt" and s["position"] == 1 and s["name"] == "Queen"
    assert musik.eintraege_abspielen([]) == {"fehler": "Keine Titel"}


def test_eingerichtet(musik, tmp_path):
    assert musik.eingerichtet()
    musik.m["freigabe"] = ""
    assert musik.eingerichtet()                 # Titel in der Bibliothek reichen
    musik.m["aktiv"] = False
    assert not musik.eingerichtet()


# ---------------------------------------------------------------- Mpv-Protokoll (Socket-Attrappe)

class ProzessAttrappe:
    pid = 4711

    def __init__(self):
        self.ende = None

    def poll(self):
        return self.ende

    def wait(self, timeout=None):
        self.ende = 0
        return 0

    def kill(self):
        self.ende = -9


def _mpv_mit_gegenstelle(tmp_path, antworten):
    """mpv über ein Socket-Paar: die Gegenstelle schickt erst ein Ereignis, dann die passende Antwort."""
    ich, gegen = socket.socketpair()
    gestartet = []

    def bedienen():
        puffer = b""
        while True:
            try:
                stueck = gegen.recv(4096)
            except OSError:
                return
            if not stueck:
                return
            puffer += stueck
            while b"\n" in puffer:
                zeile, puffer = puffer.split(b"\n", 1)
                anfrage = json.loads(zeile)
                daten, fehler = antworten(anfrage["command"])
                gegen.sendall(b'{"event":"property-change"}\n' + json.dumps(
                    {"request_id": anfrage["request_id"], "error": fehler, "data": daten}).encode() + b"\n")

    threading.Thread(target=bedienen, daemon=True).start()
    (tmp_path / "mpv.log").write_text("alter Lauf")
    mpv = Mpv(tmp_path / "s.sock", oeffnen=lambda befehl, **kw: gestartet.append(befehl) or ProzessAttrappe(),
              verbinden=lambda pfad, t: ich, schlafen=lambda s: None, log_pfad=tmp_path / "mpv.log")
    return mpv, gestartet


def test_mpv_protokoll(tmp_path):
    def antworten(befehl):
        if befehl == ["get_property", "volume"]:
            return 40.0, "success"
        if befehl[:2] == ["get_property", "gibtsnicht"]:
            return None, "property not found"
        return None, "success"

    mpv, gestartet = _mpv_mit_gegenstelle(tmp_path, antworten)
    mpv.starten(35)
    assert mpv.laeuft()
    assert "--volume=35" in gestartet[0] and "--no-video" in gestartet[0]
    assert f"--log-file={tmp_path / 'mpv.log'}" in gestartet[0]
    assert not (tmp_path / "mpv.log").exists()          # altes Log weg: es zeigt immer den laufenden mpv
    assert any(o.startswith("--input-ipc-server=") for o in gestartet[0])
    assert mpv.lesen("volume") == 40.0
    assert mpv.lesen("gibtsnicht", "x") == "x"
    with pytest.raises(MpvFehler):
        mpv.befehl("get_property", "gibtsnicht")
    mpv.beenden()
    assert not mpv.laeuft()


def test_mpv_fehlt(tmp_path):
    def oeffnen(*a, **kw):
        raise FileNotFoundError("mpv")

    with pytest.raises(MpvFehler, match="nicht installiert"):
        Mpv(tmp_path / "s", oeffnen=oeffnen).starten(40)


# ---------------------------------------------------------------- Lautstärke und Audioausgabe (kein Ton, 19.12.2026)

def test_lautstaerke_wie_die_stimme():
    """Regression: mpv rechnet kubisch – 40 % waren dort nur 6 % Pegel (−24 dB), die Musik war kaum zu hören.
    Jetzt dieselbe Kurve wie audio.Lautsprecher: Pegel = (Prozent/100) ** 1,6."""
    for p in (0, 10, 40, 60, 70, 100):
        pegel_mpv = (mpv_lautstaerke(p) / 100) ** 3
        assert abs(pegel_mpv - (p / 100) ** 1.6) < 0.005, p
    assert mpv_lautstaerke(40) > 60 and mpv_lautstaerke(150) == 100 and mpv_lautstaerke(-5) == 0


def test_start_mit_umgerechneter_lautstaerke(musik):
    musik.abspielen("Queen")
    assert musik.mpv.volume == mpv_lautstaerke(40)


def test_standard_lautstaerke_ist_60():
    from assistent.config import STANDARD

    assert STANDARD["musik"]["lautstaerke"] == 60


def test_ausgabe_pruefen_meldet_fehlende_ausgabe(musik, caplog):
    musik.abspielen("Queen")
    musik.mpv.ao = None
    with caplog.at_level("INFO"):
        assert not musik.ausgabe_pruefen()
    assert "keine Audioausgabe" in caplog.text and "mpv.log" in caplog.text
    musik.mpv.ao = "pipewire"
    caplog.clear()
    with caplog.at_level("INFO"):
        assert musik.ausgabe_pruefen()
    assert "Musik spielt über pipewire" in caplog.text


def test_ausgabe_pruefen_pausiert_ist_kein_fehler(musik, caplog):
    musik.assistent_beginnt()
    musik.abspielen("Queen")                    # im Gespräch: startet pausiert, noch keine Ausgabe nötig
    musik.mpv.ao = None
    assert musik.ausgabe_pruefen() and "keine Audioausgabe" not in caplog.text


# ---------------------------------------------------------------- „Alexa, Stopp“ bei laufender Musik (19.12.2026)

def test_stoppwort_haelt_musik_an(musik):
    """Regression: „Stopp“ wurde als Stoppwort abgefangen, die Musik lief nach dem Gespräch einfach weiter."""
    musik.eintraege_abspielen(musik.bibliothek.durchsuchen("queen")["titel"], name="Queen")   # aus dem App-Reiter
    musik.assistent_beginnt()
    assert musik.stoppwort()
    musik.assistent_fertig()
    assert musik.mpv.pause and musik.status()["zustand"] == "pause"
    assert musik.steuern("weiter") == "Musik läuft weiter." and not musik.mpv.pause


def test_stoppwort_im_leiser_modus(musik):
    musik.m["beim_sprechen"] = "leiser"
    musik.abspielen("Queen")
    musik.assistent_beginnt()
    assert not musik.mpv.pause
    assert musik.stoppwort()
    musik.assistent_fertig()
    assert musik.mpv.pause and musik.mpv.volume == mpv_lautstaerke(40)


def test_stoppwort_ohne_musik(musik):
    musik.assistent_beginnt()
    assert not musik.stoppwort()
    musik.assistent_fertig()
    assert not musik.mpv.an


# ---------------------------------------------------------------- Künstler aus dem Dateinamen (Log vom 19.12.2026)

@pytest.mark.parametrize("pfad, kuenstler, titel, nummer", [
    # ohne Tags hieß das „So Lonely von Auto“ – „Auto“ ist nur der Ordner
    ("Auto/Police - So Lonely.mp3", "Police", "So Lonely", 0),
    ("MusikFJ/Manfred Mann's Earth Band - Blinded by the Light.mp3", "Manfred Mann's Earth Band", "Blinded by the Light", 0),
    ("Auto/The Prodigy - Breathe (Zeds Dead Remix).mp3", "The Prodigy", "Breathe (Zeds Dead Remix)", 0),
    ("Auto/Sammlung/07 - Queen – Bohemian Rhapsody.mp3", "Queen", "Bohemian Rhapsody", 7),
    ("Rock/2 Unlimited - No Limit.mp3", "2 Unlimited", "No Limit", 0),          # Bandname, keine Titelnummer
    ("Queen/Innuendo/03 Headlong.mp3", "Queen", "Headlong", 3),                 # ohne „ - “: Ordnerstruktur wie bisher
    ("Auto/AC-DC/Thunderstruck.mp3", "Auto", "Thunderstruck", 0),               # „-“ ohne Leerzeichen trennt nicht
])
def test_kuenstler_aus_dem_dateinamen(pfad, kuenstler, titel, nummer):
    d = _aus_pfad(pfad)
    assert (d["kuenstler"], d["titel"], d["nummer"]) == (kuenstler, titel, nummer)


def test_kuenstler_aus_dem_titel_tag(tmp_path):
    """Titel-Tag „Police - So Lonely“ ohne Künstler-Tag (typisch für Dateien aus dem Netz)."""
    ordner = tmp_path / "m"
    dateien = {"Auto/track1.mp3": {"titel": "Police - So Lonely"},
               "Auto/track2.mp3": {"titel": "Message in a Bottle", "kuenstler": "The Police - Live"},
               "Auto/track3.mp3": {"titel": "Roxanne"}}
    _anlegen(ordner, dateien)

    def lesen(pfad):
        return dateien[Path(pfad).relative_to(ordner).as_posix()]

    b = Bibliothek(ordner, tmp_path / "db", tags_lesen=lesen)
    b.einlesen()
    titel = {t["titel"]: t["kuenstler"] for t in b.durchsuchen("auto")["titel"]}
    assert titel == {"So Lonely": "Police", "Message in a Bottle": "The Police - Live", "Roxanne": ""}
    assert b.suchen("Police", "kuenstler")["name"] == "Police"
    b.schliessen()


def test_neue_auswertung_liest_alles_neu(tmp_path):
    """Nach dem Update muss die vorhandene Sammlung einmal ganz neu gelesen werden, sonst bliebe „… von Auto“."""
    import assistent.bibliothek as bibmodul

    ordner = tmp_path / "m"
    _anlegen(ordner)
    gelesen = []
    lesen = _tags_aus(SAMMLUNG)
    b = Bibliothek(ordner, tmp_path / "db", tags_lesen=lambda p: gelesen.append(p) or lesen(p))
    b.einlesen()
    assert not b.veraltet() and len(gelesen) == 9
    with b._lock, b._db:                                  # Stand von vor dem Update: andere Version
        b._db.execute("UPDATE info SET wert = '1' WHERE schluessel = 'version'")
    assert b.veraltet()
    gelesen.clear()
    b.einlesen()
    assert len(gelesen) == 9 and not b.veraltet()
    gelesen.clear()
    b.einlesen()
    assert gelesen == []                                  # danach wieder nur Neues
    assert bibmodul.AUSWERTUNG_VERSION >= 2
    b.schliessen()


def test_wachhund_liest_veraltete_sammlung_neu(musik):
    gestartet = []
    musik.bibliothek.im_hintergrund_einlesen = lambda: gestartet.append(1) or True
    musik.m["einlesen_stunden"] = 0                       # sonst wäre es nur „fällig“, nicht „veraltet“
    musik.pruefen()
    assert gestartet == []
    with musik.bibliothek._lock, musik.bibliothek._db:
        musik.bibliothek._db.execute("DELETE FROM info WHERE schluessel = 'version'")
    musik.pruefen()
    assert gestartet == [1]


def test_standard_stuendlich_einlesen(musik):
    """Ben, 19.12.2026: bei einer Neuinstallation jede Stunde nach neuen Liedern schauen."""
    import time as zeit

    from assistent.config import STANDARD

    assert STANDARD["musik"]["einlesen_stunden"] == 1
    musik.m.pop("einlesen_stunden", None)                 # Standard des Moduls, falls der Schlüssel fehlt
    gestartet = []
    musik.bibliothek.im_hintergrund_einlesen = lambda: gestartet.append(1) or True
    musik.pruefen()
    assert gestartet == []                                # gerade erst eingelesen
    with musik.bibliothek._lock, musik.bibliothek._db:
        musik.bibliothek._db.execute("UPDATE info SET wert = ? WHERE schluessel = 'eingelesen_um'",
                                     (str(zeit.time() - 3700),))
    musik.pruefen()
    assert gestartet == [1]
