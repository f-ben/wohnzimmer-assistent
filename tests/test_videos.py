"""Videos im Chat (App und Web-Chat): Adressen erkennen, Werkzeug video_zeigen, Ereignis „videos“, Web-Chat-Player.
Dazu: Systemprompt im Webinterface bearbeiten (System → Systemprompt)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parent))

from assistent import steuerung  # noqa: E402
from assistent.config import STANDARD, _mischen  # noqa: E402
from assistent.gehirn import VIDEO_WERKZEUG, gehirn_erstellen, video_suchbegriff, vorlage_laden  # noqa: E402
from assistent.videos import karte_pruefen, seiten_meta, video_aus_adresse  # noqa: E402
from assistent.werkzeuge import Werkzeuge  # noqa: E402
from test_lokal import Attrappe, _aufrufe, _text  # noqa: E402
from test_steuerung import _assistent, _ereignisse, _post  # noqa: E402
from test_web import _chat_logik, web  # noqa: E402,F401

ARD = ("https://www.ardmediathek.de/video/die-maus/flugzeugbau-teil-1/wdr/"
       "Y3JpZDovL3dkci5kZS9CZWl0cmFnLTk3NWY3ZGQ4LTBkNWMtNDI5Ni04MTUzLTU3ZmRjNDlmN2Y4MA")
YT = "dQw4w9WgXcQ"


@pytest.fixture
def cfg(tmp_path):
    c = _mischen(STANDARD, {"gehirn": "lokal", "lokal": {"modell": "Qwen4-35B-A3B", "url": "http://127.0.0.1:9/v1"}})
    c["daten_ordner"] = tmp_path
    return c


# ---------------------------------------------------------------- Adressen erkennen

@pytest.mark.parametrize("url", [
    f"https://www.youtube.com/watch?v={YT}&t=42s", f"https://youtu.be/{YT}?si=abc", f"https://m.youtube.com/watch?v={YT}",
    f"https://www.youtube.com/shorts/{YT}", f"https://www.youtube-nocookie.com/embed/{YT}",
])
def test_youtube_in_allen_formen(url):
    k = video_aus_adresse(url, "Titel")
    assert k["art"] == "youtube" and k["quelle"] == "YouTube" and k["titel"] == "Titel"
    assert k["url"] == f"https://www.youtube.com/watch?v={YT}"
    assert k["einbetten"] == f"https://www.youtube-nocookie.com/embed/{YT}"   # ohne Werbe-Cookies
    assert k["vorschau"] == f"https://i.ytimg.com/vi/{YT}/hqdefault.jpg"


def test_vimeo_dailymotion_und_mediatheken():
    assert video_aus_adresse("https://vimeo.com/76979871")["einbetten"] == "https://player.vimeo.com/video/76979871"
    assert video_aus_adresse("https://www.dailymotion.com/video/x8abc12_titel")["einbetten"] == \
        "https://www.dailymotion.com/embed/video/x8abc12"
    # Die Seite aus dem Log vom 21.12.2026: Mediathek – Karte ohne Player (Antippen öffnet die Seite)
    ard = video_aus_adresse(ARD)
    assert ard["art"] == "mediathek" and ard["quelle"] == "ARD Mediathek" and ard["einbetten"] == ""
    assert video_aus_adresse("https://www.zdf.de/dokumentation/terra-x/flugzeuge-100.html")["quelle"] == "ZDF"
    assert video_aus_adresse("https://www.arte.tv/de/videos/123456-000-A/titel/")["quelle"] == "arte"


@pytest.mark.parametrize("url", [
    "https://www.ardmediathek.de/", "https://www.youtube.com/watch?v=kurz", "https://www.youtube.com/@kanal",
    "https://vimeo.com/kanal", "https://www.chefkoch.de/rezepte/1/Kuchen.html", "javascript:alert(1)", "",
    "ftp://youtu.be/" + YT,
])
def test_keine_video_seiten(url):
    assert video_aus_adresse(url) is None


def test_fremde_karten_werden_geprueft():
    # Player nur von bekannten Anbietern und nur über https – sonst öffnet die Karte die Seite
    k = karte_pruefen({"url": "https://video.test/1", "einbetten": "https://evil.test/embed", "dauer": 754})
    assert k["einbetten"] == "" and k["dauer"] == "12:34" and k["quelle"] == "video.test"
    assert karte_pruefen({"url": "javascript:alert(1)"}) is None
    assert karte_pruefen({"url": "https://v.test/", "dauer": "1:02:03"})["dauer"] == "1:02:03"
    assert karte_pruefen({"url": "https://v.test/", "dauer": "lang"})["dauer"] == ""


def test_seiten_meta_liest_og_angaben():
    html = ('<html><head><meta property="og:title" content="Die Maus &amp; Flugzeuge">'
            "<meta content='https://img.test/maus.jpg' property='og:image'>"
            '<meta property="og:type" content="video.episode"><meta property="og:video:duration" content="1500">'
            '<meta property="og:title" content="zweiter Titel zählt nicht"></head>')
    assert seiten_meta(html) == {"og:title": "Die Maus & Flugzeuge", "og:image": "https://img.test/maus.jpg",
                                 "og:type": "video.episode", "og:video:duration": "1500"}


# ---------------------------------------------------------------- Werkzeuge: Suche und Karte

def _werkzeuge(cfg, antworten: dict, aufrufe=None):
    cfg["websuche"].update(anbieter="searxng, duckduckgo", searxng_url="http://searx.test/")
    w = Werkzeuge(cfg, ansage=lambda t: None)
    w._oeffentlich = lambda host: True

    def antworten_fuer(req: httpx.Request):
        if aufrufe is not None:
            aufrufe.append(req)
        for anfang, antwort in antworten.items():
            if str(req.url).startswith(anfang):
                return antwort(req) if callable(antwort) else antwort
        return httpx.Response(404)

    w.http = httpx.Client(transport=httpx.MockTransport(antworten_fuer))
    return w


def test_videosuche_ueber_searxng(cfg):
    aufrufe = []
    w = _werkzeuge(cfg, {"http://searx.test/search": httpx.Response(200, json={"results": [
        {"url": f"https://www.youtube.com/watch?v={YT}", "title": "Flugzeug bauen", "thumbnail": "", "length": "8:05"},
        {"url": f"https://youtu.be/{YT}", "title": "doppelt"},
        {"url": "https://video.test/clip", "title": "Flugzeug bauen, anderes Portal", "thumbnail": "/bild.jpg"},
        {"url": "javascript:alert(1)", "title": "böse"},
    ]})}, aufrufe)
    karten = w.videos_suchen("Flugzeug bauen", 3)
    assert [k["titel"] for k in karten] == ["Flugzeug bauen", "Flugzeug bauen, anderes Portal"]
    assert karten[0]["dauer"] == "8:05" and karten[0]["einbetten"].startswith("https://www.youtube-nocookie.com/")
    assert karten[1] == {"url": "https://video.test/clip", "titel": "Flugzeug bauen, anderes Portal", "vorschau": "http://searx.test/bild.jpg",
                         "quelle": "video.test", "art": "video", "einbetten": "", "dauer": ""}
    q = dict(aufrufe[0].url.params)
    assert q["categories"] == "videos" and q["safesearch"] == "1"


def test_videosuche_reserve_duckduckgo(cfg, monkeypatch):
    import ddgs

    class FakeDDGS:
        def __init__(self, timeout=None):
            pass

        def videos(self, anfrage, region=None, safesearch=None, max_results=None):
            assert safesearch == "moderate"
            return [{"content": f"https://www.youtube.com/watch?v={YT}", "title": "Brot backen", "duration": "4:12",
                     "images": {"large": "https://img.test/gross.jpg"}}]

    monkeypatch.setattr(ddgs, "DDGS", FakeDDGS)
    w = _werkzeuge(cfg, {"http://searx.test/": httpx.Response(500)})
    k = w.videos_suchen("Brot backen")
    assert len(k) == 1 and k[0]["vorschau"] == "https://img.test/gross.jpg" and k[0]["dauer"] == "4:12"


def test_video_karte_youtube_titel_und_erfundene_videos(cfg):
    w = _werkzeuge(cfg, {"https://www.youtube.com/oembed": lambda req: httpx.Response(200, json={"title": "Echtes Video"})
                         if YT in str(req.url) else httpx.Response(404)})
    assert w.video_karte(f"https://youtu.be/{YT}")["titel"] == "Echtes Video"
    # Kleine Modelle erfinden Kennungen: YouTube kennt sie nicht → keine kaputte Karte
    assert w.video_karte("https://www.youtube.com/watch?v=AAAAAAAAAAA") is None
    gesperrt = _werkzeuge(cfg, {"https://www.youtube.com/oembed": httpx.Response(401)})
    assert gesperrt.video_karte(f"https://youtu.be/{YT}")["einbetten"] == ""   # Einbetten verboten → YouTube öffnen


def test_video_karte_mediathek_mit_vorschau_aus_der_seite(cfg):
    seite = ('<html><head><meta property="og:title" content="Die Maus - Flugzeugbau (Teil 1)">'
             '<meta property="og:image" content="https://img.ard.de/maus.jpg"></head><body>…</body></html>')
    w = _werkzeuge(cfg, {ARD: httpx.Response(200, text=seite, headers={"content-type": "text/html; charset=utf-8"})})
    k = w.video_karte(ARD)
    assert k["titel"] == "Die Maus - Flugzeugbau (Teil 1)" and k["vorschau"] == "https://img.ard.de/maus.jpg"
    assert k["art"] == "mediathek" and k["einbetten"] == ""
    # Seite nicht erreichbar: Karte trotzdem (ohne Bild)
    assert _werkzeuge(cfg, {}).video_karte(ARD)["vorschau"] == ""


def test_unbekannte_seite_nur_mit_og_video(cfg):
    video = '<meta property="og:type" content="video.other"><meta property="og:title" content="Clip">'
    w = _werkzeuge(cfg, {"https://clips.test/1": httpx.Response(200, text=video, headers={"content-type": "text/html"}),
                         "https://blog.test/": httpx.Response(200, text="<p>Text</p>", headers={"content-type": "text/html"})})
    assert w.video_karte("https://clips.test/1")["titel"] == "Clip"
    assert w.video_karte("https://blog.test/") is None


def test_heimnetz_wird_nicht_abgefragt(cfg):
    w = _werkzeuge(cfg, {})
    w._oeffentlich = lambda host: False
    assert w._seitenanfang("http://192.168.100.51:8123/") == ""


# ---------------------------------------------------------------- Gehirn

def test_nur_app_bekommt_video_werkzeug(cfg):
    cfg["websuche"]["anbieter"] = "duckduckgo"
    w = Werkzeuge(cfg, ansage=lambda t: None)
    lautsprecher, app = gehirn_erstellen(cfg, w), gehirn_erstellen(cfg, w)
    app.app = True
    assert "video_zeigen" not in [d["name"] for d in lautsprecher._definitionen()]
    assert VIDEO_WERKZEUG in app._definitionen()
    assert "video_zeigen" in app._system_texte()[0] and "video_zeigen" not in lautsprecher._system_texte()[0]
    assert "Unbekanntes Werkzeug" in lautsprecher._ausfuehren("video_zeigen", {"url": f"https://youtu.be/{YT}"})
    # Ohne eigene Suchanbieter: nur mit Adresse (z. B. aus Claudes eigener Websuche)
    cfg["websuche"]["anbieter"] = "aus"
    ohne = gehirn_erstellen(cfg, Werkzeuge(cfg, ansage=lambda t: None))
    ohne.app = True
    d = next(x for x in ohne._definitionen() if x["name"] == "video_zeigen")
    assert list(d["input_schema"]["properties"]) == ["url"]
    assert '"anfrage"' not in ohne._system_texte()[0].split("video_zeigen")[-1]


def _app_gehirn(cfg, monkeypatch, antworten):
    monkeypatch.setenv("LOKAL_API_KEY", "x")
    api = Attrappe(antworten)
    cfg["lokal"]["url"] = api.url
    cfg["websuche"]["anbieter"] = "duckduckgo"
    w = Werkzeuge(cfg, ansage=lambda t: None)
    g = gehirn_erstellen(cfg, w)
    g.app = True
    return g, w, api


def test_mediathek_link_lesen_zeigt_das_video(cfg, monkeypatch):
    """Regression aus dem Log (21.12.2026): „ja öffne doch mal so ein Link“ → webseite_lesen auf der ARD-Mediathek –
    das Modell fasste nur den Text zusammen, zu sehen war nichts. Jetzt kommt das Video als Karte dazu."""
    g, w, api = _app_gehirn(cfg, monkeypatch, [_aufrufe(("webseite_lesen", {"url": ARD})),
                                               _text("Hier ist das Video von der Maus.")])
    w._w_webseite_lesen = lambda url: {"url": url, "titel": "Die Maus - Flugzeugbau (Teil 1) - ARD Mediathek",
                                       "text": "Die Maus zeigt den Flugzeugbau bei Airbus.", "gekuerzt": False}
    gefragt = []
    w.video_karte = lambda url, titel="": gefragt.append(titel) or dict(video_aus_adresse(url, titel), vorschau="https://img/x")
    videos = []
    antwort = g.fragen("ja öffne doch mal so ein Link", lambda t: None, bei_bildern=lambda b: None,
                       bei_videos=videos.append)
    assert antwort == "Hier ist das Video von der Maus."
    assert len(videos) == 1 and videos[0][0]["quelle"] == "ARD Mediathek" and gefragt == ["Die Maus"]
    werkzeug = json.loads(api.anfragen[1]["messages"][-1]["content"])
    assert "unter deiner Antwort" in werkzeug["video"] and werkzeug["text"].startswith("Die Maus")


def test_normale_seite_lesen_zeigt_kein_video(cfg, monkeypatch):
    g, w, api = _app_gehirn(cfg, monkeypatch, [_aufrufe(("webseite_lesen", {"url": "https://www.chefkoch.de/r/1"})),
                                               _text("Das Rezept braucht Mehl.")])
    w._w_webseite_lesen = lambda url: {"url": url, "titel": "Kuchen", "text": "Mehl"}
    w.video_karte = lambda *a: pytest.fail("keine Video-Seite")
    videos = []
    g.fragen("lies das Rezept", lambda t: None, bei_videos=videos.append)
    assert videos == [] and "video" not in json.loads(api.anfragen[1]["messages"][-1]["content"])


def test_video_zeigen_mit_adresse_ohne_text(cfg, monkeypatch):
    # Wie bei Bildern: nur die Karte, kein Satz darüber – und das Modell wird nicht noch einmal gefragt
    g, w, api = _app_gehirn(cfg, monkeypatch, [_aufrufe(("video_zeigen", {"url": f"https://youtu.be/{YT}"}))])
    w.video_karte = lambda url, titel="": video_aus_adresse(url, "Flugzeugbau")
    videos, text = [], []
    assert g.fragen("Zeig mir das Video", text.append, bei_videos=videos.append) == ""
    assert "".join(text).strip() == "" and len(api.anfragen) == 1
    assert videos[0][0]["einbetten"] == f"https://www.youtube-nocookie.com/embed/{YT}"
    runde = g.runden[-1]
    assert "https://" not in runde[-2]["content"] and json.loads(runde[-2]["content"])["gezeigt"] == 1
    assert runde[-1] == {"role": "assistant", "content": "Hier ist das Video „Flugzeugbau“."}


def test_video_zeigen_sucht_und_meldet_fehler(cfg):
    cfg["websuche"]["anbieter"] = "duckduckgo"
    w = Werkzeuge(cfg, ansage=lambda t: None)
    g = gehirn_erstellen(cfg, w)
    g.app = True
    gezeigt = []
    g._bei_videos = gezeigt.append
    w.videos_suchen = lambda anfrage, anzahl: [video_aus_adresse(f"https://youtu.be/{YT}", anfrage)]
    assert json.loads(g._ausfuehren("video_zeigen", {"anfrage": "Brot backen"})) == {"gezeigt": 1, "titel": ["Brot backen"]}
    assert g._videos_gezeigt == "Hier ist das Video „Brot backen“."
    # dieselbe Karte nicht zweimal in einer Antwort
    g._ausfuehren("video_zeigen", {"anfrage": "Brot backen"})
    assert len(gezeigt) == 1
    w.videos_suchen = lambda anfrage, anzahl: []
    assert json.loads(g._ausfuehren("video_zeigen", {"anfrage": "xyz"})) == {"fehler": "Kein Video gefunden."}
    w.video_karte = lambda url, titel="": None
    assert "kein Video" in json.loads(g._ausfuehren("video_zeigen", {"url": "https://blog.test/"}))["fehler"]
    assert "url" in json.loads(g._ausfuehren("video_zeigen", {}))["fehler"]


def test_video_suchbegriff_fuer_den_notweg():
    assert video_suchbegriff("Zeig mir ein Video, wie man ein Flugzeug baut") == "wie man Flugzeug baut"
    assert video_suchbegriff("Such mir Videos über Okapis") == "Okapis"
    assert video_suchbegriff("Zeig mir mal ein paar Videos von Hunden!") == "Hunden"
    assert video_suchbegriff("zeig mir das Video") == ""      # gemeint ist ein Treffer von vorhin – nichts suchen


# ---------------------------------------------------------------- Steuerung, Webinterface, Web-Chat

class VideoGehirn:
    def __init__(self, text="Hier ist ein Video."):
        self.text = text

    def fragen(self, text, bei_text, abbruch=None, bei_bildern=None, bei_videos=None):
        if self.text:
            bei_text(self.text)
        bei_videos([video_aus_adresse(f"https://youtu.be/{YT}", "Flugzeugbau")])
        return self.text


def test_ereignis_videos_ueber_steuerung(tmp_path):
    a = _assistent(tmp_path, gehirn=VideoGehirn())
    s = steuerung.steuerung_starten(a, 0)
    try:
        status, _, roh = _post(f"http://127.0.0.1:{s.server_port}/fragen", {"text": "Zeig mir ein Video"})
    finally:
        s.shutdown()
    e = _ereignisse(roh)
    assert status == 200 and [n for n, _ in e] == ["text", "videos", "fertig"]
    assert e[1][1]["videos"][0]["art"] == "youtube"


def test_nur_videos_ohne_erledigt(tmp_path):
    a = _assistent(tmp_path, gehirn=VideoGehirn(text=""))
    s = steuerung.steuerung_starten(a, 0)
    try:
        _, _, roh = _post(f"http://127.0.0.1:{s.server_port}/fragen", {"text": "Zeig mir ein Video"})
    finally:
        s.shutdown()
    e = _ereignisse(roh)
    assert [n for n, _ in e] == ["videos", "fertig"] and e[1][1]["antwort"] == ""


def test_csp_erlaubt_nur_die_video_player(web):
    import urllib.request

    c, *_ = web
    with urllib.request.urlopen(c.basis + "/") as r:
        csp = r.headers["Content-Security-Policy"]
    rahmen = next(t for t in csp.split(";") if t.strip().startswith("frame-src")).split()[1:]
    assert rahmen == ["https://www.youtube-nocookie.com", "https://player.vimeo.com", "https://www.dailymotion.com"]
    assert "script-src 'self' 'unsafe-inline'" in csp     # keine fremden Skripte


def test_web_chat_spielt_nur_bekannte_player():
    yt = f"https://www.youtube-nocookie.com/embed/{YT}"
    assert _chat_logik(f'chatVideoPlayer({{einbetten: "{yt}"}})') == yt + "?autoplay=1"
    assert _chat_logik('chatVideoPlayer({einbetten: "https://player.vimeo.com/video/1?h=x"})') == \
        "https://player.vimeo.com/video/1?h=x&autoplay=1"
    for falsch in ('{einbetten: "https://evil.test/embed"}', '{einbetten: "http://www.youtube-nocookie.com/embed/x"}',
                   '{einbetten: "javascript:alert(1)"}', "{}", "null"):
        assert _chat_logik(f"chatVideoPlayer({falsch})") == ""


def test_web_chat_kennt_das_ereignis():
    seite = (Path(__file__).parent.parent / "assistent" / "web" / "seite.html").read_text(encoding="utf-8")
    assert 'ereignis === "videos"' in seite and "function chatVideos" in seite
    assert '".chatbilder, .chatvideos"' in seite        # nur Videos: kein „(keine Antwort)“


# ---------------------------------------------------------------- Systemprompt im Webinterface (System)

def test_systemprompt_speichern_und_zuruecksetzen(web):
    c, app, _, basis = web
    c.anmelden()
    code, j = c("/api/systemprompt", {"text": "Du bist {name} in {ort_text}.\r\n{websuche}\n"})
    assert code == 200 and "nächsten Frage" in j["hinweis"]
    datei = basis / "systemprompt.txt"
    assert datei.read_text(encoding="utf-8").startswith("# Eigene Vorlage")
    # Das Gehirn liest genau den Text (ohne Erklärkopf, ohne \r)
    cfg = dict(app.cfg, basis_ordner=str(basis))
    assert vorlage_laden(cfg) == ("Du bist {name} in {ort_text}.\n{websuche}", str(datei))
    # Zweites Speichern sichert die vorige Fassung
    c("/api/systemprompt", {"text": "Neu"})
    assert "Du bist {name}" in (basis / "systemprompt.txt.vorher").read_text(encoding="utf-8")
    # Zurück zur eingebauten Vorlage: Datei weg, Sicherung bleibt
    code, j = c("/api/systemprompt", {"standard": True})
    assert code == 200 and not datei.exists() and "Neu" in (basis / "systemprompt.txt.vorher").read_text(encoding="utf-8")
    assert vorlage_laden(cfg)[1] is None


@pytest.mark.parametrize("text, fehler", [("   ", "leer"), ("# Überschrift\nText", "#"), ("x" * 50_001, "Zu lang")])
def test_systemprompt_ungueltig(web, text, fehler):
    c, _, _, basis = web
    c.anmelden()
    code, j = c("/api/systemprompt", {"text": text})
    assert code == 400 and fehler in j["fehler"] and not (basis / "systemprompt.txt").exists()


def test_systemprompt_ohne_anmeldung_und_abgeschaltet(web):
    c, app, _, basis = web
    assert c("/api/systemprompt", {"text": "x"})[0] == 401
    c.anmelden()
    app.cfg["assistent"]["systemprompt_datei"] = ""
    code, j = c("/api/systemprompt", {"text": "x"})
    assert code == 400 and "systemprompt_datei" in j["fehler"]


def test_systemprompt_vorlage_kommt_aus_eigenem_prozess(web):
    c, app, fake, _ = web
    c.anmelden()
    zeile = json.dumps({"eingebaut": "Du bist {name}.", "eigen": None, "datei": "", "platzhalter": ["name"]})
    app.run = lambda befehl, timeout=20: (0, "WARNING irgendwas\n" + zeile + "\n") \
        if befehl[-1] == "--systemprompt-vorlage" else (1, "")
    code, j = c("/api/systemprompt/vorlage")
    assert code == 200 and j["eingebaut"] == "Du bist {name}." and j["bearbeitbar"] is True
    app.run = lambda befehl, timeout=20: (1, "Traceback: kaputt")
    assert "kaputt" in c("/api/systemprompt/vorlage")[1]["fehler"]


def test_systemprompt_karte_steht_unter_system():
    seite = (Path(__file__).parent.parent / "assistent" / "web" / "seite.html").read_text(encoding="utf-8")
    system = seite.split('<section id="system">')[1].split("</section>")[0]
    einstellungen = seite.split('<section id="einstellungen">')[1].split("</section>")[0]
    assert 'id="promptvorlage"' in system and 'id="promptzeigen"' in system
    assert "Systemprompt" not in einstellungen
    assert 'dazu("Systemprompt"' in seite        # gespeichert wird mit dem gemeinsamen „Speichern“


def test_cli_liefert_die_vorlage_als_json(tmp_path, capsys):
    from assistent.__main__ import systemprompt_vorlage_json
    from assistent.gehirn import KOMPAKT_AUFTRAG, PLATZHALTER, SYSTEM_VORLAGE

    cfg = _mischen(STANDARD, {})
    cfg["basis_ordner"] = str(tmp_path)
    systemprompt_vorlage_json(cfg)
    d = json.loads(capsys.readouterr().out)
    assert d == {"eingebaut": SYSTEM_VORLAGE, "eigen": None, "datei": "", "platzhalter": list(PLATZHALTER),
                 "kompakt": False, "modell": "",
                 "klein": {"eingebaut": KOMPAKT_AUFTRAG, "eigen": None, "datei": "",
                           "platzhalter": ["name", "ort_text", "persoenlichkeit"]}}
    (tmp_path / "systemprompt_klein.txt").write_text("# Kopf\n\nKurz, {name}!\n", encoding="utf-8")
    (tmp_path / "systemprompt.txt").write_text("# Kopf\n\nEigener Text {name}\n", encoding="utf-8")
    systemprompt_vorlage_json(cfg)
    d = json.loads(capsys.readouterr().out)
    assert d["eigen"] == "Eigener Text {name}" and d["klein"]["eigen"] == "Kurz, {name}!"


def test_kleiner_prompt_speichern_und_zuruecksetzen(web):
    from assistent.gehirn import KOMPAKT_AUFTRAG, kleiner_prompt

    c, app, _, basis = web
    assert c("/api/systemprompt", {"text": "x", "klein": True})[0] == 401
    c.anmelden()
    cfg = dict(app.cfg, basis_ordner=str(basis))
    assert kleiner_prompt(cfg) == KOMPAKT_AUFTRAG
    code, j = c("/api/systemprompt", {"text": "Du bist {name}. {Rest}\r\nKurz.", "klein": True})
    assert code == 200 and "nächsten Frage" in j["hinweis"]
    assert kleiner_prompt(cfg) == f"Du bist {cfg['assistent']['name']}. {{Rest}}\nKurz."
    assert not (basis / "systemprompt.txt").exists()          # der lange Prompt bleibt, wie er ist
    code, j = c("/api/systemprompt", {"text": "x" * 4001, "klein": True})
    assert code == 400 and "4000" in j["fehler"]
    assert c("/api/systemprompt", {"standard": True, "klein": True})[0] == 200
    assert kleiner_prompt(cfg) == KOMPAKT_AUFTRAG and (basis / "systemprompt_klein.txt.vorher").exists()
    app.cfg["assistent"]["systemprompt_klein_datei"] = ""
    assert "systemprompt_klein_datei" in c("/api/systemprompt", {"text": "x", "klein": True})[1]["fehler"]


def test_kleiner_prompt_steht_auf_der_seite():
    seite = (Path(__file__).parent.parent / "assistent" / "web" / "seite.html").read_text(encoding="utf-8")
    assert 'id="kleinvorlage"' in seite.split('<section id="system">')[1].split("</section>")[0]
    assert 'dazu("Kleiner Prompt"' in seite


# ---------------------------------------------------------------- Log vom 21.12.2026, 17:02–17:03 (Nemotron E4B, Kompaktmodus)

E4B = "unsloth/NVIDIA-Nemotron-3.5-Bolt-E4B-GGUF"
A350 = "https://www.youtube.com/watch?v=DTYwRpcnlSU"
DOKU = "https://www.youtube.com/watch?v=IOOknQM3i-s"


def _treffer_runde():
    """Verlauf wie im Log: Websuche nach der Airbus-Doku mit zwei YouTube-Treffern und einer normalen Seite."""
    treffer = {"treffer": [
        {"titel": "DOKU / Flugzeugbau bei AIRBUS - YouTube", "url": DOKU, "auszug": "Hamburg"},
        {"titel": "Airbus A350 – Endmontage in Toulouse - YouTube", "url": A350, "auszug": "A350"},
        {"titel": "Wie wird ein Flugzeug gebaut? – airbus.com", "url": "https://www.airbus.com/de/bau", "auszug": "…"}]}
    return [{"role": "user", "content": "kannst du mir eine Dokumentation raussuchen"},
            {"role": "assistant", "content": None, "tool_calls": [{"id": "c0", "type": "function",
             "function": {"name": "websuche", "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": "c0", "content": json.dumps(treffer, ensure_ascii=False)},
            {"role": "assistant", "content": "Hier sind einige Dokumentationen zum Airbus Flugzeugbau."}]


def test_video_aus_dem_verlauf_passend_zum_titel():
    from assistent.gehirn import video_aus_verlauf, videos_im_verlauf

    v = _treffer_runde()
    assert videos_im_verlauf(v) == [(DOKU, "DOKU / Flugzeugbau bei AIRBUS - YouTube"),
                                    (A350, "Airbus A350 – Endmontage in Toulouse - YouTube")]
    assert video_aus_verlauf("ja dann mach das hier von dem Airbus 3 A350 was du gerade eben hattest", v) == A350
    assert video_aus_verlauf("ich kann das Video nicht sehen kannst du mir das hier in den Chat posten", v) == DOKU
    assert video_aus_verlauf("Zeig mir ein Video über Okapis", v) == ""          # neues Thema: suchen
    assert video_aus_verlauf("poste das Video hier rein", []) == ""


@pytest.mark.parametrize("frage", [
    "nee kannst du mir eine Dokumentation raussuchen wie so ein fetter Airbus gebaut wird oder so",
    "ich kann das Video nicht sehen kannst du mir das hier in den Chat posten",
    "kannst du mir Videos zum Flugzeugbau raussuchen",
])
def test_video_auftraege_aus_dem_log_werden_erkannt(frage):
    from assistent.gehirn import AUFTRAEGE

    assert any(w == ("video_zeigen",) and m.search(frage) for m, w, _ in AUFTRAEGE)


@pytest.mark.parametrize("frage", ["Such mir Filme mit Tom Hanks", "Zeig mir ein Bild von einem Hund", "Licht im Büro an"])
def test_kein_video_auftrag(frage):
    from assistent.gehirn import AUFTRAEGE

    assert not any(w == ("video_zeigen",) and m.search(frage) for m, w, _ in AUFTRAEGE)


def _klein(cfg, monkeypatch, antworten, app=True):
    monkeypatch.setenv("LOKAL_API_KEY", "x")
    api = Attrappe(antworten)
    cfg["lokal"].update(url=api.url, modell=E4B)
    cfg["websuche"]["anbieter"] = "duckduckgo"
    w = Werkzeuge(cfg, ansage=lambda t: None)
    g = gehirn_erstellen(cfg, w)
    g.app = app
    assert g.kompakt()
    return g, w, api


def test_notweg_postet_das_video_aus_dem_verlauf(cfg, monkeypatch):
    # „Ich kann Videos nicht direkt in den Chat einbetten, da ich ein Textassistent bin“ – jetzt kommt das Video trotzdem
    g, w, _ = _klein(cfg, monkeypatch, [])
    g.runden = [_treffer_runde()]
    assert g._notweg(("video_zeigen",), "ich kann das Video nicht sehen kannst du mir das hier in den Chat posten", []) \
        == ("video_zeigen", {"url": DOKU})
    assert g._notweg(("video_zeigen",), "Zeig mir ein Video über Okapis", []) == ("video_zeigen", {"anfrage": "Okapis"})
    g.runden = []
    assert g._notweg(("video_zeigen",), "poste das Video hier rein", []) is None   # nichts da, nichts zu suchen


def test_kompakt_prompt_kennt_videos_nur_in_der_app(cfg, monkeypatch):
    g, _, _ = _klein(cfg, monkeypatch, [])
    app = g._system_texte()[0] + g._kompakt_zeigen()
    assert "Bilder und Videos" in app and "Sag nie" in app
    assert "video_zeigen" not in g._kompakt_zeigen() and "bild_suchen" not in g._kompakt_zeigen()   # keine Namen
    lautsprecher, _, _ = _klein(cfg, monkeypatch, [], app=False)
    assert lautsprecher._kompakt_zeigen() == ""
    assert "video" not in lautsprecher._system_texte()[0].lower()


def test_minimalprompt_in_der_app_sagt_dass_videos_gehen(cfg, monkeypatch):
    g, w, api = _klein(cfg, monkeypatch, [_aufrufe(("video_zeigen", {"anfrage": "Flugzeugbau"}))])
    w.videos_suchen = lambda anfrage, anzahl: [video_aus_adresse(DOKU, "Doku")]
    g.fragen("kannst du mir Videos zum Flugzeugbau raussuchen", lambda t: None, bei_videos=lambda v: None)
    system = api.anfragen[0]["messages"][0]["content"]
    assert system.startswith("Du bist ein Sprachassistent im Wohnzimmer.") and "Videos mit deinen Werkzeugen" in system


def test_doku_aus_der_websuche_wird_gezeigt(cfg, monkeypatch):
    """„Kannst du mir eine Dokumentation raussuchen …“: Websuche fand YouTube-Videos, das Modell schrieb „Hier sind
    einige Dokumentationen“ – zu sehen war nichts. Jetzt kommen die Videos als Karten, ohne zusätzliche Runde."""
    g, w, api = _klein(cfg, monkeypatch, [_aufrufe(("websuche", {"anfrage": "Dokumentation Airbus Flugzeugbau"})),
                                          _text("Hier sind zwei Dokus zum Airbus-Bau.")])
    w._w_websuche = lambda anfrage, zeitraum=None: json.loads(_treffer_runde()[2]["content"])
    w.video_karte = lambda url, titel="": video_aus_adresse(url, titel)
    videos = []
    antwort = g.fragen("nee kannst du mir eine Dokumentation raussuchen wie so ein fetter Airbus gebaut wird oder so",
                       lambda t: None, bei_videos=videos.append)
    assert antwort == "Hier sind zwei Dokus zum Airbus-Bau."
    assert [k["url"] for k in videos[0]] == [DOKU, A350]
    assert [k["titel"] for k in videos[0]] == ["DOKU / Flugzeugbau bei AIRBUS", "Airbus A350 – Endmontage in Toulouse"]
    assert len(api.anfragen) == 2                     # keine Erinnerung „ruf video_zeigen auf“ nötig
    werkzeug = json.loads(api.anfragen[1]["messages"][-1]["content"])
    assert "unter deiner Antwort" in werkzeug["videos"]


def test_websuche_ohne_video_wunsch_zeigt_nichts(cfg, monkeypatch):
    g, w, api = _klein(cfg, monkeypatch, [_aufrufe(("websuche", {"anfrage": "Airbus Werk Hamburg"})),
                                          _text("Das Werk liegt in Finkenwerder.")])
    w._w_websuche = lambda anfrage, zeitraum=None: json.loads(_treffer_runde()[2]["content"])
    w.video_karte = lambda *a: pytest.fail("keine Videos gewünscht")
    videos = []
    g.fragen("Such im Internet, wo das Airbus Werk in Hamburg ist", lambda t: None, bei_videos=videos.append)
    assert videos == []


# ---------------------------------------------------------------- Log vom 21.12.2026, 17:19 (nach dem Update)

def test_kein_zeige_hinweis_wenn_nichts_zu_zeigen_angeboten_ist(cfg, monkeypatch):
    """Mit Schlagwortfilter (lokal.werkzeug_filter): Bilder und Videos sind bei dieser Frage nicht im Angebot – also
    auch kein Hinweis darauf (mit „Bilder (bild_suchen)“ im Prompt schrieb Nemotron E4B den Namen als Marke in den Text)."""
    cfg["lokal"]["werkzeug_filter"] = True
    g, w, api = _klein(cfg, monkeypatch, [_aufrufe(("websuche", {"anfrage": "wie baut man Flugzeuge"})),
                                          _text("Flügel und Rumpf werden getrennt gefertigt.")])
    w._w_websuche = lambda anfrage, zeitraum=None: {"treffer": [{"titel": "Flugzeugbau", "url": "https://a.test/"}]}
    g.fragen("kannst du mir im Internet suchen wie man Flugzeuge baut und mir eine Zusammenfassung erstellen",
             lambda t: None, bei_videos=lambda v: None, bei_bildern=lambda b: None)
    system = api.anfragen[0]["messages"][0]["content"]
    angeboten = [t["function"]["name"] for t in api.anfragen[0]["tools"]]
    assert "bild_suchen" not in angeboten and "video_zeigen" not in angeboten
    assert "Bilder" not in system and "Videos" not in system and "bild_suchen" not in system


def test_werkzeug_marke_im_text_wird_nicht_angezeigt(cfg, monkeypatch):
    """Regression: unter der Zusammenfassung stand „<bild_suchen>Flugzeugbau</bild_suchen>“ (17:19:08)."""
    g, w, api = _klein(cfg, monkeypatch, [
        _aufrufe(("websuche", {"anfrage": "wie baut man Flugzeuge"})),
        _text("Flügel, Rumpf und Cockpit werden separat gefertigt und dann zusammengebaut.\n",
              "<bild_suchen>Flugzeugbau</bild_suchen>")])
    w._w_websuche = lambda anfrage, zeitraum=None: {"treffer": [{"titel": "Flugzeugbau", "url": "https://a.test/"}]}
    w.bilder_suchen = lambda *a: pytest.fail("nach Bildern hat niemand gefragt")
    text = []
    antwort = g.fragen("kannst du mir im Internet suchen wie man Flugzeuge baut und mir eine Zusammenfassung erstellen",
                       text.append, bei_bildern=lambda b: None, bei_videos=lambda v: None)
    assert antwort.strip() == "Flügel, Rumpf und Cockpit werden separat gefertigt und dann zusammengebaut."
    assert "<" not in "".join(text)


def test_werkzeug_marke_wird_aufgerufen_wenn_angeboten():
    from assistent.gehirn import aufrufe_aus_text

    assert aufrufe_aus_text("<bild_suchen>Golden Retriever</bild_suchen>", {"bild_suchen"}) == \
        [("bild_suchen", {"anfrage": "Golden Retriever"})]
    assert aufrufe_aus_text(f"<video_zeigen>{A350}</video_zeigen>", {"video_zeigen"}) == [("video_zeigen", {"url": A350})]
    assert aufrufe_aus_text("<bild_suchen>Hund</bild_suchen>", {"websuche"}) == []   # nicht angeboten: nichts


@pytest.mark.parametrize("satz", ["Das ist <b>wichtig</b>.", "Preis: 3 < 5 Euro", "Nimm 2 Eier <und> Mehl."])
def test_normaler_text_mit_spitzen_klammern_bleibt(satz):
    from assistent.gehirn import AufrufFilter

    f = AufrufFilter()
    assert f.feed(satz) + f.flush() == satz and f.roh_text == ""


def test_schein_aufruf_in_funktionsschreibweise_wird_nicht_angezeigt(cfg, monkeypatch):
    """Regression (17:32:46): unter der Wetter-Antwort stand „bild_suchen(query="heutiges wetter")“."""
    g, w, api = _klein(cfg, monkeypatch, [
        _aufrufe(("wetter", {})),
        _text("Heute leichte Regenschauer bei 5 Grad.\n", 'bild_suchen(query="heutiges wetter")')])
    w._w_wetter = lambda **k: {"jetzt": {"temperatur_grad": 5}}
    w.bilder_suchen = lambda *a: pytest.fail("nach Bildern hat niemand gefragt")
    text = []
    antwort = g.fragen("wie wird das Wetter heute", text.append, bei_bildern=lambda b: None, bei_videos=lambda v: None)
    assert antwort.strip() == "Heute leichte Regenschauer bei 5 Grad."
    assert "bild_suchen" not in "".join(text)


def test_funktionsschreibweise_mit_hauptargument():
    from assistent.gehirn import aufrufe_aus_text

    assert aufrufe_aus_text('bild_suchen(query="Okapi")', {"bild_suchen"}) == [("bild_suchen", {"anfrage": "Okapi"})]
    assert aufrufe_aus_text('video_zeigen("Brot backen")', {"video_zeigen"}) == [("video_zeigen", {"anfrage": "Brot backen"})]
    assert aufrufe_aus_text('timer_stellen(sekunden=60, name="Tee")', {"timer_stellen"}) == \
        [("timer_stellen", {"sekunden": 60, "name": "Tee"})]
    assert aufrufe_aus_text('bild_suchen(query="Okapi")', {"wetter"}) == []


@pytest.mark.parametrize("satz", ["Das kostet 3 Euro (ungefähr).", "Zum Beispiel (siehe oben).", "Uhrzeit (Ortszeit): 17 Uhr"])
def test_klammern_im_normalen_satz_bleiben(satz):
    from assistent.gehirn import AufrufFilter

    f = AufrufFilter()
    assert f.feed(satz) + f.flush() == satz and f.roh_text == ""


# ---------------------------------------------------------------- Falsche und fehlende Videos (Log 22.12.2026, 1:58–2:03)

# So kam es von SearXNG zu „offspring the kids aren't alright“ (gekürzt)
OFFSPRING = [("youtube", "The Offspring - The Kids Aren't Alright (Official Music Video) - YouTube"),
             ("sepiasearch", "Jeff Gives Birth to Sigma (Sigma Origin Story)"),
             ("bing videos", "Schachendspiele: 2 Türme bis Springer Läufer erklärt"), ("dailymotion", "THE REPORT Film"),
             ("brave.videos", "The Offspring - The Kids Aren’t Alright | Live at When We Were Young Festival"),
             ("youtube", "@offspring shocked EVERYONE before their concert"),
             ("youtube", "The Offspring - The Kids Aren't Alright (Lyrics)")]


def _roh(liste):
    return [{"titel": t, "dienst": d} for d, t in liste]


def test_unpassende_videos_fallen_weg():
    from assistent.videos import passende

    for anfrage in ("offspring the kids aren't alright", "Offspring Kids Aren't Alright Musikvideo"):
        titel = [t["titel"] for t in passende(anfrage, _roh(OFFSPRING))]
        assert len(titel) == 3 and all("Kids" in t for t in titel) and "Official" in titel[0]
    # „Doku“ allein ist keine Übereinstimmung; Wortstämme zählen
    doku = _roh([("dailymotion", "Navy Seals Doku Teil 1"), ("youtube", "Flugzeugbau bei AIRBUS Hamburg"),
                 ("bing videos", "Normale Herztöne S1 und S2")])
    assert [t["titel"] for t in passende("Flugzeugbau Doku", doku)] == ["Flugzeugbau bei AIRBUS Hamburg"]
    assert len(passende("Hunde", _roh([("youtube", "Süße Hundewelpen"), ("youtube", "Mein Hund Bello")]))) == 2
    # Bei Gleichstand die besseren Suchdienste zuerst; passt kein Titel wörtlich, fällt nur der Beifang weg
    gleich = _roh([("dailymotion", "Offspring"), ("brave.videos", "The Offspring - Pretty Fly")])
    assert passende("offspring", gleich)[0]["dienst"] == "brave.videos"
    fremd = _roh([("bing videos", "Quatsch"), ("youtube", "KÖNIGE DER LÜFTE")])
    assert [t["titel"] for t in passende("Jumbojet Bau", fremd)] == ["KÖNIGE DER LÜFTE"]
    assert passende("egal", []) == []


def test_videosuche_zeigt_nur_passende(cfg):
    w = _werkzeuge(cfg, {"http://searx.test/search": httpx.Response(200, json={"results": [
        {"url": f"https://video.test/{i}", "title": t, "engine": d} for i, (d, t) in enumerate(OFFSPRING)]})})
    assert [k["url"][-1] for k in w.videos_suchen("offspring the kids aren't alright", 3)] == ["0", "4", "6"]


@pytest.mark.parametrize("url, begriff", [
    ("https://www.youtube.com/results?search_query=The+Offspring+the+kids+aren't+alright", "The Offspring the kids aren't alright"),
    ("https://m.youtube.com/results?search_query=Brot%20backen&sp=x", "Brot backen"),
    ("https://www.google.de/search?q=Okapi+Video", "Okapi Video"),
    (f"https://www.youtube.com/watch?v={YT}", ""), ("https://blog.test/?q=x", ""), ("Brot backen", ""), ("", "")])
def test_suchbegriff_aus_der_adresse(url, begriff):
    from assistent.videos import suche_aus_adresse

    assert suche_aus_adresse(url) == begriff


@pytest.mark.parametrize("werkzeug, url", [
    ("video_zeigen", "https://www.youtube.com/results?search_query=The+Offspring"), ("video_zeigen", "The Offspring"),
    ("webseite_lesen", "https://www.youtube.com/results?search_query=The+Offspring")])
def test_adresse_einer_youtube_suche_wird_zur_videosuche(cfg, werkzeug, url):
    """Qwen3.5-2B fand als einziges Modell „keine Videos“: Es rief die Suchseite auf, statt einen Suchbegriff zu nennen."""
    cfg["websuche"]["anbieter"] = "duckduckgo"
    w = Werkzeuge(cfg, ansage=lambda t: None)
    g = gehirn_erstellen(cfg, w)
    g.app, g._frage_jetzt = True, "such mir doch ein Video the offspring"
    gezeigt, gesucht = [], []
    g._bei_videos = gezeigt.append
    w.videos_suchen = lambda anfrage, anzahl: (gesucht.append(anfrage),
                                               [video_aus_adresse(f"https://youtu.be/{YT}", anfrage)])[1]
    assert json.loads(g._ausfuehren(werkzeug, {"url": url}))["gezeigt"] == 1
    assert gesucht == ["The Offspring"] and len(gezeigt) == 1


def test_video_aus_der_rezeptsuche_wird_nicht_gezeigt():
    from assistent.gehirn import VIDEO_WUNSCH
    from assistent.videos import gehoert_zum_anderen_wunsch

    frage = ("suche ein Rezept raus für Apfelkuchen und setzt alle Zutaten auf die Einkaufsliste und danach suchst du "
             "mir noch ein Video raus die offspring the kids aren't alright")
    ende = VIDEO_WUNSCH.search(frage).end()
    assert gehoert_zum_anderen_wunsch(frage, ende, "Saftiger Apfelkuchen vom Blech")
    assert not gehoert_zum_anderen_wunsch(frage, ende, "The Offspring - The Kids Aren't Alright")
    for frage, titel in (("Kannst du mir eine Doku über Flugzeugbau raussuchen", "Flugzeugbau bei AIRBUS"),
                         ("such mir zu Flugzeugbau bitte ein Video raus", "Flugzeugbau bei AIRBUS")):
        assert not gehoert_zum_anderen_wunsch(frage, VIDEO_WUNSCH.search(frage).end(), titel)


def _suche(*treffer):
    return [{"role": "tool", "content": json.dumps({"treffer": [{"url": u, "titel": t} for u, t in treffer]})}]


def test_erfundene_video_adresse_wird_zur_suche():
    from assistent.gehirn import video_adresse_pruefen as pruefen

    echt, brot = f"https://www.youtube.com/watch?v={YT}", "Zeig mir ein Video, wie man Brot backt"
    # nirgends vorgekommen → suchen, mit dem Suchbegriff des Modells oder dem aus der Frage
    assert pruefen({"url": echt, "anfrage": "Brot backen", "anzahl": 3}, brot, []) == {"anfrage": "Brot backen", "anzahl": 3}
    assert pruefen({"url": echt}, brot, []) == {"anfrage": "wie man Brot backt"}
    # aus den Suchtreffern (auch in anderer Schreibweise), vom Nutzer genannt → bleibt
    kurz = {"url": f"https://youtu.be/{YT}"}
    assert pruefen(kurz, brot, _suche((echt, "Brot backen für Anfänger"))) == kurz
    assert pruefen({"url": echt}, f"Zeig mir das Video {echt}", []) == {"url": echt}
    assert pruefen({"url": echt}, "zeig es", [{"role": "user", "content": f"Schau mal: {echt}"}]) == {"url": echt}
    # „das Video“: eins aus der Unterhaltung, sonst unverändert (video_karte prüft, ob es das gibt)
    falsch = {"url": "https://www.youtube.com/watch?v=aaaaaaaaaaa"}
    assert pruefen(falsch, "Zeig mir das Video", _suche((echt, "Brot"))) == {"url": echt}
    assert pruefen(falsch, "Zeig mir das Video", []) == falsch


def test_video_aus_dem_falschen_teil_der_frage():
    from assistent.gehirn import video_adresse_pruefen as pruefen

    url = f"https://www.youtube.com/watch?v={YT}"
    frage = "such ein Rezept für Apfelkuchen und danach ein Video von the offspring"
    verlauf = _suche((url, "Apfelkuchen Rezept: schnell, saftig"))
    assert pruefen({"url": url}, frage, verlauf) == {"anfrage": "the offspring"}
    assert pruefen({"url": url, "anfrage": "The Offspring"}, frage, verlauf) == {"anfrage": "The Offspring"}
    assert pruefen({"anfrage": "Apfelkuchen", "anzahl": 3}, frage, verlauf) == {"anfrage": "the offspring", "anzahl": 3}
    einer = {"anfrage": "Flugzeugbau"}      # nur ein Wunsch: nichts umdeuten
    assert pruefen(einer, "such mir zu Flugzeugbau ein Video, das alles erklärt", []) == einer


def test_suchbegriff_wie_im_beispiel_ist_nicht_abgeschrieben(cfg):
    """Nemotron suchte „Brot backen Anleitung“ (steht als Beispiel in der Beschreibung) – gefragt war genau das."""
    g = gehirn_erstellen(cfg, Werkzeuge(cfg, ansage=lambda t: None))
    g.app = True
    a = {"anfrage": "Brot backen Anleitung"}
    assert g._aufruf_pruefen("video_zeigen", a, "Zeig mir ein Video, wie man Brot backt", [])[1] is None
    assert "Beispiel" in g._aufruf_pruefen("video_zeigen", a, "Zeig mir ein Video über Okapis", [])[1]


def test_nicht_vorhandenes_youtube_video_ergibt_keine_karte(cfg):
    """webseite_lesen auf einer erfundenen Adresse liefert den Titel „- YouTube“ – das war eine Karte ohne Video."""
    cfg["websuche"]["anbieter"] = "duckduckgo"
    w = _werkzeuge(cfg, {"https://www.youtube.com/oembed": httpx.Response(404)})
    g = gehirn_erstellen(cfg, w)
    g.app, gezeigt = True, []
    g._bei_videos = gezeigt.append
    url = f"https://www.youtube.com/watch?v={YT}"
    g._video_zur_seite({"url": url}, json.dumps({"url": url, "titel": "- YouTube", "text": ""}))
    assert gezeigt == []
    g._video_zur_seite({"url": url}, json.dumps({"url": url, "titel": "The Offspring - Gone Away - YouTube"}))
    assert gezeigt[0][0]["titel"] == "The Offspring - Gone Away"
