"""Einkaufsliste: in Home Assistant (To-do-Liste, im Handy über die Companion-App) oder lokal als JSON."""
from __future__ import annotations

import json
import logging
import re
import threading
from pathlib import Path
from typing import Callable

log = logging.getLogger(__name__)

def _norm(text: str) -> str:
    t = text.lower().strip()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        t = t.replace(a, b)
    return re.sub(r"[^a-z0-9 ]", "", t)


_KLAMMER = re.compile(r"\([^()]*\)")
_MENGE = re.compile(r"^\s*[\d.,/½¼¾-]+\s*(g|kg|mg|ml|l|el|tl|stück|stk|packung(en)?|päckchen|pck|dosen?|flaschen?|"
                    r"becher|tassen?|bund|liter|gramm)?\.?\s+(?=\D)", re.IGNORECASE)


def _kern(text: str) -> str:
    """Zum Vergleichen ohne Mengen: "Äpfel (säuerlich) (700 g)" und "2 Packungen Butter" → "aepfel", "butter"."""
    if re.match(r"(?i)^([a-z][a-z0-9+.-]*://|www\.)", text.strip()):
        return _norm(text)
    ohne = _MENGE.sub("", _KLAMMER.sub(" ", text))
    return " ".join(_norm(ohne).split()) or _norm(text)


def _schoen(artikel: str) -> str:
    artikel = " ".join(artikel.split()).strip(" .,;")
    if re.match(r"(?i)^([a-z][a-z0-9+.-]*://|www\.)", artikel):
        return artikel   # Link: nicht „Https://…“ draus machen, sonst lässt er sich nicht mehr öffnen
    return artikel[:1].upper() + artikel[1:] if artikel else artikel


def finden(gesucht: str, eintraege: list[str]) -> str | None:
    """Passenden Eintrag finden: exakt, dann Wortanfang, dann enthalten ("Milch" ↔ "2 Liter Milch")."""
    g = _norm(gesucht)
    if not g:
        return None
    normiert = [(_norm(e), e) for e in eintraege]
    for n, e in normiert:
        if n == g:
            return e
    for n, e in normiert:
        if g in n.split() or n in g.split():
            return e
    for n, e in normiert:
        if g in n or n in g:
            return e
    return None


class LokaleListe:
    """Liste in daten/einkaufsliste.json – für den Betrieb ohne Home Assistant. Abgehakt = erledigt (bleibt stehen)."""

    def __init__(self, datei: Path):
        self.datei = datei
        self._lock = threading.Lock()

    def _laden(self) -> list[dict]:
        try:
            return json.loads(self.datei.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return []

    def _speichern(self, liste: list[dict]):
        self.datei.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.datei.with_suffix(".tmp")
        tmp.write_text(json.dumps(liste, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.datei)

    def offen(self) -> list[str]:
        return [e["artikel"] for e in self._laden() if not e.get("erledigt")]

    def erledigt(self) -> list[str]:
        return [e["artikel"] for e in self._laden() if e.get("erledigt")]

    def hinzufuegen(self, artikel: str):
        with self._lock:
            liste = self._laden()
            liste.append({"artikel": artikel, "erledigt": False})
            self._speichern(liste)

    def _aendern(self, artikel: str, erledigt: bool, neu: bool | None):
        """Ersten Eintrag mit dem Text und dem Zustand `erledigt` ändern: neu=None löscht ihn."""
        with self._lock:
            liste = self._laden()
            for i, e in enumerate(liste):
                if e["artikel"] == artikel and bool(e.get("erledigt")) == erledigt:
                    if neu is None:
                        del liste[i]
                    else:
                        e["erledigt"] = neu
                    break
            self._speichern(liste)

    def abhaken(self, artikel: str):
        self._aendern(artikel, False, True)

    def zuruecklegen(self, artikel: str):
        self._aendern(artikel, True, False)

    def loeschen(self, artikel: str, erledigt: bool = True):
        self._aendern(artikel, erledigt, None)


class HaListe:
    """To-do-Liste in Home Assistant (z. B. todo.shopping_list) über deren Dienste. Abhaken setzt den Eintrag auf
    erledigt (`completed`) – wie in der Home-Assistant-App, wo er unter „Erledigt“ stehen bleibt."""

    def __init__(self, ha: Callable, entity: str):
        self.ha = ha
        self.entity = entity
        self._uids: dict[str, dict[str, list[str]]] = {}   # Status → summary → IDs, aus dem letzten Abruf

    def _holen(self, status: str) -> list[str]:
        antwort = self.ha("POST", "/api/services/todo/get_items?return_response",
                          json={"entity_id": self.entity, "status": status})
        eintraege = antwort.get("service_response", {}).get(self.entity, {}).get("items", [])
        uids: dict[str, list[str]] = {}
        for e in eintraege:
            if e.get("summary") and e.get("uid"):
                uids.setdefault(e["summary"], []).append(e["uid"])
        self._uids[status] = uids
        return [e["summary"] for e in eintraege if e.get("summary")]

    def offen(self) -> list[str]:
        return self._holen("needs_action")

    def erledigt(self) -> list[str]:
        return self._holen("completed")

    def _id(self, artikel: str, status: str) -> str:
        # Über die ID: eindeutig, auch bei doppelten Einträgen und Sonderzeichen im Text
        uids = self._uids.get(status, {}).get(artikel) or []
        return uids.pop(0) if uids else artikel

    def hinzufuegen(self, artikel: str):
        self.ha("POST", "/api/services/todo/add_item", json={"entity_id": self.entity, "item": artikel})

    def abhaken(self, artikel: str):
        self.ha("POST", "/api/services/todo/update_item",
                json={"entity_id": self.entity, "item": self._id(artikel, "needs_action"), "status": "completed"})

    def zuruecklegen(self, artikel: str):
        self.ha("POST", "/api/services/todo/update_item",
                json={"entity_id": self.entity, "item": self._id(artikel, "completed"), "status": "needs_action"})

    def loeschen(self, artikel: str, erledigt: bool = True):
        ziel = self._id(artikel, "completed" if erledigt else "needs_action")
        self.ha("POST", "/api/services/todo/remove_item", json={"entity_id": self.entity, "item": ziel})


class Einkaufsliste:
    """Einkaufsliste über einem Speicher (LokaleListe oder HaListe). Abgehakte Einträge bleiben als „erledigt“
    stehen: Die Handy-App zeigt sie unter „Erledigte anzeigen“ und kann sie zurücklegen oder ganz löschen."""

    def __init__(self, speicher):
        self.s = speicher

    def hinzufuegen(self, artikel: list[str]) -> dict:
        offen = self.s.offen()
        erledigt = None
        neu, schon = [], []
        for a in (_schoen(x) for x in artikel):
            if not a:
                continue
            # gleich bis auf Mengen: "Äpfel" steht als "Äpfel (säuerlich) (700 g)" schon drauf (Nemotron, 19.12.2026)
            if any(_kern(e) == _kern(a) for e in offen):
                schon.append(a)
                continue
            if erledigt is None:
                erledigt = self.s.erledigt()
            alt = next((e for e in erledigt if _norm(e) == _norm(a)), None)
            if alt is not None:      # steht schon unter „erledigt“: zurückholen statt doppelt anlegen
                self.s.zuruecklegen(alt)
                erledigt.remove(alt)
                a = alt
            else:
                self.s.hinzufuegen(a)
            offen.append(a)
            neu.append(a)
        return {"hinzugefuegt": neu, "stand_schon_drauf": schon, "anzahl_jetzt": len(offen)}

    def entfernen(self, artikel: list[str], genau: bool = False) -> dict:
        """Abhaken: Einträge auf „erledigt“ setzen. genau: nur gleich geschriebene Einträge (Handy-App) – sonst
        unscharf wie bei der Sprache.

        Die App kennt die Einträge wörtlich. Ein schon abgehaktes "Tomaten" darf beim späteren Abgleich nicht
        unscharf "Tomatenmark" treffen."""
        offen = self.s.offen()
        weg, nicht = [], []
        for a in artikel:
            treffer = next((e for e in offen if _norm(e) == _norm(a)), None) if genau else finden(a, offen)
            if treffer is None:
                nicht.append(a)
                continue
            self.s.abhaken(treffer)
            offen.remove(treffer)
            weg.append(treffer)
        geblieben = []
        if weg:
            # Nachsehen statt glauben: Home Assistant meldet Erfolg auch, wenn der Eintrag stehen bleibt
            nachher = self.s.offen()
            for t in dict.fromkeys(weg):
                if nachher.count(t) > offen.count(t):
                    log.warning("Einkaufsliste: %r steht nach dem Abhaken noch da (%d×)", t, nachher.count(t))
                    geblieben.append(t)
            weg = [t for t in weg if t not in geblieben]
            offen = nachher
        ergebnis = {"entfernt": weg, "anzahl_jetzt": len(offen)}
        if geblieben:
            ergebnis["nicht_entfernt"] = geblieben
        if nicht:
            ergebnis["nicht_gefunden"] = nicht
            ergebnis["auf_der_liste"] = offen
        return ergebnis

    def loeschen(self, artikel: list[str]) -> dict:
        """Ganz aus der Liste löschen (Handy-App, ✕ bei „erledigt“). Gesucht wird wörtlich unter den erledigten,
        dann unter den offenen – offline abgehakt und gleich gelöscht kommt beim Pi als offen an."""
        erledigt, offen = self.s.erledigt(), self.s.offen()
        geloescht, nicht = [], []
        for a in artikel:
            treffer = next((e for e in erledigt if _norm(e) == _norm(a)), None)
            if treffer is not None:
                self.s.loeschen(treffer, erledigt=True)
                erledigt.remove(treffer)
            else:
                treffer = next((e for e in offen if _norm(e) == _norm(a)), None)
                if treffer is None:
                    nicht.append(a)
                    continue
                self.s.loeschen(treffer, erledigt=False)
                offen.remove(treffer)
            geloescht.append(treffer)
        return {"geloescht": geloescht, "nicht_gefunden": nicht}

    def erledigt(self) -> list[str]:
        return self.s.erledigt()

    def anzeigen(self) -> dict:
        offen = self.s.offen()
        return {"artikel": offen, "anzahl": len(offen)} if offen else {"artikel": [], "hinweis": "Die Liste ist leer."}

    def leeren(self) -> dict:
        """Alles abhaken – die Einträge stehen danach unter „erledigt“ und lassen sich zurückholen."""
        offen = self.s.offen()
        for a in offen:
            self.s.abhaken(a)
        return {"geleert": True, "entfernt_anzahl": len(offen)}
