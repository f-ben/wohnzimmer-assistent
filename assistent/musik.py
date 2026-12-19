"""Musik vom NAS abspielen: mpv als eigener Prozess, gesteuert über seinen JSON-IPC-Socket.

mpv spielt über PipeWire auf derselben Ausgabe wie der Assistent (USB oder Bluetooth-Box). Die Abspielliste kommt
aus der Bibliothek (bibliothek.py); hier wird sie als .m3u an mpv gegeben. Sobald der Assistent zuhört oder spricht,
pausiert die Musik (oder wird leiser) und läuft danach weiter. Gestoppt wird mpv ganz beendet, damit es keinen RAM
belegt; „weiter“ startet es an derselben Stelle wieder.
"""
from __future__ import annotations

import json
import logging
import os
import random
import socket
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger(__name__)

AKTIONEN = ("pause", "weiter", "stopp", "naechstes", "vorheriges", "nochmal", "lauter", "leiser", "lautstaerke",
            "mischen", "info")
# So beginnen die Antworten von steuern(), wenn es geklappt hat und ein Bestätigungston reicht
ERLEDIGT = ("Musik pausiert.", "Musik gestoppt.", "Musik läuft weiter.", "Weiter mit ", "Nächster Titel: ",
            "Noch einmal", "Musik auf ", "Die nächsten Titel sind gemischt.")
LEERLAUF_BEENDEN_S = 300      # mpv beenden, wenn so lange nichts mehr zu spielen ist
AUSGABE_PRUEFEN_S = 2.0       # so lange nach dem Start prüfen, ob mpv eine Audioausgabe geöffnet hat


def mpv_lautstaerke(prozent: float) -> float:
    """Unsere Prozent → mpv-Lautstärke, mit derselben Kurve wie die Stimme (audio.Lautsprecher: Pegel = p^1,6).

    mpv rechnet kubisch (Pegel = v^3): 40 % hieß dort nur 6 % Pegel (−24 dB), die Musik lief damit fast 20 dB
    leiser als die Stimme und war über die Box kaum zu hören.
    """
    p = max(0.0, min(100.0, float(prozent))) / 100.0
    return round(100.0 * p ** (1.6 / 3.0), 1)


class MpvFehler(Exception):
    pass


def _unix_verbinden(pfad: str, timeout: float):
    s = socket.socket(getattr(socket, "AF_UNIX"))
    s.settimeout(timeout)
    s.connect(pfad)
    return s


class Mpv:
    """Ein mpv-Prozess mit IPC-Socket. Für Tests lassen sich Start (oeffnen) und Socket (verbinden) ersetzen."""

    def __init__(self, sock_pfad: str | Path, optionen: list[str] | None = None,
                 oeffnen: Callable = subprocess.Popen, verbinden: Callable = _unix_verbinden,
                 schlafen: Callable[[float], None] = time.sleep, log_pfad: str | Path | None = None):
        self.sock_pfad = str(sock_pfad)
        self.log_pfad = str(log_pfad) if log_pfad else None
        self.optionen = list(optionen or [])
        self._oeffnen = oeffnen
        self._verbinden = verbinden
        self._schlafen = schlafen
        self._proz = None
        self._sock = None
        self._puffer = b""
        self._id = 0
        self._lock = threading.Lock()

    def laeuft(self) -> bool:
        return self._proz is not None and self._proz.poll() is None and self._sock is not None

    def starten(self, lautstaerke: float):
        """lautstaerke: schon als mpv-Wert (mpv_lautstaerke)."""
        if self.laeuft():
            return
        self.beenden()
        for alt in (self.sock_pfad, self.log_pfad):
            try:
                if alt:
                    os.unlink(alt)      # Log je Start neu: es zeigt immer den laufenden mpv
            except OSError:
                pass
        befehl = ["mpv", "--idle=yes", "--no-video", "--no-terminal", "--no-config",
                  f"--input-ipc-server={self.sock_pfad}", f"--volume={float(lautstaerke):g}", "--volume-max=100",
                  "--ao=pipewire,pulse,alsa", "--gapless-audio=weak",
                  # wenig RAM: nur ein paar MB vorauslesen (Standard wären bis zu 150 MB)
                  "--cache=no", "--demuxer-max-bytes=4MiB", "--demuxer-max-back-bytes=1MiB",
                  *([f"--log-file={self.log_pfad}"] if self.log_pfad else []), *self.optionen]
        try:
            self._proz = self._oeffnen(befehl, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL)
        except FileNotFoundError:
            raise MpvFehler("mpv ist nicht installiert (auf dem Pi: bash musik_einrichten.sh)") from None
        letzter = None
        for _ in range(50):                      # bis zu 5 s auf den Socket warten
            if self._proz.poll() is not None:
                break
            try:
                self._sock = self._verbinden(self.sock_pfad, 3.0)
                self._puffer = b""
                log.info("mpv gestartet (PID %s)", getattr(self._proz, "pid", "?"))
                return
            except OSError as e:
                letzter = e
                self._schlafen(0.1)
        self.beenden()
        raise MpvFehler(f"mpv startet nicht ({letzter or 'Prozess beendet'})")

    def befehl(self, *argumente) -> Any:
        """Schickt einen Befehl und wartet auf die Antwort; Ereignisse dazwischen werden übergangen."""
        with self._lock:
            if self._sock is None:
                raise MpvFehler("mpv läuft nicht")
            self._id += 1
            nummer = self._id
            try:
                self._sock.sendall(json.dumps({"command": list(argumente), "request_id": nummer}).encode() + b"\n")
                while True:
                    while b"\n" not in self._puffer:
                        stueck = self._sock.recv(65536)
                        if not stueck:
                            raise MpvFehler("Verbindung zu mpv getrennt")
                        self._puffer += stueck
                    zeile, self._puffer = self._puffer.split(b"\n", 1)
                    try:
                        antwort = json.loads(zeile)
                    except ValueError:
                        continue
                    if antwort.get("request_id") != nummer:
                        continue          # Ereignis oder alte Antwort
                    if antwort.get("error") != "success":
                        raise MpvFehler(f"{argumente[0]}: {antwort.get('error')}")
                    return antwort.get("data")
            except OSError as e:
                self._sock_schliessen()
                raise MpvFehler(f"mpv antwortet nicht ({e})") from None

    def lesen(self, name: str, standard=None):
        try:
            return self.befehl("get_property", name)
        except MpvFehler:
            return standard

    def setzen(self, name: str, wert):
        return self.befehl("set_property", name, wert)

    def _sock_schliessen(self):
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
        self._sock = None

    def beenden(self):
        if self._sock is not None and self._proz is not None and self._proz.poll() is None:
            try:
                self.befehl("quit")
            except MpvFehler:
                pass
        self._sock_schliessen()
        if self._proz is not None:
            try:
                self._proz.wait(timeout=3)
            except Exception:  # noqa: BLE001
                self._proz.kill()
        self._proz = None


def _titel_text(e: dict | None) -> str:
    if not e:
        return ""
    titel = e.get("titel") or Path(e.get("pfad", "")).stem
    return f"{titel} von {e['kuenstler']}" if e.get("kuenstler") else titel


class Musik:
    def __init__(self, cfg: dict, bibliothek=None, mpv: Mpv | None = None, zufall: random.Random | None = None,
                 zeit: Callable[[], float] = time.monotonic, beobachten: bool = True):
        self.cfg = cfg
        self.m = cfg.get("musik") or {}
        daten = Path(cfg.get("daten_ordner", "daten"))
        self.ordner = Path(self.m.get("ordner") or "/mnt/musik")
        if bibliothek is None:
            from .bibliothek import Bibliothek

            bibliothek = Bibliothek(self.ordner, daten / "musik.db")
        self.bibliothek = bibliothek
        self.mpv = mpv or Mpv(daten / "mpv.sock", [str(o) for o in self.m.get("mpv_optionen") or []],
                              log_pfad=daten / "mpv.log")
        self._log_pfad = daten / "mpv.log"
        self._pruefen_nach = AUSGABE_PRUEFEN_S if beobachten else None
        self._zufall = zufall or random.Random()
        self._zeit = zeit
        self._datei = daten / "musik.json"
        self._liste_datei = daten / "warteschlange.m3u"
        self._lock = threading.RLock()
        self.liste: list[dict] = []
        self.name = ""
        self._pos = 0                      # gemerkte Stelle nach „stopp“
        self._gespraech = False            # Assistent hört zu oder spricht
        self._vom_assistenten = False      # danach weiterspielen
        self._geduckt = False
        self._leer_seit: float | None = None
        gespeichert = self._laden()
        self.lautstaerke = int(gespeichert.get("lautstaerke", self.m.get("lautstaerke", 40)))
        if beobachten:
            threading.Thread(target=self._wachhund, name="musik-wachhund", daemon=True).start()

    # ------------------------------------------------------------ Zustand

    def _laden(self) -> dict:
        try:
            return json.loads(self._datei.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _speichern(self):
        try:
            self._datei.parent.mkdir(parents=True, exist_ok=True)
            self._datei.write_text(json.dumps({"lautstaerke": self.lautstaerke}), encoding="utf-8")
        except OSError as e:
            log.warning("musik.json nicht schreibbar: %s", e)

    def eingerichtet(self) -> bool:
        """Werkzeuge nur anbieten, wenn es überhaupt Musik gibt."""
        return bool(self.m.get("aktiv", True)) and (bool(self.m.get("freigabe")) or self.bibliothek.anzahl() > 0)

    def _position(self) -> int | None:
        pos = self.mpv.lesen("playlist-pos") if self.mpv.laeuft() else None
        return pos if isinstance(pos, int) and pos >= 0 else None

    def aktueller(self) -> dict | None:
        pos = self._position()
        return self.liste[pos] if pos is not None and pos < len(self.liste) else None

    def spielt(self) -> bool:
        """Läuft gerade Musik hörbar (nicht pausiert, nicht am Ende)?"""
        if not self.mpv.laeuft() or self._position() is None:
            return False
        return not self.mpv.lesen("pause", True) and not self.mpv.lesen("idle-active", True)

    def status(self) -> dict:
        with self._lock:
            pos = self._position()
            e = self.liste[pos] if pos is not None and pos < len(self.liste) else None
            zustand = "aus"
            if e is not None:
                zustand = "pause" if self.mpv.lesen("pause", False) or self._vom_assistenten else "spielt"
            elif self.liste and self._pos < len(self.liste):
                zustand = "gestoppt"
            zeit = self.mpv.lesen("time-pos") if e is not None else None
            dauer = self.mpv.lesen("duration") if e is not None else None
            return {
                "zustand": zustand, "name": self.name, "position": pos if pos is not None else self._pos,
                "anzahl": len(self.liste), "lautstaerke": self.lautstaerke,
                "titel": e or (self.liste[self._pos] if zustand == "gestoppt" else None),
                "zeit_s": round(float(zeit), 1) if isinstance(zeit, (int, float)) else None,
                "dauer_s": round(float(dauer), 1) if isinstance(dauer, (int, float)) else None,
                "bibliothek": self.bibliothek.info(),
            }

    def kontext(self) -> str:
        """Für den Systemprompt: läuft Musik? (Dann gelten „lauter“/„leiser“ der Musik.)"""
        try:
            with self._lock:
                e = self.aktueller()
                if e is None:
                    return ""
                pause = self.mpv.lesen("pause", False) and not self._vom_assistenten
                return (f"Musik {'pausiert' if pause else 'läuft'}: {_titel_text(e)}, "
                        f"Musiklautstärke {self.lautstaerke} Prozent.")
        except Exception:  # noqa: BLE001
            return ""

    # ------------------------------------------------------------ Abspielen

    def _starten(self, liste: list[dict], start: int = 0):
        """Abspielliste an mpv geben. Im Gespräch bleibt sie pausiert, bis der Assistent fertig ist."""
        self.mpv.starten(mpv_lautstaerke(self._ziel_lautstaerke()))
        self._liste_datei.parent.mkdir(parents=True, exist_ok=True)
        zeilen = [str(self.ordner / e["pfad"]) for e in liste]
        self._liste_datei.write_text("\n".join(zeilen) + "\n", encoding="utf-8")
        self.mpv.setzen("pause", self._gespraech)
        self.mpv.befehl("loadlist", str(self._liste_datei), "replace")
        if start:
            self.mpv.setzen("playlist-pos", int(start))
        self.liste = liste
        self._pos = start
        self._leer_seit = None
        self._vom_assistenten = self._gespraech
        if self._pruefen_nach is not None:
            t = threading.Timer(self._pruefen_nach, self.ausgabe_pruefen)
            t.daemon = True
            t.start()

    def ausgabe_pruefen(self) -> bool:
        """Kurz nach dem Start: Hat mpv eine Audioausgabe geöffnet? Ins Log, damit „spielt, aber kein Ton“ auffällt."""
        try:
            with self._lock:
                if not self.mpv.laeuft() or self.mpv.lesen("pause", False):
                    return True            # pausiert (Gespräch) oder schon wieder aus: nichts zu prüfen
                ao = self.mpv.lesen("current-ao")
                werte = {n: self.mpv.lesen(n) for n in ("volume", "mute", "time-pos", "path")}
        except Exception as e:  # noqa: BLE001
            log.warning("Musik: mpv antwortet nicht (%s)", e)
            return False
        if not ao:
            log.warning("Musik: mpv hat keine Audioausgabe geöffnet (Datei %s) – Einzelheiten in %s",
                        werte["path"], self._log_pfad)
            return False
        log.info("Musik spielt über %s: mpv-Lautstärke %s (%d %%), stumm %s, Position %s s, %s", ao, werte["volume"],
                 self._ziel_lautstaerke(), werte["mute"], werte["time-pos"], werte["path"])
        return True

    def _ziel_lautstaerke(self) -> int:
        if self._geduckt:
            return int(self.lautstaerke * int(self.m.get("leiser_prozent", 30)) / 100)
        return self.lautstaerke

    def abspielen(self, suche: str = "", art: str = "auto", mischen: bool = False) -> str:
        if not self.ordner.is_dir() and not self.bibliothek.anzahl():
            return "Die Musiksammlung ist nicht erreichbar. Ist das NAS an?"
        if not self.bibliothek.anzahl():
            if self.bibliothek.status.get("laeuft"):
                return "Ich lese die Musiksammlung gerade noch ein. Versuch es gleich nochmal."
            self.bibliothek.im_hintergrund_einlesen()
            return "Ich kenne die Musiksammlung noch nicht und lese sie jetzt ein. Versuch es gleich nochmal."
        ergebnis = self.bibliothek.suchen(suche, art, int(self.m.get("max_titel", 500)), bool(mischen), self._zufall)
        if not ergebnis["titel"]:
            return f"Zu '{suche}' habe ich in der Musiksammlung nichts gefunden."
        with self._lock:
            try:
                self._starten(ergebnis["titel"])
            except Exception as e:  # noqa: BLE001
                log.warning("Abspielen fehlgeschlagen: %s", e)
                return f"Abspielen geht gerade nicht: {e}"
            self.name = ergebnis["name"]
        n = len(ergebnis["titel"])
        was = {"album": "das Album", "kuenstler": "Musik von", "titel": "", "liste": "die Liste",
               "alles": "Zufallsmusik aus der ganzen Sammlung", "ordner": ""}.get(ergebnis["art"], "")
        name = "" if ergebnis["art"] == "alles" else ergebnis["name"]
        log.info("Musik: %s (%s, %d Titel)", ergebnis["name"], ergebnis["art"], n)
        return f"Spiele {' '.join(t for t in (was, name) if t)} ({n} Titel)."

    def eintraege_abspielen(self, eintraege: list[dict], start: int = 0, name: str = "") -> dict:
        """Für die App: eine fertige Liste (z. B. aus durchsuchen) ab einem Titel spielen."""
        eintraege = [e for e in eintraege if isinstance(e, dict) and e.get("pfad")]
        if not eintraege:
            return {"fehler": "Keine Titel"}
        with self._lock:
            self._starten(eintraege, max(0, min(int(start), len(eintraege) - 1)))
            self.name = name or _titel_text(eintraege[0])
        return self.status()

    def steuern(self, aktion: str, wert: int | None = None) -> str:
        aktion = (aktion or "").lower().strip()
        with self._lock:
            try:
                return self._steuern(aktion, wert)
            except Exception as e:  # noqa: BLE001
                log.warning("Musik %s fehlgeschlagen: %s", aktion, e)
                return f"Das ging gerade nicht: {e}"

    def _steuern(self, aktion: str, wert) -> str:
        if aktion in ("lauter", "leiser", "lautstaerke"):
            schritt = int(self.m.get("schritt", 10))
            if aktion == "lautstaerke":
                if wert is None:
                    return f"Die Musik steht auf {self.lautstaerke} Prozent."
                neu = int(wert)
            else:
                neu = self.lautstaerke + (1 if aktion == "lauter" else -1) * int(wert or schritt)
            self.lautstaerke = max(0, min(100, neu))
            self._speichern()
            if self.mpv.laeuft():
                self.mpv.setzen("volume", mpv_lautstaerke(self._ziel_lautstaerke()))
            return f"Musik auf {self.lautstaerke} Prozent."
        if aktion == "info":
            e = self.aktueller()
            if e is None:
                return "Es läuft gerade keine Musik."
            pause = self.mpv.lesen("pause", False) and not self._vom_assistenten
            album = f" aus dem Album {e['album']}" if e.get("album") else ""
            return f"{'Pausiert' if pause else 'Gerade läuft'}: {_titel_text(e)}{album}."

        laeuft = self.mpv.laeuft() and self._position() is not None
        if aktion == "pause":
            if not laeuft:
                return "Es läuft gerade keine Musik."
            self.mpv.setzen("pause", True)
            self._vom_assistenten = False
            return "Musik pausiert."
        if aktion == "stopp":
            if laeuft:
                self._pos = self._position() or 0
            self.mpv.beenden()
            self._vom_assistenten = False
            return "Musik gestoppt."
        if aktion == "weiter":
            if not laeuft:
                if not self.liste:
                    return "Es gibt nichts zum Fortsetzen. Sag mir, was ich spielen soll."
                self._starten(self.liste, min(self._pos, len(self.liste) - 1))
                self._abspielen_lassen()
                return f"Weiter mit {_titel_text(self.liste[self._pos])}."
            self._abspielen_lassen()
            return "Musik läuft weiter."
        if not laeuft:
            return "Es läuft gerade keine Musik."
        pos = self._position() or 0
        if aktion == "naechstes":
            if pos + 1 >= len(self.liste):
                return "Das war der letzte Titel."
            self.mpv.befehl("playlist-next", "force")
            self._abspielen_lassen()
            return f"Nächster Titel: {_titel_text(self.liste[pos + 1])}."
        if aktion == "vorheriges":
            if pos == 0:
                self.mpv.befehl("seek", 0, "absolute")
                self._abspielen_lassen()
                return "Das ist der erste Titel, ich fange ihn von vorn an."
            self.mpv.befehl("playlist-prev", "force")
            self._abspielen_lassen()
            return f"Noch einmal: {_titel_text(self.liste[pos - 1])}."
        if aktion == "nochmal":
            self.mpv.befehl("seek", 0, "absolute")
            self._abspielen_lassen()
            return f"Noch einmal von vorn: {_titel_text(self.liste[pos])}."
        if aktion == "mischen":
            rest = self.liste[pos + 1:]
            self._zufall.shuffle(rest)
            neu = self.liste[:pos + 1] + rest
            # nur die kommenden Titel neu ordnen: den laufenden nicht unterbrechen
            for i in range(pos + 1, len(neu)):
                self.mpv.befehl("playlist-remove", pos + 1)
            for e in rest:
                self.mpv.befehl("loadfile", str(self.ordner / e["pfad"]), "append")
            self.liste = neu
            return "Die nächsten Titel sind gemischt."
        return f"Unbekannte Aktion '{aktion}'. Möglich: {', '.join(AKTIONEN)}."

    def _abspielen_lassen(self):
        """Weiterspielen – im Gespräch erst, wenn der Assistent fertig ist."""
        if self._gespraech:
            self._vom_assistenten = True
            self.mpv.setzen("pause", True)
        else:
            self.mpv.setzen("pause", False)

    # ------------------------------------------------------------ Gespräch

    def assistent_beginnt(self):
        """Wake Word erkannt oder Ansage: Musik pausieren bzw. leiser (musik.beim_sprechen)."""
        modus = str(self.m.get("beim_sprechen", "pausieren"))
        with self._lock:
            if self._gespraech:
                return
            self._gespraech = True
            try:
                if modus == "aus" or not self.spielt():
                    return
                if modus == "leiser":
                    self._geduckt = True
                    self.mpv.setzen("volume", mpv_lautstaerke(self._ziel_lautstaerke()))
                else:
                    self.mpv.setzen("pause", True)
                    self._vom_assistenten = True
            except Exception as e:  # noqa: BLE001
                log.warning("Musik pausieren fehlgeschlagen: %s", e)

    def stoppwort(self) -> bool:
        """„Alexa, Stopp“ (halt, Ruhe …), während Musik lief: Die Musik bleibt angehalten, statt nach dem Gespräch
        weiterzulaufen – wie bei Alexa. „Weiter“ setzt sie fort. True = es lief Musik."""
        with self._lock:
            if not self._gespraech or not (self._vom_assistenten or self._geduckt):
                return False
            try:
                if self._geduckt and self.mpv.laeuft():
                    self.mpv.setzen("pause", True)     # „leiser“-Modus: lief noch, jetzt anhalten
            except Exception as e:  # noqa: BLE001
                log.warning("Musik anhalten fehlgeschlagen: %s", e)
            self._vom_assistenten = False
            log.info("Musik angehalten (Stoppwort)")
            return True

    def assistent_fertig(self):
        with self._lock:
            if not self._gespraech:
                return
            self._gespraech = False
            try:
                if self._geduckt:
                    self._geduckt = False
                    if self.mpv.laeuft():
                        self.mpv.setzen("volume", mpv_lautstaerke(self.lautstaerke))
                if self._vom_assistenten and self.mpv.laeuft():
                    self.mpv.setzen("pause", False)
            except Exception as e:  # noqa: BLE001
                log.warning("Musik fortsetzen fehlgeschlagen: %s", e)
            finally:
                self._vom_assistenten = False

    # ------------------------------------------------------------ Hintergrund

    def _wachhund(self):
        """mpv beenden, wenn die Liste zu Ende ist; die Bibliothek regelmäßig neu einlesen."""
        while True:
            time.sleep(30)
            try:
                self.pruefen()
            except Exception as e:  # noqa: BLE001
                log.debug("Musik-Wachhund: %s", e)

    def pruefen(self):
        with self._lock:
            if self.mpv.laeuft() and self.mpv.lesen("idle-active", False) and not self._gespraech:
                if self._leer_seit is None:
                    self._leer_seit = self._zeit()
                elif self._zeit() - self._leer_seit > LEERLAUF_BEENDEN_S:
                    log.info("Musik zu Ende – mpv beendet")
                    self._pos = 0
                    self.mpv.beenden()
                    self._leer_seit = None
            else:
                self._leer_seit = None
        stunden = float(self.m.get("einlesen_stunden", 1) or 0)
        info = self.bibliothek.info()
        faellig = stunden > 0 and time.time() - info["eingelesen_um"] > stunden * 3600
        if self.ordner.is_dir() and not info["laeuft"] and (faellig or self.bibliothek.veraltet()):
            self.bibliothek.im_hintergrund_einlesen()

    def beenden(self):
        with self._lock:
            self.mpv.beenden()
