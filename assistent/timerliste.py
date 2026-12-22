"""Timer auswählen, benennen und auflisten – gemeinsam für die Timer im Wohnzimmer und die auf dem Handy.

Ein Timer ist hier ein dict {"id", "name", "dauer_s" (ursprünglich gestellt), "ende" (Unix-Zeit)}.
Laufen mehrere Timer, wird über die Dauer gelöscht: „Timer auf 10 Minuten“, später „Timer auf 20 Minuten“,
dann „10-Minuten-Timer löschen“ → nur der über 10 Minuten geht weg (Punkt 10 der Todo-Liste).

HandyTimer: Fragen aus der Handy-App stellen Timer nicht auf dem Pi, sondern auf dem Handy. Die App schickt ihre
laufenden Timer mit der Frage, die Timer-Werkzeuge arbeiten auf dieser Liste und melden Änderungen als Ereignis
„timer“ an die App ({"stellen": {...}} bzw. {"loeschen": [id, …]}); die App stellt bzw. löscht sie dann selbst.
"""
from __future__ import annotations

import json
import logging
import math
import re
import time
import uuid
from datetime import datetime, timedelta
from typing import Callable

from .werkzeuge import _dauer_text

log = logging.getLogger(__name__)

TIMER_WERKZEUGE = ("timer_stellen", "timer_auflisten", "timer_loeschen")
MAX_TIMER_S = 7 * 24 * 3600
MAX_HANDY_TIMER = 20

# „den Timer“, „Wecker“ … – sagt nichts darüber, welcher gemeint ist
_ALLGEMEIN = re.compile(r"^(?:(?:den|der|die|das|mein(?:en)?|meinen)\s+)?(?:timer|wecker|erinnerung|countdown)?$",
                        re.IGNORECASE)
_ALLE = {"alle", "alles", "all", "alle timer", "sämtliche"}
_DAUER_IM_NAMEN = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*-?\s*(sekunden?|sek\.?|s\b|minuten?|min\.?|m\b|stunden?|std\.?|h\b)", re.IGNORECASE)


def dauer_aus_text(text: str) -> float | None:
    """„10-Minuten-Timer“ → 600, „1,5 Stunden“ → 5400, „Nudeln“ → None (für Modelle, die die Dauer in den Namen
    schreiben statt in dauer_sekunden)."""
    gesamt, gefunden = 0.0, False
    for zahl, einheit in _DAUER_IM_NAMEN.findall(text or ""):
        e = einheit.lower().rstrip(".")
        faktor = 3600 if e.startswith(("stunde", "std")) or e == "h" else 60 if e.startswith("m") else 1
        gesamt += float(zahl.replace(",", ".")) * faktor
        gefunden = True
    return gesamt if gefunden and gesamt > 0 else None


_UHRZEIT = re.compile(r"\s*(?:um\s+)?(\d{1,2})(?:\s*[:.]\s*(\d{2}))?(?::\d{2})?\s*(?:uhr)?(?:\s*(\d{2}))?\s*", re.IGNORECASE)
_TAGE = {"heute": 0, "morgen": 1, "übermorgen": 2}
NACHT_BIS = 4   # vor 4 Uhr früh meint „morgen um 7“ den kommenden Morgen, nicht den übernächsten


def sekunden_bis(uhrzeit: str, jetzt: datetime, tag: str = "") -> int | None:
    """Sekunden bis zu einer Uhrzeit („7:00“, „18 Uhr“, „7 Uhr 30“). Ohne tag das nächste Mal, sonst heute, morgen oder
    übermorgen. None = nicht verstanden oder heute schon vorbei. Kleine Modelle rechnen das falsch: Nemotron E4B
    traf „stell den Wecker auf 7 Uhr“ in 12 Versuchen nie, sondern z. B. 3:04 oder 10:35 (22.12.2026)."""
    m = _UHRZEIT.fullmatch(str(uhrzeit or ""))
    if not m:
        return None
    stunde, minute = int(m[1]), int(m[2] or m[3] or 0)
    tag = str(tag or "").strip().lower()
    if stunde == 24 and minute == 0:
        stunde = 0
    if stunde > 23 or minute > 59 or (tag and tag not in _TAGE):
        return None
    ziel = jetzt.replace(hour=stunde, minute=minute, second=0, microsecond=0)
    if tag:
        tage = _TAGE[tag]
        if tage and jetzt.hour < NACHT_BIS <= stunde:
            tage -= 1
        ziel += timedelta(days=tage)
    elif ziel <= jetzt:
        ziel += timedelta(days=1)
    # über die Unix-Zeit, sonst fehlt bei der Zeitumstellung eine Stunde; aufgerundet, sonst heißt es „um 17:59 Uhr“
    dauer = math.ceil(ziel.timestamp() - jetzt.timestamp())
    return dauer if dauer > 0 else None


def timer_dauer(sekunden, uhrzeit, tag, zone) -> int | None:
    """Dauer aus timer_stellen: die Uhrzeit rechnet das Programm um, sonst gelten die Sekunden. None = ungültig."""
    if uhrzeit:
        dauer = sekunden_bis(uhrzeit, datetime.now(zone) if zone else datetime.now().astimezone(), tag)
    else:
        try:
            dauer = int(sekunden)
        except (TypeError, ValueError):
            return None
    return dauer if dauer is not None and 0 < dauer <= MAX_TIMER_S else None


def ablauf_text(ende: float, zone) -> str:
    """„um 18:00 Uhr“, an anderen Tagen „morgen um 07:00 Uhr“ bzw. „am 25.12. um 07:00 Uhr“."""
    e, heute = datetime.fromtimestamp(ende, zone), datetime.now(zone).date()
    tage = (e.date() - heute).days
    return {0: "", 1: "morgen ", 2: "übermorgen "}.get(tage, f"am {e.day}.{e.month}. ") + f"um {e:%H:%M} Uhr"


UNGUELTIG = "Ungültige Zeit. Gib 'sekunden' (bis 7 Tage) oder 'uhrzeit' als HH:MM an."


def gleiche_dauer(a: float, b: float) -> bool:
    """Gestellte Dauer ≈ genannte Dauer (Modelle rechnen gern ein paar Sekunden daneben)."""
    return abs(float(a) - float(b)) <= max(2.0, 0.02 * float(b))


def eindeutiger_name(name: str, dauer_s: float, vorhandene) -> str:
    """Zweiter „Timer“ überschreibt den ersten nicht mehr, sondern heißt „Timer 20 Minuten“ (bzw. „… 2“)."""
    name = (name or "").strip() or "Timer"
    belegt = {n.lower() for n in vorhandene}
    if name.lower() not in belegt:
        return name
    kandidat = f"{name} {_dauer_text(dauer_s)}"
    nr = 2
    while kandidat.lower() in belegt:
        kandidat = f"{name} {_dauer_text(dauer_s)} {nr}"
        nr += 1
    return kandidat


def beschreiben(t: dict, jetzt: float | None = None) -> str:
    """„Timer (10 Minuten): noch 4 Minuten und 12 Sekunden“."""
    jetzt = time.time() if jetzt is None else jetzt
    art = "geplante Aktion" if t.get("aktion") else _dauer_text(t["dauer_s"])
    return f"{t['name']} ({art}): noch {_dauer_text(max(0.0, t['ende'] - jetzt))}"


def auflisten(timer: list[dict], jetzt: float | None = None) -> str:
    if not timer:
        return "Keine Timer aktiv."
    return "; ".join(beschreiben(t, jetzt) for t in sorted(timer, key=lambda t: t["ende"]))


def auswaehlen(timer: list[dict], name: str = "", dauer_s: float | None = None) -> tuple[list[dict], str | None]:
    """Welche Timer sollen weg? → (Timer, None) oder ([], Fehlertext fürs Modell).

    Reihenfolge: „alle“ → über die ursprüngliche Dauer → genauer Name → Teil des Namens → Dauer im Namen
    („10-Minuten-Timer“) → läuft nur einer, ist er gemeint. Mehrere gleich lange: der, der zuerst abläuft."""
    name = str(name or "").strip()
    if name.lower() in _ALLE:
        return list(timer), None
    if not timer:
        return [], "Keine Timer aktiv."
    nach_ende = sorted(timer, key=lambda t: t["ende"])
    if dauer_s is None and name:
        dauer_s = dauer_aus_text(name)
    try:
        dauer_s = float(dauer_s) if dauer_s is not None else None
    except (TypeError, ValueError):
        dauer_s = None
    if dauer_s:
        passend = [t for t in nach_ende if not t.get("aktion") and gleiche_dauer(t["dauer_s"], dauer_s)]
        if passend:
            return passend[:1], None
    if name:
        klein = name.lower()
        genau = [t for t in nach_ende if t["name"].lower() == klein]
        if genau:
            return genau[:1], None
        if not _ALLGEMEIN.match(name):
            teil = [t for t in nach_ende if klein in t["name"].lower() or t["name"].lower() in klein]
            if len(teil) == 1:
                return teil, None
    if len(timer) == 1 and not dauer_s and (not name or _ALLGEMEIN.match(name)):
        return list(timer), None
    gemeint = f"über {_dauer_text(dauer_s)}" if dauer_s else f"namens '{name}'" if name else "eindeutig"
    return [], (f"Kein Timer {gemeint}. Aktiv: {auflisten(timer)}. Frag nach, welcher gemeint ist, oder gib "
                f"dauer_sekunden (die ursprünglich gestellte Dauer) an.")


class HandyTimer:
    """Timer-Werkzeuge für eine Frage aus der Handy-App: arbeiten auf den Timern des Handys.

    liste: von der App, je {"id", "name", "dauer_s", "rest_s"}; melden(daten): schickt das Ereignis „timer“."""

    def __init__(self, liste, klingeln_s: int, melden: Callable[[dict], None], zone=None):
        jetzt = time.time()
        self.klingeln_s = int(klingeln_s)
        self.melden = melden
        self.zone = zone
        self.timer: list[dict] = []
        for t in (liste if isinstance(liste, list) else [])[:MAX_HANDY_TIMER]:
            try:
                tid = str(t["id"]).strip()[:40]
                dauer, rest = float(t.get("dauer_s") or 0), float(t.get("rest_s") or 0)
            except (KeyError, TypeError, ValueError, AttributeError):
                continue
            if tid and 0 < dauer <= MAX_TIMER_S and rest > 0:
                self.timer.append({"id": tid, "name": str(t.get("name") or "Timer").strip()[:60] or "Timer",
                                   "dauer_s": dauer, "ende": jetzt + rest})

    def kontext(self) -> str:
        """Zeile für „Stand jetzt“ statt der Timer im Wohnzimmer."""
        return ("Laufende Timer auf dem Handy: " + auflisten(self.timer)) if self.timer else ""

    def ausfuehren(self, name: str, eingabe: dict) -> str:
        eingabe = eingabe if isinstance(eingabe, dict) else {}
        try:
            if name == "timer_stellen":
                return self._stellen(timer_dauer(eingabe.get("sekunden"), eingabe.get("uhrzeit"), eingabe.get("tag"),
                                                 self.zone),
                                     str(eingabe.get("name") or ""), str(eingabe.get("nachricht") or ""))
            if name == "timer_loeschen":
                return self._loeschen(str(eingabe.get("name") or ""), eingabe.get("dauer_sekunden"))
            return auflisten(self.timer)
        except Exception as e:  # noqa: BLE001
            log.exception("Handy-Timer: %s fehlgeschlagen", name)
            return f"Fehler: {e}"

    def _stellen(self, sekunden: int | None, name: str, nachricht: str) -> str:
        if sekunden is None:
            return UNGUELTIG
        if len(self.timer) >= MAX_HANDY_TIMER:
            return "Auf dem Handy laufen schon zu viele Timer."
        name = eindeutiger_name(name, sekunden, [t["name"] for t in self.timer])
        t = {"id": uuid.uuid4().hex[:12], "name": name, "dauer_s": float(sekunden), "ende": time.time() + sekunden}
        self.timer.append(t)
        self.melden({"stellen": {"id": t["id"], "name": name, "dauer_s": sekunden, "nachricht": nachricht[:200],
                                 "klingeln_s": self.klingeln_s}})
        log.info("Handy-Timer gestellt: %s (%s)", name, _dauer_text(sekunden))
        return (f"Timer '{name}' auf dem Handy gestellt: {_dauer_text(sekunden)}, "
                f"läuft ab {ablauf_text(t['ende'], self.zone)}.")

    def _loeschen(self, name: str, dauer_s) -> str:
        weg, fehler = auswaehlen(self.timer, name, dauer_s)
        if fehler:
            return fehler
        ids = [t["id"] for t in weg]
        self.timer = [t for t in self.timer if t["id"] not in ids]
        self.melden({"loeschen": ids})
        log.info("Handy-Timer gelöscht: %s", ", ".join(t["name"] for t in weg) or "keine")
        if len(weg) == 1:
            return f"Timer '{weg[0]['name']}' auf dem Handy gelöscht. Noch aktiv: {auflisten(self.timer)}"
        return f"{len(weg)} Timer auf dem Handy gelöscht."


def handy_timer_lesen(roh) -> list | None:
    """Feld „handy_timer“ einer App-Frage: None = die App stellt keine eigenen Timer (ältere App, „im Wohnzimmer“)."""
    if roh is None:
        return None
    if isinstance(roh, str):
        try:
            roh = json.loads(roh)
        except ValueError:
            return None
    return roh if isinstance(roh, list) else None
