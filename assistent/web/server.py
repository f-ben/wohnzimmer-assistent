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
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from ..config import BASIS, yaml_laden
from . import aktualisieren
from .modelle import Modelle
from .netz import Netz
from .system import System, ausfuehren

log = logging.getLogger(__name__)

SEITE = Path(__file__).with_name("seite.html")
SITZUNG_S = 7 * 24 * 3600
ENV_BEKANNT = ["ANTHROPIC_API_KEY", "LOKAL_API_KEY", "GROQ_API_KEY", "OPENAI_API_KEY", "HA_TOKEN"]
ENV_NAME = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")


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
    def __init__(self, cfg: dict, basis: Path = BASIS, run=ausfuehren, bt=None, audioweg=None, modelle=None):
        self.cfg = cfg
        self.basis = Path(basis)
        self.run = run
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
                                          lambda: self.system.dienst("restart"))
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
            return {"fehler": f"Die Einstellungen lassen sich nicht laden: {e}"}
        ziel = self.basis / "config.yaml"
        if ziel.exists():
            (self.basis / "config.yaml.vorher").write_text(ziel.read_text(encoding="utf-8"), encoding="utf-8")
        tmp.replace(ziel)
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


# ---------------------------------------------------------------- HTTP

def handler_fuer(app: App):
    class Handler(BaseHTTPRequestHandler):
        server_version = "Assistent"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            log.debug("%s %s", self.address_string(), fmt % args)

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

        def _angemeldet(self) -> bool:
            if app.gueltig(self._token()):
                return True
            self._json(401, {"fehler": "anmelden", "passwort_gesetzt": app.passwort_datei.exists()})
            return False

        # ---------------------------------------------------- GET

        def do_GET(self):
            url = urlparse(self.path)
            if url.path in ("/", "/index.html"):
                return self._senden(200, SEITE.read_bytes(), "text/html; charset=utf-8",
                                    {"Content-Security-Policy": "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                                     "style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:"})
            if url.path == "/favicon.ico":
                return self._senden(204, b"", "image/x-icon")
            if not url.path.startswith("/api/"):
                return self._json(404, {"fehler": "nicht gefunden"})
            if not self._angemeldet():
                return
            q = parse_qs(url.query)
            p = url.path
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
            if p == "/api/modelle":
                return self._json(200, {"wakeword": app.modelle.wakewords(), "stimme": app.modelle.stimmen(),
                                        "laden": app.modelle.fortschritt()})
            if p == "/api/modelle/fortschritt":
                return self._json(200, app.modelle.fortschritt())
            if p == "/api/modelle/probe":
                wav, fehler = app.modelle.probe(q.get("stimme", [""])[0], q.get("text", [""])[0])
                if wav is None:
                    return self._json(400, {"fehler": fehler or "Probe ging nicht"})
                return self._senden(200, wav, "audio/wav")
            self._json(404, {"fehler": "nicht gefunden"})

        def _logs_live(self):
            proc = app.system.logs_folgen()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            try:
                for zeile in proc.stdout:
                    self.wfile.write(("data: " + zeile.rstrip("\n") + "\n\n").encode())
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                proc.kill()

        # ---------------------------------------------------- POST

        def do_POST(self):
            p = urlparse(self.path).path
            # Schutz gegen fremde Seiten (CSRF): nur unser eigenes JavaScript setzt diesen Header
            if self.headers.get("X-Assistent") != "1":
                return self._json(403, {"fehler": "verboten"})
            if p == "/api/anmelden":
                d = self._json_koerper(2000)
                if d is None:
                    return
                token = app.anmelden(str(d.get("passwort", "")))
                if not token:
                    return self._json(401, {"fehler": "Passwort falsch" if app.passwort_datei.exists()
                                            else "Noch kein Passwort gesetzt – siehe Anleitung"})
                return self._json(200, {"ok": True}, {"Set-Cookie": f"sitzung={token}; HttpOnly; SameSite=Strict; "
                                                                    f"Path=/; Max-Age={SITZUNG_S}"})
            if not self._angemeldet():
                return
            if p == "/api/abmelden":
                app.sitzungen.pop(self._token() or "", None)
                return self._json(200, {"ok": True}, {"Set-Cookie": "sitzung=; Max-Age=0; Path=/"})
            if p == "/api/update":
                return self._update()
            if p == "/api/modelle/hochladen":
                roh = self._koerper(50_000_000)
                if roh is None:
                    return
                name = parse_qs(urlparse(self.path).query).get("name", [""])[0]
                e = app.modelle.wakeword_hochladen(name, roh)
                return self._json(400 if "fehler" in e else 200, e)
            d = self._json_koerper()
            if d is None:
                return
            if p == "/api/config":
                return self._json(200, app.config_speichern(str(d.get("text", ""))))
            if p == "/api/env":
                name, wert = str(d.get("name", "")), str(d.get("wert", ""))
                if not ENV_NAME.match(name) or "\n" in wert or len(wert) > 500:
                    return self._json(400, {"fehler": "Ungültiger Name oder Wert"})
                env_setzen(app.basis / ".env", name, wert)
                return self._json(200, {"ok": True, "hinweis": "Gespeichert. Wirksam nach Neustart des Assistenten."})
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
                if aktion == "laden":
                    e = app.modelle.laden_starten(art, wid, anwenden=bool(d.get("anwenden")), schwelle=schwelle)
                elif aktion == "abbrechen":
                    e = app.modelle.laden_abbrechen()
                elif aktion == "anwenden":
                    e = app.modelle.anwenden(art, wid, schwelle)
                else:
                    return self._json(400, {"fehler": "unbekannte Aktion"})
                return self._json(400 if "fehler" in e else 200, e)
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

