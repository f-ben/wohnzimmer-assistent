"""Videos im Chat (Handy-App und Web-Chat): Video-Adressen erkennen und als Karte beschreiben.

Nur Standardbibliothek – das Webinterface und die Tests brauchen nichts weiter.

Eine Karte ist ein dict {url, titel, vorschau, quelle, art, einbetten, dauer}:
- art "youtube", "vimeo", "dailymotion": lässt sich direkt im Chat abspielen; „einbetten“ ist die Player-Adresse
  (YouTube über youtube-nocookie.com, ohne Werbe-Cookies).
- art "mediathek" (ARD, ZDF, arte, 3sat …) und "video" (sonst eine Seite mit Video): Die Einbett-Player der
  Mediatheken lassen sich nicht zuverlässig in fremde Seiten bauen – Antippen öffnet die Seite (oder die
  Mediathek-App, wenn sie auf dem Handy ist). „einbetten“ bleibt leer.
"""
from __future__ import annotations

import re
import unicodedata
from urllib.parse import parse_qs, urlparse

# Nur diese Player dürfen in den Chat (CSP des Webinterfaces, Prüfung in der App)
EINBETT_HOSTS = ("www.youtube-nocookie.com", "player.vimeo.com", "www.dailymotion.com")

_YT_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_YT_HOSTS = {"youtube.com", "m.youtube.com", "music.youtube.com", "youtube-nocookie.com"}

# Mediatheken: (Host-Ende, Pfad-Muster einer Video-Seite, Name für „Quelle“)
_MEDIATHEKEN = [
    ("ardmediathek.de", re.compile(r"^/video/"), "ARD Mediathek"),
    ("zdf.de", re.compile(r"/[^/]+\.html$"), "ZDF"),
    ("arte.tv", re.compile(r"/videos/"), "arte"),
    ("3sat.de", re.compile(r"/[^/]+\.html$"), "3sat"),
    ("br.de", re.compile(r"^/mediathek/video/"), "BR Mediathek"),
    ("wdr.de", re.compile(r"/video[^/]*/"), "WDR"),
    ("ndr.de", re.compile(r"/[^/]*video[^/]*\.html$"), "NDR"),
    ("tagesschau.de", re.compile(r"/(multimedia/)?video/"), "tagesschau"),
    ("kika.de", re.compile(r"/videos?/"), "KiKA"),
    ("ted.com", re.compile(r"^/talks/"), "TED"),
]


def _host(teile) -> str:
    return (teile.hostname or "").lower().removeprefix("www.")


def _youtube_id(teile) -> str:
    host = _host(teile)
    pfad = [p for p in teile.path.split("/") if p]
    kandidat = ""
    if host == "youtu.be" and pfad:
        kandidat = pfad[0]
    elif host in _YT_HOSTS:
        if teile.path == "/watch":
            kandidat = (parse_qs(teile.query).get("v") or [""])[0]
        elif len(pfad) >= 2 and pfad[0] in ("shorts", "embed", "live", "v"):
            kandidat = pfad[1]
    return kandidat if _YT_ID.match(kandidat) else ""


def dauer_text(wert) -> str:
    """Länge als „m:ss“ bzw. „h:mm:ss“; Texte wie „12:34“ bleiben, Unbrauchbares wird leer."""
    if isinstance(wert, (int, float)) and wert > 0:
        s = int(wert)
        h, m, s = s // 3600, s // 60 % 60, s % 60
        return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"
    text = str(wert or "").strip()
    return text if re.fullmatch(r"\d{1,2}(:\d{2}){1,2}", text) else ""


def video_aus_adresse(url: str, titel: str = "", vorschau: str = "", dauer="") -> dict | None:
    """Karte zu einer Video-Adresse – None, wenn die Adresse nicht als Video-Seite bekannt ist."""
    url = str(url or "").strip()
    if len(url) > 2000:
        return None
    teile = urlparse(url)
    if teile.scheme not in ("http", "https") or not teile.hostname:
        return None
    host = _host(teile)
    karte = {"url": url, "titel": str(titel or "").strip()[:200], "vorschau": _sicher(vorschau), "quelle": host,
             "art": "", "einbetten": "", "dauer": dauer_text(dauer)}
    if yt := _youtube_id(teile):
        return dict(karte, art="youtube", quelle="YouTube", url=f"https://www.youtube.com/watch?v={yt}",
                    einbetten=f"https://www.youtube-nocookie.com/embed/{yt}",
                    vorschau=karte["vorschau"] or f"https://i.ytimg.com/vi/{yt}/hqdefault.jpg")
    pfad = [p for p in teile.path.split("/") if p]
    if host in ("vimeo.com", "player.vimeo.com"):
        nummer = next((p for p in pfad if p.isdigit()), "")
        if nummer:
            return dict(karte, art="vimeo", quelle="Vimeo", einbetten=f"https://player.vimeo.com/video/{nummer}")
        return None
    if host in ("dailymotion.com", "dai.ly"):
        kennung = pfad[-1] if host == "dai.ly" and pfad else (pfad[1] if len(pfad) >= 2 and pfad[0] == "video" else "")
        kennung = kennung.split("_")[0]
        if re.fullmatch(r"[A-Za-z0-9]{5,12}", kennung or ""):
            return dict(karte, art="dailymotion", quelle="Dailymotion",
                        einbetten=f"https://www.dailymotion.com/embed/video/{kennung}")
        return None
    for ende, muster, name in _MEDIATHEKEN:
        if (host == ende or host.endswith("." + ende)) and muster.search(teile.path):
            return dict(karte, art="mediathek", quelle=name)
    return None


def ist_video(url: str) -> bool:
    return video_aus_adresse(url) is not None


def karte_pruefen(k: dict) -> dict | None:
    """Fremde Daten (Suchtreffer) auf eine saubere Karte bringen: nur http(s), „einbetten“ nur von bekannten Playern."""
    if not isinstance(k, dict):
        return None
    url = _sicher(k.get("url"))
    if not url:
        return None
    einbetten = _sicher(k.get("einbetten"))
    if einbetten and (urlparse(einbetten).scheme != "https" or urlparse(einbetten).hostname not in EINBETT_HOSTS):
        einbetten = ""
    return {"url": url, "titel": str(k.get("titel") or "").strip()[:200], "vorschau": _sicher(k.get("vorschau")),
            "quelle": str(k.get("quelle") or _host(urlparse(url)))[:60], "art": str(k.get("art") or "video")[:20],
            "einbetten": einbetten, "dauer": dauer_text(k.get("dauer"))}


def _sicher(wert) -> str:
    u = str(wert or "").strip()
    if len(u) > 2000:
        return ""
    teile = urlparse(u)
    return u if teile.scheme in ("http", "https") and teile.hostname else ""


# ---------------------------------------------------------------- Suche: Adresse einer Suchseite, passende Treffer

def suche_aus_adresse(url: str) -> str:
    """Suchbegriff aus der Adresse einer Suchseite, sonst "". Qwen3.5-2B schickt statt eines Suchbegriffs
    „https://www.youtube.com/results?search_query=The+Offspring+…“ (Log 22.12.2026, 1:59)."""
    teile = urlparse(str(url or "").strip())
    if teile.scheme not in ("http", "https"):
        return ""
    host, q = _host(teile), parse_qs(teile.query)
    if host in _YT_HOSTS and teile.path.rstrip("/") in ("/results", "/search"):
        return (q.get("search_query") or q.get("q") or [""])[0].strip()
    if re.fullmatch(r"(google\.[a-z.]{2,6}|bing\.com|duckduckgo\.com|vimeo\.com|dailymotion\.com)", host):
        return (q.get("q") or [""])[0].strip()
    return ""


# Sagt nichts über den Inhalt: Füllwörter und alles rund ums Wort „Video“
_FUELLWOERTER = set("""der die das den dem des ein eine einen einem einer und oder von vom über zu zum zur mit für aus auf
    im in ist wie was man mir mal bitte noch doch davon dazu raus such suche suchst zeig zeige the and of for with from
    to video videos clip clips musikvideo musikvideos official offizielles offiziell music youtube film filme doku dokus
    dokumentation dokumentationen tutorial anleitung deutsch german hd""".split())
# Diese Suchdienste liefern über SearXNG auch dann etwas, wenn nichts passt
_UNZUVERLAESSIG = {"bing videos", "dailymotion", "sepiasearch", "wikicommons.videos"}


def _woerter(text: str) -> list[str]:
    text = unicodedata.normalize("NFKC", str(text or "")).casefold()
    text = re.sub(r"['’‘`´]", "", text)
    return [w for w in re.findall(r"\w+", text) if (len(w) > 2 or w.isdigit()) and w not in _FUELLWOERTER]


def deckung(anfrage: str, titel: str) -> float:
    """Anteil der Suchwörter, die im Titel vorkommen (0 bis 1). „Hunde“ passt zu „Hund“ und zu „Hundewelpen“."""
    gesucht, da = _woerter(anfrage), _woerter(titel)
    if not gesucht:
        return 0.0
    stamm = lambda w: w if len(w) < 5 else w[:max(4, len(w) - 2)]   # noqa: E731
    return sum(any(stamm(g) in w for w in da) for g in gesucht) / len(gesucht)


def passende(anfrage: str, treffer: list[dict]) -> list[dict]:
    """Treffer der Videosuche nach Deckung mit der Frage, Unpassendes fällt weg.

    SearXNG mischt den ersten Treffer jedes Dienstes nach vorn: Bei „offspring the kids aren't alright“ standen auf
    Platz 2 und 3 ein Trickfilm und „THE REPORT Film“ (22.12.2026). Lieber ein richtiges Video als drei mit zwei falschen."""
    bewertet = [(deckung(anfrage, t.get("titel", "")), str(t.get("dienst") or "") in _UNZUVERLAESSIG, t) for t in treffer]
    beste = max((d for d, _, _ in bewertet), default=0.0)
    if beste == 0:      # kein Titel passt wörtlich (andere Sprache, Umschreibung): den guten Suchdiensten glauben
        return [t for _, schlecht, t in bewertet if not schlecht]
    gut = [b for b in bewertet if b[0] > beste / 2]
    return [t for _, _, t in sorted(gut, key=lambda b: (-b[0], b[1]))]     # sonst bleibt die Reihenfolge der Suche


def gehoert_zum_anderen_wunsch(frage: str, wunsch_ende: int, titel: str) -> bool:
    """„Such ein Rezept für Apfelkuchen … und danach ein Video von The Offspring“: Das Apfelkuchen-Video aus der
    Rezeptsuche ist nicht das gewünschte. wunsch_ende: Stelle hinter dem Wort „Video“ in der Frage."""
    danach = frage[wunsch_ende:]
    if not re.search(r"\b(und|danach|dann|außerdem|anschließend)\b", frage[:wunsch_ende], re.IGNORECASE):
        return False        # nur ein Wunsch: „such mir zu Flugzeugbau ein Video, das alles erklärt“
    return bool(_woerter(danach)) and deckung(danach, titel) == 0 and deckung(frage[:wunsch_ende], titel) > 0


# ---------------------------------------------------------------- Vorschau aus der Seite (og:title, og:image)

_META = re.compile(r"<meta\b[^>]*>", re.IGNORECASE)
_ATTR = re.compile(r'([a-zA-Z:_-]+)\s*=\s*("([^"]*)"|\'([^\']*)\')')


def seiten_meta(html: str) -> dict:
    """og:title, og:image, og:type und og:video:duration bzw. video:duration aus dem <head> einer Seite."""
    import html as h

    meta = {}
    for tag in _META.findall(html[:300_000]):
        attr = {m.group(1).lower(): m.group(3) if m.group(3) is not None else m.group(4) for m in _ATTR.finditer(tag)}
        name = (attr.get("property") or attr.get("name") or "").lower()
        if name in ("og:title", "og:image", "og:type", "og:video:duration", "video:duration", "twitter:image") \
                and name not in meta and attr.get("content"):
            meta[name] = h.unescape(attr["content"]).strip()
    return meta
