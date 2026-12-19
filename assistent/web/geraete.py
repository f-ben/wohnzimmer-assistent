"""Gekoppelte Handys (Android-App): Kopplungscode und Geräte-Zugangsschlüssel.

Ablauf: Im Webinterface wird ein 6-stelliger Code erzeugt (10 Minuten gültig, einmalig, höchstens
5 Fehlversuche). Die App tauscht ihn gegen einen zufälligen Zugangsschlüssel (256 Bit), den sie als
„Authorization: Bearer …“ schickt. Gespeichert wird nur der SHA-256 des Schlüssels – bei 256 Bit Zufall reicht
das, ein langsames Verfahren wie beim Passwort würde nur den Pi bei jeder Anfrage bremsen.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import secrets
import threading
import time
from pathlib import Path
from typing import Callable

log = logging.getLogger(__name__)

KOPPLUNG_S = 600
MAX_FEHLVERSUCHE = 5
ZULETZT_SPEICHERN_S = 300   # „zuletzt benutzt“ höchstens alle 5 Minuten auf die SD-Karte schreiben


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Geraete:
    def __init__(self, datei: Path, zeit: Callable[[], float] = time.time):
        self.datei = Path(datei)
        self.zeit = zeit
        self._lock = threading.Lock()
        self._code: tuple[str, float, int] | None = None   # (Code, gültig bis, Fehlversuche)
        self._geraete = self._laden()

    # ------------------------------------------------------------ Datei

    def _laden(self) -> list[dict]:
        try:
            daten = json.loads(self.datei.read_text(encoding="utf-8"))
            return [g for g in daten if isinstance(g, dict) and g.get("hash") and g.get("id")]
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as e:
            log.warning("%s nicht lesbar (%s) – keine Geräte gekoppelt", self.datei, e)
            return []

    def _speichern(self):
        self.datei.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.datei.with_name(self.datei.name + ".neu")
        tmp.write_text(json.dumps(self._geraete, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.chmod(0o600)
        tmp.replace(self.datei)

    # ------------------------------------------------------------ Koppeln

    def kopplung_starten(self) -> dict:
        """Neuer Code; ein älterer verfällt damit."""
        code = f"{secrets.randbelow(10 ** 6):06d}"
        with self._lock:
            self._code = (code, self.zeit() + KOPPLUNG_S, 0)
        return {"code": code, "gueltig_s": KOPPLUNG_S}

    def koppeln(self, code: str, name: str) -> dict | None:
        """Code gegen Zugangsschlüssel tauschen. None = falsch, abgelaufen oder zu viele Versuche."""
        code = "".join(c for c in str(code) if c.isdigit())
        with self._lock:
            if self._code is None:
                return None
            richtig, bis, versuche = self._code
            if self.zeit() > bis or versuche >= MAX_FEHLVERSUCHE:
                self._code = None
                return None
            if not hmac.compare_digest(code, richtig):
                self._code = (richtig, bis, versuche + 1)
                return None
            self._code = None                           # einmalig
            token = secrets.token_urlsafe(32)
            geraet = {"id": secrets.token_hex(4), "name": (str(name).strip() or "Handy")[:60],
                      "hash": _hash(token), "erstellt": round(self.zeit()), "zuletzt": round(self.zeit())}
            self._geraete.append(geraet)
            self._speichern()
        log.info("Handy gekoppelt: %s", geraet["name"])
        return {"token": token, "id": geraet["id"]}

    # ------------------------------------------------------------ Prüfen und verwalten

    def pruefen(self, token: str | None) -> dict | None:
        if not token:
            return None
        h = _hash(token)
        with self._lock:
            for g in self._geraete:
                if hmac.compare_digest(g["hash"], h):
                    jetzt = round(self.zeit())
                    if jetzt - g.get("zuletzt", 0) >= ZULETZT_SPEICHERN_S:
                        g["zuletzt"] = jetzt
                        try:
                            self._speichern()
                        except OSError as e:
                            log.warning("Geräteliste nicht speicherbar: %s", e)
                    return {"id": g["id"], "name": g["name"]}
        return None

    def liste(self) -> list[dict]:
        with self._lock:
            return [{k: g.get(k) for k in ("id", "name", "erstellt", "zuletzt")} for g in self._geraete]

    def entfernen(self, geraet_id: str) -> bool:
        with self._lock:
            vorher = len(self._geraete)
            self._geraete = [g for g in self._geraete if g["id"] != geraet_id]
            if len(self._geraete) == vorher:
                return False
            self._speichern()
        log.info("Handy entfernt: %s", geraet_id)
        return True
