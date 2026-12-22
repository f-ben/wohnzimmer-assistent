"""HTTP-Server des Webinterfaces (nur Standardbibliothek, damit auf dem Pi nichts dazu muss)."""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import sys
import tempfile
import threading
import time
import urllib.request
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs, quote, urlparse

from ..config import BASIS, yaml_laden
from ..protokoll import unterschiede
from ..videos import EINBETT_HOSTS
from . import aktualisieren, qr, schnellzugriff
from .geraete import Geraete
from .modelle import Modelle, yaml_wert_setzen
from .musikquelle import Musikquelle, freigabe_normalisieren
from .musikquelle import pruefen as freigabe_pruefen
from .netz import Netz
from .system import System, ausfuehren, rauschen, zeit_entdoppeln

log = logging.getLogger(__name__)

SEITE = Path(__file__).with_name("seite.html")
SITZUNG_S = 7 * 24 * 3600
ENV_BEKANNT = ["ANTHROPIC_API_KEY", "LOKAL_API_KEY", "GROQ_API_KEY", "OPENAI_API_KEY", "HA_TOKEN", "HF_TOKEN", "GRADIUM_API_KEY", "ELEVENLABS_API_KEY",
               "STT_API_KEY", "TTS_API_KEY"]
ENV_NAME = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")
from ..anhaenge import MAX_ANHAENGE, MAX_KOERPER_BYTES as MAX_ANHANG_KOERPER  # noqa: E402
MAX_AUDIO = 2_000_000          # Spracheingabe „Remote“ der App (WAV), wie in steuerung.MAX_AUDIO_BYTES
GEHEIM = {"passwort", "wert", "token", "code"}   # landen nie im Log


def aktion_beschreiben(pfad: str, d: dict) -> str:
    """Was im Webinterface gedrückt wurde, in Worten fürs Log – ohne Passwörter und Schlüsselwerte."""
    g = lambda k: str(d.get(k, "") or "")   # noqa: E731
    texte = {
        "/api/config": "config.yaml speichern",
        "/api/systemprompt": ("Kleiner Prompt" if d.get("klein") else "Systemprompt") + (
                              ": eingebaute Vorlage" if d.get("standard") else
                              f" speichern ({len(g('text'))} Zeichen)"),
        "/api/env": f"Schlüssel {g('name')} " + ("setzen" if d.get("wert") else "entfernen"),
        "/api/fragen": f"Unterhaltung: {g('text')[:80]!r}" + (f" (+{len(d['anhaenge'])} Anhänge)"
                                                       if isinstance(d.get("anhaenge"), list) and d["anhaenge"] else ""),
        "/api/vergessen": "Neue Unterhaltung",
        "/api/dienst": f"Assistent: {g('aktion')}",
        "/api/system/neustart": "Pi neu starten",
        "/api/sagen": f"Probesatz sprechen: {g('text')[:80]!r}",
        "/api/wlan": f"WLAN verbinden mit {g('ssid')!r}",
        "/api/wlan/hotspot": "Hotspot " + ("starten" if d.get("an") else "beenden"),
        "/api/kopplung": "Handy-Kopplungscode erzeugen",
        "/api/abmelden": "Abmelden",
        "/api/geraete": f"Handy {g('entfernen')} entfernen",
        "/api/bt": f"Bluetooth {g('aktion')} {g('mac')}".strip(),
        "/api/spracherkennung": f"Spracherkennung → {g('anbieter')} {g('url')}".strip(),
        "/api/sprachmodell": f"KI-Agent → {g('gehirn')}, Modell {g('modell')!r} {g('url')}".strip(),
        "/api/schnellzugriff": ("Schnellzugriff: Standard-Kacheln" if d.get("standard") else
                                f"Schnellzugriff speichern: {len(d.get('befehle') or [])} Kacheln"),
        "/api/regler": "Regler speichern: " + ", ".join(f"{k}={v}" for k, v in (d.get("werte") or {}).items()),
    }
    if pfad == "/api/ausgabe":
        if d.get("aktion"):
            return f"Ausgabe {g('aktion')} {g('mac')}".strip()
        return f"Ausgabe wählen: {g('mac') or g('name')}"
    if pfad == "/api/modelle":
        teile = [f"{g('art')} {g('aktion')}: {g('id')}"]
        if d.get("schwelle") not in (None, ""):
            teile.append(f"Schwelle {g('schwelle')}")
        if d.get("url"):
            teile.append(g("url"))
        if d.get("neustart") is False:
            teile.append("(Neustart später)")
        return ", ".join(teile)
    if pfad in texte:
        return texte[pfad]
    felder = ", ".join(f"{k}={str(v)[:60]}" for k, v in sorted(d.items()) if k not in GEHEIM)
    return f"{pfad} {felder}".strip()
MAX_SYSTEMPROMPT = 50_000
MAX_KLEINER_PROMPT = 4_000      # kleine Modelle treffen mit langen Prompts die Werkzeuge schlechter
SYSTEMPROMPT_KOPF = ("# Eigene Vorlage für den Systemprompt (im Webinterface unter System bearbeitet). Wird bei jeder "
                     "Frage neu gelesen – kein Neustart nötig.\n"
                     "# Zurück zur eingebauten Vorlage: im Webinterface „Eingebaute Vorlage“ wählen oder diese Datei "
                     "löschen.\n\n")
FRAGE_TIMEOUT_S = 300          # so lange darf zwischen zwei Antwortstücken Ruhe sein (Werkzeuge, Websuche)
# Bilder der Bildersuche im Chat kommen von fremden Seiten (wie in der App) – nur Bilder, kein Skript, kein Abruf.
# Videos: nur die Player von YouTube (ohne Cookies), Vimeo und Dailymotion dürfen als Rahmen in den Chat.
CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self'; "
       "img-src 'self' data: blob: https: http:; frame-src " + " ".join(f"https://{h}" for h in EINBETT_HOSTS))


# ---------------------------------------------------------------- Passwort

def passwort_hash(passwort: str) -> str:
    salz = secrets.token_bytes(16)
    h = hashlib.scrypt(passwort.encode(), salt=salz, n=2 ** 14, r=8, p=1)
    return f"scrypt${salz.hex()}${h.hex()}"


def passwort_pruefen(passwort: str, gespeichert: str) -> bool:
    try:
        art, salz, h = gespeichert.strip().split("$")
        if art != "scrypt":
            return False
        neu = hashlib.scrypt(passwort.encode(), salt=bytes.fromhex(salz), n=2 ** 14, r=8, p=1)
        return hmac.compare_digest(neu.hex(), h)
    except (ValueError, TypeError):
        return False


# ---------------------------------------------------------------- .env

def env_lesen(pfad: Path) -> dict[str, str]:
    werte = {}
    try:
        for z in pfad.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^\s*([A-Z][A-Z0-9_]*)\s*=\s*(.*)$", z)
            if m:
                werte[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    except OSError:
        pass
    return werte


def env_setzen(pfad: Path, name: str, wert: str):
    zeilen = pfad.read_text(encoding="utf-8").splitlines() if pfad.exists() else []
    neu, gesetzt = [], False
    for z in zeilen:
        if re.match(rf"^\s*{re.escape(name)}\s*=", z):
            if not gesetzt:
                neu.append(f"{name}={wert}")
                gesetzt = True
            continue
        neu.append(z)
    if not gesetzt:
        neu.append(f"{name}={wert}")
    tmp = pfad.with_name(".env.neu")
    tmp.write_text("\n".join(neu) + "\n", encoding="utf-8")
    tmp.chmod(0o600)
    tmp.replace(pfad)


def maskieren(wert: str) -> str:
    if not wert:
        return ""
    return ("•" * 6 + wert[-4:]) if len(wert) > 8 else "•" * len(wert)


# ---------------------------------------------------------------- Anwendung

class App:
    def __init__(self, cfg: dict, basis: Path = BASIS, run=ausfuehren, bt=None, audioweg=None, modelle=None,
                 musikquelle=None):
        self.cfg = cfg
        self.basis = Path(basis)
        self.run = run
        self.musikquelle = musikquelle or Musikquelle(run)
        self.system = System(self.basis, run)
        self.netz = Netz(cfg.get("web", {}), run)
        if bt is None:
            from ..bt import Bluetooth

            bt = Bluetooth(cfg, run)
        self.bt = bt
        if audioweg is None and cfg.get("audio", {}).get("system") == "pipewire":
            from ..audioweg import Audioweg

            audioweg = Audioweg(dict(cfg, daten_ordner=self.basis / "daten"), run)
        self.audioweg = audioweg
        self.modelle = modelle or Modelle(self.basis, self.config_lesen, self.config_speichern,
                                          lambda: self.system.dienst("restart"),
                                          env=lambda: env_lesen(self.basis / ".env"))
        self.geraete = Geraete(self.basis / "daten" / "app_geraete.json")
        self.sitzungen: dict[str, float] = {}
        self.fehlversuche: list[float] = []
        self._lock = threading.Lock()

    # ------------------------------------------------------------ Anmeldung

    @property
    def passwort_datei(self) -> Path:
        return self.basis / "daten" / "web_passwort"

    def anmelden(self, passwort: str) -> str | None:
        jetzt = time.time()
        with self._lock:
            self.fehlversuche = [t for t in self.fehlversuche if jetzt - t < 60]
            if len(self.fehlversuche) >= 10:
                return None
        try:
            gespeichert = self.passwort_datei.read_text()
        except OSError:
            return None
        if not passwort_pruefen(passwort, gespeichert):
            with self._lock:
                self.fehlversuche.append(jetzt)
            time.sleep(1)
            return None
        token = secrets.token_urlsafe(32)
        with self._lock:
            self.sitzungen[token] = jetzt + SITZUNG_S
        return token

    def gueltig(self, token: str | None) -> bool:
        if not token:
            return False
        with self._lock:
            ablauf = self.sitzungen.get(token, 0)
            if ablauf < time.time():
                self.sitzungen.pop(token, None)
                return False
            return True

    # ------------------------------------------------------------ Assistent (interne Schnittstelle)

    def _steuerung(self, pfad: str, daten: dict | None = None) -> dict:
        port = int(self.cfg.get("steuerung", {}).get("port", 8766))
        req = urllib.request.Request(f"http://127.0.0.1:{port}{pfad}",
                                     data=json.dumps(daten).encode() if daten is not None else None,
                                     headers={"Content-Type": "application/json"})
        try:
            # Großzügig: Rechnet der Pi gerade Sprache, antwortet der Assistent schon mal träge
            with urllib.request.urlopen(req, timeout=5) as r:
                return json.loads(r.read())
        except Exception as e:  # noqa: BLE001
            return {"fehler": f"Assistent nicht erreichbar ({e.__class__.__name__})"}

    def steuerung_anfrage(self, pfad: str, daten: dict | None = None, roh: bytes | None = None,
                          art: str = "application/json", timeout: float = 30) -> tuple[int, dict]:
        """Wie _steuerung, aber mit Statuscode – für die Handy-App, die Fehler unterscheiden muss."""
        port = int(self.cfg.get("steuerung", {}).get("port", 8766))
        if daten is not None:
            roh = json.dumps(daten).encode()
        req = urllib.request.Request(f"http://127.0.0.1:{port}{pfad}", data=roh, headers={"Content-Type": art})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, json.loads(r.read())
        except HTTPError as e:
            try:
                return e.code, json.loads(e.read())
            except ValueError:
                return e.code, {"fehler": f"Fehler {e.code}"}
        except Exception as e:  # noqa: BLE001
            return 503, {"fehler": f"Assistent nicht erreichbar ({e.__class__.__name__})"}

    def app_befehle(self) -> list[dict]:
        """Schnellbefehle der App aus app.befehle – kaputte Einträge werden übersprungen."""
        aus = []
        for b in self.cfg.get("app", {}).get("befehle") or []:
            if not isinstance(b, dict) or not str(b.get("titel", "")).strip():
                continue
            satz, entity = str(b.get("satz", "") or "").strip(), str(b.get("entity", "") or "").strip()
            if satz or entity:    # mit „entity“ schaltet die Kachel direkt um, ein Satz ist dann nicht nötig
                aus.append({"titel": str(b["titel"]).strip()[:40], "satz": satz[:300], "entity": entity[:120],
                            "symbol": str(b.get("symbol", "") or "").strip()[:20]})
        return aus

    def schnellzugriff(self) -> dict:
        """Kacheln für den Reiter „Schnellzugriff“: die aktuellen, ob sie aus config.yaml kommen, die Standardliste."""
        from ..config import STANDARD

        try:
            eigen = schnellzugriff.eigene_liste(yaml_laden(self.config_lesen()["text"], "config.yaml"))
        except Exception:  # noqa: BLE001
            eigen = False
        standard, _ = schnellzugriff.pruefen(STANDARD["app"]["befehle"])
        return {"befehle": self.app_befehle(), "eigen": eigen, "standard": standard, "symbole": schnellzugriff.SYMBOLE}

    def schnellzugriff_speichern(self, d: dict) -> dict:
        """Kacheln in config.yaml schreiben (nur der Block app.befehle) und sofort übernehmen – die App holt sie
        beim nächsten Aktualisieren, ein Neustart ist nicht nötig. standard=True: Block entfernen."""
        import copy

        from ..config import STANDARD

        if d.get("standard"):
            liste = None
        else:
            liste, fehler = schnellzugriff.pruefen(d.get("befehle"))
            if fehler:
                return {"fehler": "\n".join(fehler)}
        text = schnellzugriff.befehle_setzen(self.config_lesen()["text"], liste)
        try:   # nachprüfen, dass genau das in der Datei steht – sonst lieber nichts schreiben
            neu = yaml_laden(text, "config.yaml") or {}
            drin = (neu.get("app") or {}).get("befehle") if liste is not None else None
            if liste is not None and schnellzugriff.pruefen(drin) != (liste, []):
                raise ValueError("Inhalt weicht ab")
            if liste is None and schnellzugriff.eigene_liste(neu):
                raise ValueError("Block noch vorhanden")
        except Exception as e:  # noqa: BLE001
            log.warning("Schnellzugriff: config.yaml nicht sicher änderbar: %s", e)
            return {"fehler": "config.yaml ließ sich nicht sicher ändern – bitte unter System den Abschnitt app.befehle "
                              "von Hand prüfen."}
        e = self.config_speichern(text)
        if "fehler" in e:
            return e
        self.cfg.setdefault("app", {})["befehle"] = copy.deepcopy(STANDARD["app"]["befehle"] if liste is None else liste)
        return {"ok": True, "befehle": self.app_befehle(),
                "hinweis": ("Standard-Kacheln wiederhergestellt." if liste is None else "Gespeichert.")
                + " Die App zeigt sie beim nächsten Öffnen oder Aktualisieren – kein Neustart nötig."}

    # ------------------------------------------------------------ Musik

    def musik_einstellungen(self, mit_status: bool = True) -> dict:
        """Für Einstellungen → Musik: was eingetragen ist, ob eingerichtet, ob eingehängt, die Sammlung."""
        m = self.cfg.get("musik") or {}
        e = {"freigabe": str(m.get("freigabe") or ""), "benutzer": str(m.get("benutzer") or ""),
             "smb_optionen": str(m.get("smb_optionen") or ""), "ordner": str(m.get("ordner") or "/mnt/musik"),
             "beim_sprechen": str(m.get("beim_sprechen") or "pausieren"),
             **self.musikquelle.eingerichtet()}
        if mit_status:
            e["einhaengen"] = self.musikquelle.status() if e["freigabe"] else {"ok": False, "text": ""}
            code, e["musik"] = self.steuerung_anfrage("/musik", timeout=5)
        return e

    def musik_verbinden(self, d: dict) -> dict:
        """Freigabe eintragen (config.yaml), einhängen (Helfer, Passwort über stdin) und die Sammlung einlesen."""
        freigabe = freigabe_normalisieren(str(d.get("freigabe", "")))
        benutzer = str(d.get("benutzer", "") or "").strip()
        optionen = str(d.get("smb_optionen", "") or "").strip()
        fehler = freigabe_pruefen(freigabe, benutzer, optionen)
        if fehler:
            return {"fehler": fehler}
        e = self.musikquelle.einhaengen(freigabe, benutzer, str(d.get("passwort", "") or ""), optionen)
        if "fehler" in e:
            return e
        text = self.config_lesen()["text"]
        for k, v in (("freigabe", freigabe), ("benutzer", benutzer), ("smb_optionen", optionen)):
            text = yaml_wert_setzen(text, "musik", k, v)
        gespeichert = self.config_speichern(text)
        if "fehler" in gespeichert:
            return {"fehler": f"Eingehängt, aber config.yaml nicht gespeichert: {gespeichert['fehler']}"}
        self.cfg.setdefault("musik", {}).update(freigabe=freigabe, benutzer=benutzer, smb_optionen=optionen)
        code, einlesen = self.steuerung_anfrage("/musik", {"einlesen": True}, timeout=10)
        hinweis = "Verbunden. Die Sammlung wird jetzt eingelesen – das dauert beim ersten Mal ein paar Minuten."
        if code != 200:
            hinweis = "Verbunden. Der Assistent läuft gerade nicht – er liest die Sammlung nach dem Start ein."
        return {"ok": True, "hinweis": hinweis, "text": e.get("text", "")}

    def musik_trennen(self) -> dict:
        e = self.musikquelle.aushaengen()
        text = yaml_wert_setzen(self.config_lesen()["text"], "musik", "freigabe", "")
        gespeichert = self.config_speichern(text)
        if "fehler" in gespeichert:
            return gespeichert
        self.cfg.setdefault("musik", {})["freigabe"] = ""
        return {"ok": bool(e.get("ok")), "hinweis": "Freigabe getrennt."}

    def steuerung_roh(self, pfad: str, daten: dict, timeout: float = 60) -> tuple[int, str, bytes]:
        """Wie steuerung_anfrage, aber die Antwort unverändert (z. B. WAV der Sprachausgabe)."""
        port = int(self.cfg.get("steuerung", {}).get("port", 8766))
        req = urllib.request.Request(f"http://127.0.0.1:{port}{pfad}", data=json.dumps(daten).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, r.headers.get("Content-Type", "application/octet-stream"), r.read()
        except HTTPError as e:
            return e.code, "application/json; charset=utf-8", e.read()
        except Exception as e:  # noqa: BLE001
            return 503, "application/json; charset=utf-8", json.dumps(
                {"fehler": f"Assistent nicht erreichbar ({e.__class__.__name__})"}).encode()

    # ------------------------------------------------------------ Einstellungen

    def config_lesen(self) -> dict:
        pfad = self.basis / "config.yaml"
        return {"text": pfad.read_text(encoding="utf-8") if pfad.exists() else ""}

    def config_speichern(self, text: str) -> dict:
        if len(text) > 200_000:
            return {"fehler": "zu groß"}
        try:
            daten = yaml_laden(text, "config.yaml")
        except Exception as e:  # noqa: BLE001
            return {"fehler": f"Fehler in der Datei: {e}"}
        if daten is not None and not isinstance(daten, dict):
            return {"fehler": "Die Datei muss aus Abschnitten bestehen (z. B. 'assistent:')."}
        # Komplett laden wie der Assistent – fängt falsche Typen u. a. ab
        with tempfile.NamedTemporaryFile("w", suffix=".yaml", dir=self.basis, delete=False, encoding="utf-8") as f:
            f.write(text)
            tmp = Path(f.name)
        try:
            from ..config import laden

            laden(tmp)
        except Exception as e:  # noqa: BLE001
            tmp.unlink(missing_ok=True)
            log.warning("config.yaml nicht gespeichert: %s", e)
            return {"fehler": f"Die Einstellungen lassen sich nicht laden: {e}"}
        ziel = self.basis / "config.yaml"
        alt = None
        if ziel.exists():
            alt_text = ziel.read_text(encoding="utf-8")
            (self.basis / "config.yaml.vorher").write_text(alt_text, encoding="utf-8")
            try:
                alt = yaml_laden(alt_text, "config.yaml")
            except Exception:  # noqa: BLE001
                alt = None
        tmp.replace(ziel)
        aenderungen = unterschiede(alt if isinstance(alt, dict) else {}, daten or {})
        log.info("config.yaml gespeichert: %s", "; ".join(aenderungen) if aenderungen else "keine Änderung an Werten")
        return {"ok": True, "hinweis": "Gespeichert. Wirksam nach Neustart des Assistenten.",
                "sicherung": "config.yaml.vorher"}

    def env_liste(self) -> list[dict]:
        werte = env_lesen(self.basis / ".env")
        namen = ENV_BEKANNT + [n for n in werte if n not in ENV_BEKANNT]
        return [{"name": n, "gesetzt": bool(werte.get(n)), "vorschau": maskieren(werte.get(n, ""))} for n in namen]

    # ------------------------------------------------------------ Systemprompt

    def systemprompt(self) -> dict:
        rc, aus = self.run([sys.executable, "-m", "assistent", "--systemprompt"], 60)
        return {"text": aus, "ok": rc == 0}

    def _systemprompt_pfad(self, klein: bool = False) -> Path | None:
        """klein: der kurze Prompt für kleine Modelle (eigene Datei)."""
        schluessel, standard = (("systemprompt_klein_datei", "systemprompt_klein.txt") if klein else
                                ("systemprompt_datei", "systemprompt.txt"))
        datei = str((self.cfg.get("assistent") or {}).get(schluessel, standard) or "")
        if not datei:
            return None
        pfad = Path(datei)
        return pfad if pfad.is_absolute() else self.basis / pfad

    def systemprompt_vorlage(self) -> dict:
        """Eingebaute und eigene Vorlage (eigener Prozess: das Gehirn lädt anthropic und httpx)."""
        rc, aus = self.run([sys.executable, "-m", "assistent", "--systemprompt-vorlage"], 60)
        for zeile in reversed(aus.splitlines()):
            if zeile.startswith("{"):
                try:
                    d = json.loads(zeile)
                except ValueError:
                    break
                d["bearbeitbar"] = self._systemprompt_pfad() is not None
                if isinstance(d.get("klein"), dict):
                    d["klein"]["bearbeitbar"] = self._systemprompt_pfad(klein=True) is not None
                return d
        return {"fehler": "Vorlage nicht lesbar: " + aus.strip()[-300:]}

    def systemprompt_speichern(self, text: str, standard: bool = False, klein: bool = False) -> dict:
        """Eigene Vorlage nach systemprompt.txt (vorige Fassung → .vorher); standard: zurück zur eingebauten.
        Das Gehirn liest die Datei bei jeder Frage neu – kein Neustart nötig."""
        pfad = self._systemprompt_pfad(klein)
        if pfad is None:
            return {"fehler": f"In config.yaml ist assistent.systemprompt_{'klein_' if klein else ''}datei leer – eine eigene Vorlage ist aus."}
        sicherung = pfad.with_name(pfad.name + ".vorher")
        if standard:
            if pfad.exists():
                pfad.replace(sicherung)
                log.info("Systemprompt: zurück zur eingebauten Vorlage (vorige Fassung in %s)", sicherung.name)
            return {"ok": True, "hinweis": "Eingebaute Vorlage – gilt ab der nächsten Frage."}
        text = text.replace("\r\n", "\n").strip()
        if not text:
            return {"fehler": "Der Systemprompt ist leer. Für die eingebaute Fassung „Eingebaute Vorlage“ wählen."}
        grenze = MAX_KLEINER_PROMPT if klein else MAX_SYSTEMPROMPT
        if len(text) > grenze:
            return {"fehler": f"Zu lang ({len(text)} Zeichen, höchstens {grenze})."}
        if text.startswith("#"):
            return {"fehler": "Die erste Zeile darf nicht mit # beginnen: Solche Zeilen am Anfang gelten als "
                              "Erklärung und gehen nicht an die KI."}
        if pfad.exists():
            sicherung.write_bytes(pfad.read_bytes())
        neu = pfad.with_name(pfad.name + ".neu")
        neu.write_text(SYSTEMPROMPT_KOPF + text + "\n", encoding="utf-8")
        neu.replace(pfad)
        log.info("Systemprompt gespeichert (%d Zeichen) in %s", len(text), pfad.name)
        return {"ok": True, "hinweis": "Gespeichert – gilt ab der nächsten Frage, ohne Neustart."}

    # ------------------------------------------------------------ Werkzeuge der KI

    def werkzeuge(self) -> dict:
        """Reiter „Werkzeuge“: eigener Prozess, damit das Webinterface weder httpx noch die Werkzeuge lädt."""
        rc, aus = self.run([sys.executable, "-m", "assistent", "--werkzeuge"], 60)
        # stdout und stderr kommen zusammen – das JSON steht allein in einer Zeile
        for zeile in reversed(aus.splitlines()):
            if zeile.startswith("{"):
                try:
                    return json.loads(zeile)
                except ValueError:
                    break
        return {"fehler": "Werkzeuge konnten nicht gelesen werden: " + (aus.strip()[-300:] or f"Fehler {rc}")}


# ---------------------------------------------------------------- HTTP

MUSIK_TEXTFELDER = {"aktion": 20, "suche": 200, "art": 20, "album": 300, "kuenstler": 300, "liste": 300, "name": 200}


def musik_befehl(d: dict) -> dict:
    """Nur bekannte Felder mit begrenzter Länge an den Assistenten weiterreichen (App und Webinterface)."""
    aus: dict = {k: str(d[k])[:n] for k, n in MUSIK_TEXTFELDER.items() if d.get(k) not in (None, "")}
    for k in ("wert", "start"):
        if isinstance(d.get(k), (int, float)) and not isinstance(d.get(k), bool):
            aus[k] = int(d[k])
    if isinstance(d.get("mischen"), bool):
        aus["mischen"] = d["mischen"]
    if isinstance(d.get("pfade"), list):
        aus["pfade"] = [str(p)[:500] for p in d["pfade"][:200] if isinstance(p, str)]
    return aus


def log_filtern(text: str, suche: str) -> str:
    """Nur Zeilen, die `suche` enthalten (Groß-/Kleinschreibung egal); leere Suche = alles."""
    if not suche:
        return text
    treffer = [z for z in text.splitlines() if suche.lower() in z.lower()]
    return "\n".join(treffer) + ("\n" if treffer else "")


def handler_fuer(app: App):
    class Handler(BaseHTTPRequestHandler):
        server_version = "Assistent"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            log.debug("%s %s", self.address_string(), fmt % args)

        def _wer(self) -> str:
            return f"Web {self.client_address[0]}"

        def _aktion(self, text: str):
            """Merken und loggen, was gedrückt wurde; ein Fehler in der Antwort wird dann dazu geloggt."""
            self._letzte_aktion = text
            log.info("%s: %s", self._wer(), text)

        # ---------------------------------------------------- Hilfen

        def _senden(self, code: int, roh: bytes, art: str, extra: dict | None = None):
            self.send_response(code)
            self.send_header("Content-Type", art)
            self.send_header("Content-Length", str(len(roh)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(roh)

        def _json(self, code: int, daten, extra: dict | None = None):
            aktion = getattr(self, "_letzte_aktion", "")
            if aktion and isinstance(daten, dict) and (code >= 400 or daten.get("fehler")):
                log.warning("%s: %s → Fehler: %s", self._wer(), aktion, str(daten.get("fehler") or code)[:300])
            self._letzte_aktion = ""
            self._senden(code, json.dumps(daten, ensure_ascii=False).encode(), "application/json; charset=utf-8", extra)

        def _token(self) -> str | None:
            for teil in (self.headers.get("Cookie") or "").split(";"):
                k, _, v = teil.strip().partition("=")
                if k == "sitzung":
                    return v
            return None

        def _koerper(self, maximal: int) -> bytes | None:
            laenge = int(self.headers.get("Content-Length") or 0)
            if laenge > maximal:
                self._json(413, {"fehler": "zu groß"})
                return None
            return self.rfile.read(laenge) if laenge else b""

        def _json_koerper(self, maximal: int = 300_000) -> dict | None:
            roh = self._koerper(maximal)
            if roh is None:
                return None
            try:
                d = json.loads(roh or b"{}")
                return d if isinstance(d, dict) else {}
            except ValueError:
                self._json(400, {"fehler": "kein JSON"})
                return None

        def _bearer(self) -> str | None:
            art, _, wert = (self.headers.get("Authorization") or "").partition(" ")
            return wert.strip() if art.lower() == "bearer" and wert.strip() else None

        def _adresse(self) -> str:
            """Adresse, unter der die App den Pi erreicht: app.adresse oder die, über die diese Seite kam."""
            eigene = str(app.cfg.get("app", {}).get("adresse") or "").strip().rstrip("/")
            if eigene:
                return eigene
            return f"http://{self.connection.getsockname()[0]}:{self.server.server_address[1]}"

        def _angemeldet(self) -> bool:
            if app.gueltig(self._token()):
                return True
            self._json(401, {"fehler": "anmelden", "passwort_gesetzt": app.passwort_datei.exists()})
            return False

        # ---------------------------------------------------- GET

        def do_GET(self):
            self._letzte_aktion = ""
            url = urlparse(self.path)
            if url.path in ("/", "/index.html"):
                return self._senden(200, SEITE.read_bytes(), "text/html; charset=utf-8", {"Content-Security-Policy": CSP})
            if url.path == "/favicon.ico":
                return self._senden(204, b"", "image/x-icon")
            if not url.path.startswith("/api/"):
                return self._json(404, {"fehler": "nicht gefunden"})
            if url.path.startswith("/api/app/"):
                return self._app_get(url.path, parse_qs(url.query))
            if not self._angemeldet():
                return
            q = parse_qs(url.query)
            p = url.path
            if p == "/api/geraete":
                return self._json(200, {"geraete": app.geraete.liste()})
            if p == "/api/schnellzugriff":
                return self._json(200, app.schnellzugriff())
            if p == "/api/schnellzugriff/geraete":
                return self._json(*app.steuerung_anfrage("/geraete", timeout=15))
            if p == "/api/status":
                return self._json(200, {"system": app.system.status(), "assistent": app._steuerung("/zustand"),
                                        "name": app.cfg["assistent"]["name"]})
            if p == "/api/assistent":
                return self._json(200, app._steuerung("/zustand"))
            if p == "/api/logs":
                return self._json(200, {"text": app.system.logs(int(q.get("zeilen", ["300"])[0]))})
            if p == "/api/logs/live":
                return self._logs_live()
            if p == "/api/config":
                return self._json(200, app.config_lesen())
            if p == "/api/env":
                return self._json(200, {"schluessel": app.env_liste()})
            if p == "/api/wlan":
                return self._json(200, app.netz.zustand())
            if p == "/api/wlan/netze":
                return self._json(200, {"netze": app.netz.netze()})
            if p == "/api/bt":
                verf = app.bt.verfuegbar()
                geraete = app.bt.geraete() if verf else []
                if verf and app.audioweg is not None:
                    rollen = {g["mac"]: g["rolle"] for g in app.audioweg.bt_geraete()}
                    for g in geraete:
                        g["rolle"] = rollen.get(g["mac"], "")
                return self._json(200, {"verfuegbar": verf, "geraete": geraete,
                                        "kopplung_s": app.bt.restzeit_s(), "name": app.bt.name,
                                        "empfaenger": bool(app.cfg.get("bluetooth", {}).get("empfaenger"))})
            if p == "/api/ausgabe":
                if app.audioweg is None:
                    return self._json(200, {"pipewire": False})
                return self._json(200, dict(app.audioweg.uebersicht(), pipewire=True))
            if p == "/api/systemprompt":
                return self._json(200, app.systemprompt())
            if p == "/api/systemprompt/vorlage":
                return self._json(200, app.systemprompt_vorlage())
            if p == "/api/werkzeuge":
                return self._json(200, app.werkzeuge())
            if p == "/api/modelle":
                return self._json(200, {"wakeword": app.modelle.wakewords(), "stimme": app.modelle.stimmen(),
                                        "laden": app.modelle.fortschritt()})
            if p == "/api/sprachmodell":
                return self._json(200, app.modelle.sprachmodell(q.get("gehirn", [""])[0], q.get("url", [""])[0]))
            if p == "/api/spracherkennung":
                return self._json(200, app.modelle.spracherkennung())
            if p == "/api/regler":
                return self._json(200, app.modelle.regler())
            if p == "/api/musik":
                return self._json(200, app.musik_einstellungen())
            if p == "/api/musik/suche":
                suche = quote(q.get("q", [""])[0].strip()[:100])
                return self._json(*app.steuerung_anfrage(f"/musik/suche?q={suche}", timeout=10))
            if p == "/api/modelle/fortschritt":
                return self._json(200, app.modelle.fortschritt())
            if p == "/api/modelle/probe":
                self._aktion(f"Probe hören: {q.get('stimme', [''])[0]} {q.get('url', [''])[0]}".strip())
                wav, fehler = app.modelle.probe(q.get("stimme", [""])[0], q.get("text", [""])[0], q.get("url", [""])[0])
                if wav is None:
                    return self._json(400, {"fehler": fehler or "Probe ging nicht"})
                return self._senden(200, wav, "audio/wav")
            self._json(404, {"fehler": "nicht gefunden"})

        # ---------------------------------------------------- Handy-App (/api/app/…, Zugangsschlüssel statt Cookie)

        def _app_geraet(self) -> dict | None:
            geraet = app.geraete.pruefen(self._bearer())
            if geraet is None:
                self._json(401, {"fehler": "nicht gekoppelt"})
            return geraet

        def _app_get(self, p: str, q: dict):
            if self._app_geraet() is None:
                return
            if p == "/api/app/status":
                pfad = "/appstatus"
                # geprüft wird im Assistenten (nur Lichter/Schalter); hier nur sauber weiterreichen
                geraete = q.get("geraete", [""])[0].strip()
                if geraete:
                    pfad += "?geraete=" + quote(geraete[:600], safe=",")
                code, z = app.steuerung_anfrage(pfad, timeout=5)
                assistent = {k: z.get(k) for k in ("zustand", "spricht", "letzte_frage", "letzte_antwort", "letzte_zeit",
                                                     "lautstaerke", "ausgabe", "timer", "strom_kw",
                                                     "geraete")} if code == 200 else None
                return self._json(200, {"name": app.cfg.get("assistent", {}).get("name", "Assistent"),
                                        "assistent": assistent})
            if p == "/api/app/befehle":
                return self._json(200, {"befehle": app.app_befehle()})
            if p == "/api/app/einkauf":
                return self._json(*app.steuerung_anfrage("/einkauf"))
            if p == "/api/app/geraete":
                return self._json(*app.steuerung_anfrage("/geraete", timeout=15))
            if p == "/api/app/musik":
                return self._json(*app.steuerung_anfrage("/musik", timeout=5))
            if p == "/api/app/musik/suche":
                suche = quote(q.get("q", [""])[0].strip()[:100])
                return self._json(*app.steuerung_anfrage(f"/musik/suche?q={suche}", timeout=10))
            if p == "/api/app/logs":   # Fehlersuche von unterwegs: dasselbe Log wie System → Logs
                suche = q.get("suche", [""])[0].strip()[:200]
                try:
                    zeilen = int(q.get("zeilen", ["300"])[0])
                except ValueError:
                    return self._json(400, {"fehler": "zeilen muss eine Zahl sein"})
                return self._json(200, {"text": log_filtern(app.system.logs(zeilen), suche)})
            if p == "/api/app/logs/live":
                return self._logs_live(q.get("suche", [""])[0].strip()[:200])
            if p == "/api/app/sprachmodell":   # Modelle des eingestellten Anbieters; Anbieter und Server bleiben
                return self._json(200, app.modelle.sprachmodell())
            self._json(404, {"fehler": "nicht gefunden"})

        def _app_post(self, p: str):
            if p == "/api/app/koppeln":
                d = self._json_koerper(2000)
                if d is None:
                    return
                ergebnis = app.geraete.koppeln(str(d.get("code", "")), str(d.get("name", "")))
                if ergebnis is None:
                    time.sleep(1)
                    return self._json(401, {"fehler": "Code falsch oder abgelaufen – im Webinterface neu erzeugen"})
                return self._json(200, {"token": ergebnis["token"],
                                        "name": app.cfg.get("assistent", {}).get("name", "Assistent")})
            geraet = self._app_geraet()
            if geraet is None:
                return
            if p == "/api/app/hoeren":
                roh = self._koerper(MAX_AUDIO)
                if roh is None:
                    return
                return self._json(*app.steuerung_anfrage("/hoeren", roh=roh, art="audio/wav", timeout=60))
            d = self._json_koerper(MAX_ANHANG_KOERPER if p == "/api/app/fragen" else 20_000)
            if d is None:
                return
            if p == "/api/app/einkauf":
                return self._json(*app.steuerung_anfrage("/einkauf", {"hinzufuegen": d.get("hinzufuegen") or [],
                                                                      "entfernen": d.get("entfernen") or [],
                                                                      "loeschen": d.get("loeschen") or []}))
            if p == "/api/app/fragen":
                return self._app_fragen(str(d.get("text", "")), bool(d.get("laut")), bool(d.get("kachel")),
                                        d.get("handy_timer") if isinstance(d.get("handy_timer"), list) else None,
                                        d.get("anhaenge") if isinstance(d.get("anhaenge"), list) else None)
            if p == "/api/app/schalten":
                return self._json(*app.steuerung_anfrage("/schalten", {"entity": str(d.get("entity", ""))[:120]}, timeout=15))
            if p == "/api/app/sprechen" and d.get("strom"):
                return self._app_sprechen_strom(str(d.get("text", ""))[:600])
            if p == "/api/app/sprechen":         # App bis 0.3: ganzer Satz als WAV
                code, art, roh = app.steuerung_roh("/sprechen", {"text": str(d.get("text", ""))[:600]})
                return self._senden(code, roh, art)
            if p == "/api/app/vergessen":
                return self._json(*app.steuerung_anfrage("/vergessen", {}))
            if p == "/api/app/musik":
                return self._json(*app.steuerung_anfrage("/musik", musik_befehl(d), timeout=15))
            if p == "/api/app/sprachmodell":
                # Nur das Modell – Anbieter und Serveradresse ändert allein das Webinterface
                gehirn = app.modelle.aktives_gehirn()
                self._aktion(f"App {geraet.get('name', '')!r}: KI-Modell ({gehirn}) → {d.get('modell', '')!r}")
                e = app.modelle.sprachmodell_anwenden(gehirn, str(d.get("modell", "")))
                return self._json(400 if "fehler" in e else 200, e)
            self._json(404, {"fehler": "nicht gefunden"})

        def _app_fragen(self, text: str, laut: bool, kachel: bool = False, handy_timer: list | None = None,
                        anhaenge: list | None = None):
            """Antwortstücke des Assistenten unverändert als Server-Sent Events durchreichen."""
            port = int(app.cfg.get("steuerung", {}).get("port", 8766))
            daten = {"text": text, "laut": laut, "kachel": kachel}
            if handy_timer is not None:      # Timer der App: die KI stellt/löscht dann Timer auf dem Handy
                daten["handy_timer"] = handy_timer[:20]
            if anhaenge:                     # Dateien der App; der Assistent liest und prüft sie (anhaenge.py)
                daten["anhaenge"] = anhaenge[:MAX_ANHAENGE]
            req = urllib.request.Request(f"http://127.0.0.1:{port}/fragen",
                                         data=json.dumps(daten).encode(),
                                         headers={"Content-Type": "application/json"})
            try:
                antwort = urllib.request.urlopen(req, timeout=FRAGE_TIMEOUT_S)
            except HTTPError as e:
                try:
                    return self._json(e.code, json.loads(e.read()))
                except ValueError:
                    return self._json(e.code, {"fehler": f"Fehler {e.code}"})
            except Exception as e:  # noqa: BLE001
                return self._json(503, {"fehler": f"Assistent nicht erreichbar ({e.__class__.__name__})"})
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            with antwort:   # Schließen trennt auch zum Assistenten – der bricht dann die Antwort ab
                try:
                    for zeile in antwort:
                        self.wfile.write(zeile)
                        if zeile == b"\n":
                            self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    log.debug("App hat die Verbindung getrennt")
                except TimeoutError:
                    log.warning("Assistent hat %d s lang nichts geschickt – Antwort an die App abgebrochen",
                                FRAGE_TIMEOUT_S)

        def _app_sprechen_strom(self, text: str):
            """Ton des Assistenten sofort Stück für Stück durchreichen (PCM, „chunked“)."""
            port = int(app.cfg.get("steuerung", {}).get("port", 8766))
            req = urllib.request.Request(f"http://127.0.0.1:{port}/sprechen",
                                         data=json.dumps({"text": text, "strom": True}).encode(),
                                         headers={"Content-Type": "application/json"})
            try:
                antwort = urllib.request.urlopen(req, timeout=60)
            except HTTPError as e:
                return self._senden(e.code, e.read(), "application/json; charset=utf-8")
            except Exception as e:  # noqa: BLE001
                return self._json(503, {"fehler": f"Assistent nicht erreichbar ({e.__class__.__name__})"})
            self.send_response(200)
            self.send_header("Content-Type", antwort.headers.get("Content-Type", "audio/pcm"))
            self.send_header("X-Sample-Rate", antwort.headers.get("X-Sample-Rate", ""))
            self.send_header("Transfer-Encoding", "chunked")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            with antwort:   # Schließen trennt auch zum Assistenten – der hört dann auf zu rechnen
                try:
                    while stueck := antwort.read1(65536):      # read() würde auf volle 64 KB warten
                        self.wfile.write(b"%x\r\n%s\r\n" % (len(stueck), stueck))
                        self.wfile.flush()
                    self.wfile.write(b"0\r\n\r\n")
                except (HTTPException, OSError) as e:          # Ende fehlt: Verbindung zu, die App holt den Satz neu
                    self.close_connection = True
                    log.debug("Vorlesen für die App abgebrochen: %r", e)

        def _logs_live(self, suche: str = ""):
            proc = app.system.logs_folgen()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            try:
                for zeile in proc.stdout:
                    if rauschen(zeile) or (suche and suche.lower() not in zeile.lower()):
                        continue
                    self.wfile.write(("data: " + zeit_entdoppeln(zeile.rstrip("\n")) + "\n\n").encode())
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
            finally:
                proc.kill()

        # ---------------------------------------------------- POST

        def do_POST(self):
            self._letzte_aktion = ""
            p = urlparse(self.path).path
            # Schutz gegen fremde Seiten (CSRF): nur unser eigenes JavaScript setzt diesen Header
            if self.headers.get("X-Assistent") != "1":
                return self._json(403, {"fehler": "verboten"})
            if p.startswith("/api/app/"):
                return self._app_post(p)
            if p == "/api/anmelden":
                d = self._json_koerper(2000)
                if d is None:
                    return
                token = app.anmelden(str(d.get("passwort", "")))
                log.info("%s: Anmeldung %s", self._wer(), "erfolgreich" if token else "fehlgeschlagen")
                if not token:
                    return self._json(401, {"fehler": "Passwort falsch" if app.passwort_datei.exists()
                                            else "Noch kein Passwort gesetzt – siehe Anleitung"})
                return self._json(200, {"ok": True}, {"Set-Cookie": f"sitzung={token}; HttpOnly; SameSite=Strict; "
                                                                    f"Path=/; Max-Age={SITZUNG_S}"})
            if not self._angemeldet():
                return
            if p == "/api/abmelden":
                self._aktion(aktion_beschreiben(p, {}))
                app.sitzungen.pop(self._token() or "", None)
                return self._json(200, {"ok": True}, {"Set-Cookie": "sitzung=; Max-Age=0; Path=/"})
            if p == "/api/kopplung":
                self._aktion(aktion_beschreiben(p, {}))
                k = app.geraete.kopplung_starten()
                adresse = self._adresse()
                inhalt = f"wohnzimmer://koppeln?u={quote(adresse, safe='')}&c={k['code']}"
                return self._json(200, dict(k, adresse=adresse, inhalt=inhalt, qr_svg=qr.svg(inhalt)))
            if p == "/api/update":
                self._aktion(f"Update einspielen ({int(self.headers.get('Content-Length') or 0) // 1024} KB)")
                return self._update()
            if p == "/api/modelle/hochladen":
                name = parse_qs(urlparse(self.path).query).get("name", [""])[0]
                self._aktion(f"Wake-Word-Modell hochladen: {name}")
                roh = self._koerper(50_000_000)
                if roh is None:
                    return
                e = app.modelle.wakeword_hochladen(name, roh)
                return self._json(400 if "fehler" in e else 200, e)
            d = self._json_koerper(MAX_ANHANG_KOERPER if p == "/api/fragen" else 300_000)   # mit Anhängen deutlich größer
            if d is None:
                return
            self._aktion(aktion_beschreiben(p, d))
            if p == "/api/config":
                return self._json(200, app.config_speichern(str(d.get("text", ""))))
            if p == "/api/systemprompt":
                e = app.systemprompt_speichern(str(d.get("text", "")), bool(d.get("standard")),
                                               klein=bool(d.get("klein")))
                return self._json(400 if "fehler" in e else 200, e)
            if p == "/api/env":
                name, wert = str(d.get("name", "")), str(d.get("wert", ""))
                if not ENV_NAME.match(name) or "\n" in wert or "\r" in wert or len(wert) > 500:
                    return self._json(400, {"fehler": "Ungültiger Name oder Wert"})
                env_setzen(app.basis / ".env", name, wert.strip())
                if env_lesen(app.basis / ".env").get(name, "") != wert.strip().strip('"').strip("'"):   # nachlesen
                    return self._json(500, {"fehler": f"{name} steht nach dem Speichern nicht in der .env"})
                return self._json(200, {"ok": True, "hinweis": ("Gespeichert." if wert.strip() else f"{name} entfernt.")
                                        + " Wirksam nach Neustart des Assistenten."})
            if p == "/api/fragen":   # Unterhaltung in der Übersicht – derselbe Verlauf wie in der Handy-App
                return self._app_fragen(str(d.get("text", "")), bool(d.get("laut")),
                                        anhaenge=d.get("anhaenge") if isinstance(d.get("anhaenge"), list) else None)
            if p == "/api/vergessen":
                return self._json(*app.steuerung_anfrage("/vergessen", {}))
            if p == "/api/dienst":
                rc, aus = app.system.dienst(str(d.get("aktion", "")))
                return self._json(200 if rc == 0 else 500, {"ok": rc == 0, "ausgabe": aus.strip()[:500]})
            if p == "/api/system/neustart":
                rc, aus = app.system.neustarten()
                return self._json(200 if rc == 0 else 500, {"ok": rc == 0, "ausgabe": aus.strip()[:500]})
            if p == "/api/sagen":
                return self._json(200, app._steuerung("/sagen", {"text": str(d.get("text", ""))[:500]}))
            if p == "/api/wlan":
                return self._json(200, app.netz.verbinden_starten(str(d.get("ssid", "")), str(d.get("passwort", ""))))
            if p == "/api/wlan/hotspot":
                rc, aus = app.netz.hotspot_starten() if d.get("an") else app.netz.hotspot_stoppen()
                return self._json(200 if rc == 0 else 500, {"ok": rc == 0, "ausgabe": aus.strip()[:300]})
            if p == "/api/ausgabe":
                if app.audioweg is None:
                    return self._json(400, {"fehler": "Ausgabe wählen geht nur mit PipeWire (pipewire_einrichten.sh)."})
                if d.get("aktion") == "suchen":
                    return self._json(200, {"gefunden": app.audioweg.boxen_suchen()})
                if d.get("aktion") == "koppeln":
                    return self._json(200, app.audioweg.box_koppeln(str(d.get("mac", ""))))
                if d.get("mac"):
                    return self._json(200, app.audioweg.waehlen(mac=str(d["mac"])))
                return self._json(200, app.audioweg.waehlen(name=str(d.get("name", ""))))
            if p == "/api/modelle":
                aktion, art, wid = str(d.get("aktion", "")), str(d.get("art", "")), str(d.get("id", ""))
                schwelle = d.get("schwelle")
                try:
                    schwelle = None if schwelle in (None, "") else float(schwelle)
                except (TypeError, ValueError):
                    return self._json(400, {"fehler": "Schwelle muss eine Zahl sein"})
                neustart = d.get("neustart") is not False
                if aktion == "laden":
                    e = app.modelle.laden_starten(art, wid, anwenden=bool(d.get("anwenden")), schwelle=schwelle,
                                                  url=str(d.get("url", "") or ""), neustart=neustart)
                elif aktion == "abbrechen":
                    e = app.modelle.laden_abbrechen()
                elif aktion == "anwenden":
                    e = app.modelle.anwenden(art, wid, schwelle, neustart=neustart)
                else:
                    return self._json(400, {"fehler": "unbekannte Aktion"})
                return self._json(400 if "fehler" in e else 200, e)
            if p == "/api/sprachmodell":
                e = app.modelle.sprachmodell_anwenden(str(d.get("gehirn", "")), str(d.get("modell", "")),
                                                      str(d.get("url", "")), neustart=d.get("neustart") is not False)
                return self._json(400 if "fehler" in e else 200, e)
            if p == "/api/spracherkennung":
                e = app.modelle.spracherkennung_anwenden(str(d.get("anbieter", "")), str(d.get("url", "")),
                                                         neustart=d.get("neustart") is not False)
                return self._json(400 if "fehler" in e else 200, e)
            if p == "/api/schnellzugriff":
                e = app.schnellzugriff_speichern(d)
                return self._json(400 if "fehler" in e else 200, e)
            if p == "/api/regler":
                e = app.modelle.regler_speichern(d.get("werte"))
                return self._json(400 if "fehler" in e else 200, e)
            if p == "/api/musik":
                aktion = str(d.get("aktion", ""))
                if aktion == "verbinden":
                    e = app.musik_verbinden(d)
                elif aktion == "trennen":
                    e = app.musik_trennen()
                elif aktion == "einlesen":
                    code, e = app.steuerung_anfrage("/musik", {"einlesen": True}, timeout=10)
                else:   # Probe aus dem Webinterface: wie in der App
                    code, e = app.steuerung_anfrage("/musik", musik_befehl(d), timeout=15)
                return self._json(400 if "fehler" in e else 200, e)
            if p == "/api/geraete":
                if not app.geraete.entfernen(str(d.get("entfernen", ""))):
                    return self._json(404, {"fehler": "Gerät nicht gefunden"})
                return self._json(200, {"ok": True, "geraete": app.geraete.liste()})
            if p == "/api/bt":
                aktion, mac = str(d.get("aktion", "")), str(d.get("mac", "") or "")
                if aktion == "kopplung":
                    return self._json(200, app.bt.kopplung_starten())
                if aktion == "kopplung_beenden":
                    return self._json(200, app.bt.kopplung_beenden())
                if aktion == "trennen":
                    return self._json(200, app.bt.trennen(mac or None))
                if aktion == "entfernen":
                    return self._json(200, app.bt.entfernen(mac))
                return self._json(400, {"fehler": "unbekannte Aktion"})
            self._json(404, {"fehler": "nicht gefunden"})

        def _update(self):
            roh = self._koerper(aktualisieren.MAX_GROESSE)
            if roh is None:
                return
            ergebnis = aktualisieren.einspielen(roh, app.basis, app.run)
            if "fehler" in ergebnis:
                return self._json(400, ergebnis)
            app.system.dienst("restart")
            ergebnis["hinweis"] = "Update eingespielt, Assistent startet neu. Diese Seite lädt in ein paar Sekunden neu."
            self._json(200, ergebnis)
            # Das Webinterface selbst auch neu starten (systemd startet es wieder)
            threading.Timer(1.5, lambda: os._exit(0)).start()

    return Handler


def starten(cfg: dict, host: str = "0.0.0.0"):
    app = App(cfg)
    port = int(cfg.get("web", {}).get("port", 8080))
    from ..steuerung import RuhigerServer

    server = RuhigerServer((host, port), handler_fuer(app))
    threading.Thread(target=app.netz.wachhund, daemon=True, name="wlan-wachhund").start()
    log.info("Webinterface auf http://%s:%d", host, port)
    if not app.passwort_datei.exists():
        log.warning("Noch kein Passwort: .venv/bin/python -m assistent.web --passwort")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass

