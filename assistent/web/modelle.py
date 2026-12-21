"""Wake Word, Stimme und Sprachmodell im Webinterface wählen – Downloads mit Fortschritt.

Bewusst ohne openwakeword/piper zu importieren: das Webinterface soll auf dem 1-GB-Pi klein bleiben.
Probehören läuft in einem eigenen kurzen Prozess (probe.py)."""
from __future__ import annotations

import importlib.util
import io
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
import wave
import zipfile
from pathlib import Path
from typing import Callable

from ..config import PHONON_DATEIEN, PHONON_ORDNER, VOSK_ORDNER, VOSK_URL, phonon_modell

log = logging.getLogger(__name__)

HF = "https://huggingface.co/rhasspy/piper-voices/resolve/main/"
OWW = "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/"
KATALOG_GUELTIG_S = 24 * 3600

# Fertige Wake Words von openWakeWord (englisch gesprochen, funktionieren aber auch mit deutschem Akzent)
WAKEWORDS = {
    "alexa": "Alexa",
    "hey_jarvis": "Hey Jarvis",
    "hey_mycroft": "Hey Mycroft",
    "hey_rhasspy": "Hey Rhasspy",
}
WW_DATEI = "{}_v0.1.onnx"
WW_BASIS = ["melspectrogram.onnx", "embedding_model.onnx"]

# Falls der Katalog nicht geladen werden kann (kein Internet): bekannte deutsche Stimmen, Größen in MB
STIMMEN_OFFLINE = {
    "de_DE-thorsten-low": 63, "de_DE-thorsten-medium": 63, "de_DE-thorsten-high": 114,
    "de_DE-thorsten_emotional-medium": 77, "de_DE-kerstin-low": 63, "de_DE-ramona-low": 63,
    "de_DE-eva_k-x_low": 20, "de_DE-karlsson-low": 63, "de_DE-pavoque-low": 63, "de_DE-mls-medium": 77,
}
# Deutsche Phonon-Stimmen aus gradium/phonon-voices; "phonon:<Name>" ist ihre Kennung im Webinterface
PHONON = "phonon:"
PHONON_STIMMEN = {
    "Henrik": "Mann", "Anton": "Mann", "Mirko": "Mann", "Mats": "Mann", "Leon": "Mann", "Mika": "Mann",
    "Nele": "Frau", "Jette": "Frau", "Annika": "Frau", "Jule": "Frau", "Lotta": "Frau", "Josefine": "Frau",
    "Svea": "Frau",
}
def phonon_zugang(ordner: str) -> str:
    """Die zwei Wege zum Modell, für die Fehlermeldung im Webinterface."""
    return ("Zwei Wege, einer genügt:\n\n"
            "A) Token: auf huggingface.co/gradium/phonon-40m-de den Bedingungen zustimmen, auf "
            "huggingface.co/settings/tokens (dein Konto) ein Token vom Typ Read anlegen und unten bei den Schlüsseln "
            "als HF_TOKEN eintragen.\n\n"
            "B) Ohne Token: auf huggingface.co/gradium/phonon-40m-de/tree/main (angemeldet) diese Dateien "
            f"herunterladen: {', '.join(PHONON_DATEIEN)}. Dann auf dem Pi ablegen in {ordner}")


def phonon_fehlertext(code: int, ausgabe: str, mit_token: bool, ordner: str = PHONON_ORDNER) -> str:
    """Macht aus dem Absturz des Testprozesses einen verständlichen Satz."""
    if code == -4:   # SIGILL
        return "Phonon läuft auf diesem Prozessor nicht (unbekannter Befehl). Es bleibt bei Piper."
    if code == -9:
        return "Für Phonon hat der Speicher nicht gereicht. Es bleibt bei Piper."
    if "No module named 'ptts'" in ausgabe:
        return "Das Paket ptts fehlt. Auf dem Pi: .venv/bin/pip install -r requirements.txt"
    if re.search(r"\b(401|403)\b|gated|unauthorized|restricted", ausgabe, re.IGNORECASE) or not mit_token:
        return f"Kein Zugriff auf das Modell. {phonon_zugang(ordner)}"
    return f"Phonon-Test fehlgeschlagen: {ausgabe.strip()[-300:]}"


# Phonon auf einem eigenen Server im Heimnetz (stt_server/tts_server.py): "server:<Name>"
SPRACHSERVER = "server:"

ELEVENLABS = "elevenlabs:"
ELEVENLABS_ID = re.compile(r"^[A-Za-z0-9]{10,40}$")
# Falls die Stimmenliste nicht abrufbar ist (kein Schlüssel, kein Internet)
ELEVENLABS_STIMMEN = {"21m00Tcm4TlvDq8ikWAM": "Rachel (Frau)"}

GRADIUM = "gradium:"
GRADIUM_ID = re.compile(r"^[A-Za-z0-9_\-]{6,40}$")
# Falls die Stimmenliste nicht abrufbar ist (kein Schlüssel, kein Internet)
GRADIUM_STIMMEN = {"MxhgvuHuUER7qjmL": "Jule (Frau)", "SKaMrKh4pNVD5dLg": "Arne (Mann)"}


QUALITAET = {"x_low": "sehr einfach", "low": "einfach", "medium": "mittel", "high": "hoch"}
STIMME_NAME = re.compile(r"^[a-z]{2,3}_[A-Z]{2}-[a-z0-9_]+-(x_low|low|medium|high)$")
EIGENES_WW = re.compile(r"^[A-Za-z0-9_\-]{1,40}\.onnx$")

OPENAI_MODELLE = "https://api.openai.com/v1/models"
# Falls die Liste nicht abrufbar ist (kein Schlüssel, kein Internet)
OPENAI_OFFLINE = ["gpt-4.1-mini", "gpt-4.1", "gpt-4o-mini"]
# OpenAI meldet auch Bild-, Ton-, Such- und Einbettungsmodelle – für den KI-Agent taugen nur Chat-Modelle
OPENAI_CHAT = re.compile(r"^(gpt-|chatgpt-|o\d)")
OPENAI_KEIN_CHAT = re.compile(r"audio|realtime|transcribe|tts|image|embed|moderation|search|instruct|whisper|dall-e|"
                              r"sora|computer-use|codex|deep-research|diarize|-\d{4}-\d{2}-\d{2}$")
ANTHROPIC_MODELLE = "https://api.anthropic.com/v1/models?limit=100"
# Falls die Liste nicht abrufbar ist (kein Schlüssel, kein Internet)
CLAUDE_OFFLINE = {
    "claude-haiku-5-5": "Claude Haiku 5.5",
    "claude-sonnet-5-5": "Claude Sonnet 5.5",
    "claude-opus-5-5": "Claude Opus 5.5",
    "claude-fable-5-2": "Claude Fable 5.2",
}
# Keine Anführungszeichen, Rückwärtsschrägstriche oder Zeilenumbrüche: die Werte landen in config.yaml
MODELL_NAME = re.compile(r"^[^\x00-\x1f\"'\\]{1,200}$")
SERVER_URL = re.compile(r"^https?://[^\s\"'\\#]{1,300}$")


def _pfad_stimme(stimme: str) -> str:
    """de_DE-thorsten-medium → de/de_DE/thorsten/medium/de_DE-thorsten-medium"""
    sprache, name, q = stimme.split("-")
    return f"{sprache.split('_')[0]}/{sprache}/{name}/{q}/{stimme}"


def _herunterladen(url: str, ziel: Path, fortschritt: Callable[[int, int], None], abbrechen: threading.Event,
                   oeffnen=urllib.request.urlopen):
    """Lädt url nach ziel (erst als .part, dann umbenannt). fortschritt(geladen, gesamt) nach jedem Block."""
    teil = ziel.with_name(ziel.name + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "wohnzimmer-assistent"})
    with oeffnen(req, timeout=30) as r, open(teil, "wb") as f:
        gesamt = int(r.headers.get("Content-Length") or 0)
        geladen = 0
        while True:
            if abbrechen.is_set():
                raise InterruptedError("abgebrochen")
            block = r.read(256 * 1024)
            if not block:
                break
            f.write(block)
            geladen += len(block)
            fortschritt(geladen, gesamt)
    if gesamt and geladen != gesamt:
        teil.unlink(missing_ok=True)
        raise IOError(f"unvollständig ({geladen} von {gesamt} Bytes)")
    teil.replace(ziel)


def yaml_wert_setzen(text: str, abschnitt: str, schluessel: str, wert) -> str:
    """Setzt abschnitt.schluessel in config.yaml-Text, ohne Kommentare und Reihenfolge anzufassen."""
    w = json.dumps(wert, ensure_ascii=False) if isinstance(wert, str) else repr(wert)
    zeilen = text.splitlines(keepends=True)
    kopf = next((i for i, z in enumerate(zeilen) if re.match(rf"^{re.escape(abschnitt)}:\s*(#.*)?$", z)), None)
    if kopf is None:
        if text and not text.endswith("\n"):
            text += "\n"
        return text + f"\n{abschnitt}:\n  {schluessel}: {w}\n"
    ende = next((i for i in range(kopf + 1, len(zeilen)) if zeilen[i].strip() and not zeilen[i][0].isspace()
                 and not zeilen[i].lstrip().startswith("#")), len(zeilen))
    muster = re.compile(rf"^(\s+){re.escape(schluessel)}:[ \t]*(?:\"[^\"]*\"|'[^']*'|[^#\r\n]*?)([ \t]*#[^\r\n]*)?(\r?\n)?$")
    for i in range(kopf + 1, ende):
        m = muster.match(zeilen[i])
        if m:
            kommentar = m.group(2) or ""
            if kommentar and not kommentar.startswith((" ", "\t")):
                kommentar = " " + kommentar
            zeilen[i] = f"{m.group(1)}{schluessel}: {w}{kommentar}{m.group(3) or ''}"
            return "".join(zeilen)
    einrueckung = next((re.match(r"^(\s+)", zeilen[i]).group(1) for i in range(kopf + 1, ende)
                        if zeilen[i].strip() and not zeilen[i].lstrip().startswith("#")), "  ")
    zeilen.insert(kopf + 1, f"{einrueckung}{schluessel}: {w}\n")
    return "".join(zeilen)


def yaml_oben_setzen(text: str, schluessel: str, wert: str) -> str:
    """Wie yaml_wert_setzen, aber für einen Eintrag ohne Abschnitt (z. B. gehirn:)."""
    w = json.dumps(wert, ensure_ascii=False)
    muster = re.compile(rf"^{re.escape(schluessel)}:[ \t]*(?:\"[^\"]*\"|'[^']*'|[^#\r\n]*?)([ \t]*#[^\r\n]*)?(\r?\n)?$")
    zeilen = text.splitlines(keepends=True)
    for i, zeile in enumerate(zeilen):
        m = muster.match(zeile)
        if m:
            zeilen[i] = f"{schluessel}: {w}{m.group(1) or ''}{m.group(2) or ''}"
            return "".join(zeilen)
    if text and not text.endswith("\n"):
        text += "\n"
    return text + f"\n{schluessel}: {w}\n"


class Modelle:
    def __init__(self, basis: Path, config_lesen: Callable[[], dict], config_speichern: Callable[[str], dict],
                 neustarten: Callable[[], tuple[int, str]], oeffnen=urllib.request.urlopen,
                 ww_ordner: Path | None = None, probe_lauf=None, env: Callable[[], dict] = dict,
                 phonon_lauf=None, gradium_lauf=None, vosk_lauf=None, elevenlabs_lauf=None):
        self.basis = Path(basis)
        self.stimmen_ordner = self.basis / "stimmen"
        self.modelle_ordner = self.basis / "modelle"
        self._config_lesen = config_lesen        # → {"text": …}
        self._config_speichern = config_speichern
        self._neustarten = neustarten
        self._oeffnen = oeffnen
        self._ww_ordner = ww_ordner
        self._env = env                          # → Inhalt der .env (frisch gelesen)
        self._probe_lauf = probe_lauf or self._probe_subprozess
        self._phonon_lauf = phonon_lauf or self._phonon_subprozess   # → (wav, fehler, (Rechen-s, Ton-s))
        self._gradium_lauf = gradium_lauf or self._gradium_anfrage   # → (wav, fehler)
        self._elevenlabs_lauf = elevenlabs_lauf or self._elevenlabs_anfrage   # → (wav, fehler)
        self._vosk_lauf = vosk_lauf or self._vosk_subprozess          # → (text, fehler, Sekunden)
        self.auftrag: dict = {}
        # False: speichern, aber nicht neu starten – „Alle Einstellungen speichern“ startet am Ende einmal neu.
        # Gilt für den gerade laufenden Vorgang; das Webinterface schickt die Vorgänge nacheinander.
        self._neustart = True
        self._abbrechen = threading.Event()
        self._lock = threading.Lock()

    # ------------------------------------------------------------ Aktuelle Einstellungen

    def _aktuell(self) -> dict:
        from ..config import STANDARD, _mischen, yaml_laden

        try:
            daten = yaml_laden(self._config_lesen()["text"], "config.yaml") or {}
        except Exception:  # noqa: BLE001
            daten = {}
        return _mischen(STANDARD, daten)

    @property
    def ww_ordner(self) -> Path | None:
        if self._ww_ordner is None:
            spec = importlib.util.find_spec("openwakeword")   # findet das Paket, ohne es zu laden
            if spec and spec.submodule_search_locations:
                self._ww_ordner = Path(list(spec.submodule_search_locations)[0]) / "resources" / "models"
        return self._ww_ordner

    # ------------------------------------------------------------ Wake Word

    def wakewords(self) -> dict:
        c = self._aktuell()["wakeword"]
        liste = []
        for wid, titel in WAKEWORDS.items():
            da = bool(self.ww_ordner and (self.ww_ordner / WW_DATEI.format(wid)).exists())
            liste.append({"id": wid, "titel": titel, "installiert": da, "eigen": False, "mb": 1})
        if self.modelle_ordner.exists():
            for p in sorted(self.modelle_ordner.glob("*.onnx")):
                liste.append({"id": str(p), "titel": p.stem.replace("_", " ").title() + " (eigenes Modell)",
                              "installiert": True, "eigen": True})
        aktiv = str(c.get("modell", ""))
        if aktiv and not any(x["id"] == aktiv for x in liste):
            liste.append({"id": aktiv, "titel": Path(aktiv).stem, "installiert": Path(aktiv).exists(), "eigen": True})
        return {"aktiv": aktiv, "schwelle": float(c.get("schwelle", 0.5)), "liste": liste}

    def wakeword_hochladen(self, dateiname: str, roh: bytes) -> dict:
        if not EIGENES_WW.match(dateiname or ""):
            return {"fehler": "Bitte eine .onnx-Datei mit einfachem Namen (z. B. hey_claude.onnx)."}
        if len(roh) < 1000:
            return {"fehler": "Die Datei ist leer oder kein Modell."}
        self.modelle_ordner.mkdir(parents=True, exist_ok=True)
        ziel = self.modelle_ordner / dateiname
        ziel.write_bytes(roh)
        return {"ok": True, "id": str(ziel), "hinweis": f"{dateiname} hochgeladen – jetzt auswählen und übernehmen."}

    # ------------------------------------------------------------ Stimmen

    def _katalog(self) -> tuple[dict, bool]:
        """voices.json von Hugging Face (einen Tag zwischengespeichert). Ohne Internet: eingebaute Liste."""
        cache = self.basis / "daten" / "piper_voices.json"
        try:
            if time.time() - cache.stat().st_mtime < KATALOG_GUELTIG_S:
                return json.loads(cache.read_text(encoding="utf-8")), True
        except (OSError, ValueError):
            pass
        try:
            req = urllib.request.Request(HF + "voices.json", headers={"User-Agent": "wohnzimmer-assistent"})
            with self._oeffnen(req, timeout=15) as r:
                daten = json.loads(r.read())
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(daten), encoding="utf-8")
            return daten, True
        except Exception as e:  # noqa: BLE001
            log.info("Stimmenkatalog nicht erreichbar: %s", e)
            try:
                return json.loads(cache.read_text(encoding="utf-8")), True
            except (OSError, ValueError):
                pass
        return {k: {"files": {f"{_pfad_stimme(k)}.onnx": {"size_bytes": mb * 1_000_000}}}
                for k, mb in STIMMEN_OFFLINE.items()}, False

    def stimmen(self, sprache: str = "de_") -> dict:
        katalog, online = self._katalog()
        tts = self._aktuell()["tts"]
        aktiv = str(tts["stimme"])
        installiert = {p.name[:-5] for p in self.stimmen_ordner.glob("*.onnx")
                       if (self.stimmen_ordner / (p.name + ".json")).exists()} if self.stimmen_ordner.exists() else set()
        namen = {k for k in katalog if k.startswith(sprache) and STIMME_NAME.match(k)} | installiert | {aktiv}
        liste = []
        for k in sorted(namen):
            if not STIMME_NAME.match(k):
                continue
            _, name, q = k.split("-")
            info = katalog.get(k, {})
            groesse = sum(v.get("size_bytes", 0) for n, v in info.get("files", {}).items() if n.endswith(".onnx"))
            liste.append({"id": k, "titel": f"{name.replace('_', ' ').title()} ({QUALITAET.get(q, q)})",
                          "sprache": k.split("-")[0], "mb": round(groesse / 1e6) if groesse else None,
                          "sprecher": int(info.get("num_speakers", 1) or 1), "installiert": k in installiert})
        phonon = [{"id": PHONON + n, "titel": f"{n} ({art})", "installiert": False} for n, art in PHONON_STIMMEN.items()]
        server = [{"id": SPRACHSERVER + n, "titel": f"{n} ({art})", "installiert": False}
                  for n, art in PHONON_STIMMEN.items()]
        engine = str(tts.get("engine"))
        return {"aktiv": aktiv, "liste": liste, "online": online,
                "engine": engine if engine in ("phonon", "server", "gradium", "elevenlabs") else "piper",
                "phonon": {"aktiv": PHONON + str(tts.get("phonon_stimme")), "liste": phonon},
                "server": {"aktiv": SPRACHSERVER + str(tts.get("phonon_stimme")), "liste": server,
                           "url": str(tts.get("server_url") or "")},
                "gradium": self._gradium_stimmen(tts),
                "elevenlabs": self._elevenlabs_stimmen(tts)}

    # ------------------------------------------------------------ Herunterladen

    def fortschritt(self) -> dict:
        with self._lock:
            return dict(self.auftrag)

    def laden_starten(self, art: str, wid: str, anwenden: bool = False, schwelle: float | None = None,
                      url: str = "", neustart: bool = True) -> dict:
        self._neustart = neustart
        if art == "stimme" and str(wid).startswith(SPRACHSERVER):
            return self._server_starten(wid, url, anwenden)
        if art == "stimme" and str(wid).startswith(PHONON):
            return self._phonon_starten(wid, anwenden)
        if art == "stimme" and str(wid).startswith(GRADIUM):
            return self._gradium_starten(wid, anwenden)
        if art == "stimme" and str(wid).startswith(ELEVENLABS):
            return self._elevenlabs_starten(wid, anwenden)
        if art == "stimme":
            if not STIMME_NAME.match(wid or ""):
                return {"fehler": "Unbekannte Stimme."}
            # Die große Datei zuerst, damit der Balken nicht nach der kleinen .json auf 100 % springt
            dateien = [(HF + _pfad_stimme(wid) + ".onnx", self.stimmen_ordner / f"{wid}.onnx"),
                       (HF + _pfad_stimme(wid) + ".onnx.json", self.stimmen_ordner / f"{wid}.onnx.json")]
        elif art == "wakeword":
            if wid not in WAKEWORDS:
                return {"fehler": "Nur die fertigen Wake Words lassen sich herunterladen."}
            if self.ww_ordner is None:
                return {"fehler": "openWakeWord ist nicht installiert."}
            namen = [n for n in WW_BASIS if not (self.ww_ordner / n).exists()] + [WW_DATEI.format(wid)]
            dateien = [(OWW + n, self.ww_ordner / n) for n in namen]
        else:
            return {"fehler": "unbekannte Art"}
        with self._lock:
            if self.auftrag and not self.auftrag.get("fertig"):
                return {"fehler": "Es läuft schon ein Download."}
            self.auftrag = {"art": art, "id": wid, "geladen": 0, "gesamt": 0, "fertig": False, "datei": ""}
        self._abbrechen.clear()
        threading.Thread(target=self._laden, args=(art, wid, dateien, anwenden, schwelle), daemon=True,
                         name="modell-download").start()
        return {"ok": True}

    # ------------------------------------------------------------ Phonon

    def _phonon_starten(self, wid: str, anwenden: bool) -> dict:
        """Erst in einem eigenen Prozess testen (lädt dabei das Modell), dann erst umstellen: Läuft die
        Bibliothek auf dem Prozessor nicht, stürzt so nur der Test ab und nicht der Assistent."""
        name = wid[len(PHONON):]
        if name not in PHONON_STIMMEN:
            return {"fehler": "Unbekannte Stimme."}
        with self._lock:
            if self.auftrag and not self.auftrag.get("fertig"):
                return {"fehler": "Es läuft schon ein Download."}
            self.auftrag = {"art": "stimme", "id": wid, "geladen": 0, "gesamt": 0, "fertig": False, "datei": "",
                            "text": "Lade und teste Phonon (beim ersten Mal ca. 75 MB) …"}
        threading.Thread(target=self._phonon_testen, args=(name, anwenden), daemon=True, name="phonon-test").start()
        return {"ok": True}

    def _phonon_testen(self, name: str, anwenden: bool):
        try:
            wav, fehler, zeiten = self._phonon_lauf(name, "Hallo, so klinge ich. Was kann ich für dich tun?")
            if wav is None:
                ergebnis = {"fehler": fehler}
            elif anwenden:
                ergebnis = self._phonon_uebernehmen(name)
                if zeiten and "hinweis" in ergebnis:
                    rechen, ton = (f"{z:.1f}".replace(".", ",") for z in zeiten)
                    ergebnis["hinweis"] += f" Der Testsatz brauchte {rechen} s Rechenzeit für {ton} s Ton."
                    if zeiten[0] > zeiten[1]:
                        ergebnis["hinweis"] += " Das ist langsamer als Echtzeit, Piper antwortet hier schneller."
            else:
                ergebnis = {"hinweis": "Phonon läuft."}
        except Exception as e:  # noqa: BLE001
            log.warning("Phonon-Test fehlgeschlagen", exc_info=True)
            ergebnis = {"fehler": f"Phonon-Test fehlgeschlagen: {e}"}
        with self._lock:
            self.auftrag.update(fertig=True, **ergebnis)

    def _phonon_uebernehmen(self, name: str) -> dict:
        text = self._config_lesen()["text"]
        text = yaml_wert_setzen(text, "tts", "phonon_stimme", name)
        text = yaml_wert_setzen(text, "tts", "engine", "phonon")
        return self._speichern_und_neustarten(text, f"Phonon mit {name}")

    def _phonon_subprozess(self, name: str, text: str):
        tts = self._aktuell()["tts"]
        umgebung = {**os.environ, **{k: v for k, v in self._env().items() if v}}   # HF_TOKEN frisch aus der .env
        modell, ordner = phonon_modell(tts, self.basis), self.basis / PHONON_ORDNER
        fehlt = [n for n in PHONON_DATEIEN if not (ordner / n).is_file()]
        if modell.startswith("hf://") and ordner.is_dir() and 0 < len(fehlt) < len(PHONON_DATEIEN) \
                and not umgebung.get("HF_TOKEN"):
            return None, f"In {ordner} fehlt noch: {', '.join(fehlt)}", None
        try:
            r = subprocess.run([sys.executable, "-m", "assistent.web.probe", "--phonon", modell,
                                name, str(int(tts.get("phonon_threads", 2)))],
                               input=text.encode(), capture_output=True, timeout=900, cwd=self.basis, env=umgebung)
        except (OSError, subprocess.TimeoutExpired) as e:
            return None, str(e), None
        ausgabe = r.stderr.decode(errors="replace")
        if r.returncode != 0 or not r.stdout.startswith(b"RIFF"):
            # Liegt das Modell als Ordner auf dem Pi, ist kein Token nötig – dann den echten Fehler zeigen
            zugang = bool(umgebung.get("HF_TOKEN")) or not modell.startswith("hf://")
            return None, phonon_fehlertext(r.returncode, ausgabe, zugang, str(ordner)), None
        zeit = re.search(r"ZEIT ([\d.]+) ([\d.]+)", ausgabe)
        return r.stdout, "", (float(zeit.group(1)), float(zeit.group(2))) if zeit else None

    # ------------------------------------------------------------ Phonon auf einem Server im Heimnetz

    def _server_anfrage(self, url: str, stimme: str, text: str) -> tuple[bytes | None, str]:
        from ..config import tts_server_adresse

        kopf = {"Content-Type": "application/json", "User-Agent": "wohnzimmer-assistent"}
        schluessel = self._schluessel("TTS_API_KEY")
        if schluessel:
            kopf["Authorization"] = f"Bearer {schluessel}"
        daten = json.dumps({"input": text, "voice": stimme, "response_format": "wav"}).encode()
        try:
            req = urllib.request.Request(tts_server_adresse(url), data=daten, headers=kopf, method="POST")
            with self._oeffnen(req, timeout=60) as r:
                wav = r.read()
        except urllib.error.HTTPError as e:
            if e.code == 401:
                return None, "Der Server verlangt einen anderen Schlüssel – TTS_API_KEY bei den Schlüsseln prüfen."
            return None, f"Der Server meldet einen Fehler ({e.code})."
        except Exception as e:  # noqa: BLE001
            return None, f"Der Server antwortet nicht ({e}). Läuft er, und stimmt die Adresse?"
        if not wav.startswith(b"RIFF"):
            return None, "Der Server hat keinen Ton geliefert. Stimmt die Adresse (Port 8091, endet auf /v1)?"
        return wav, ""

    def _server_starten(self, wid: str, url: str, anwenden: bool) -> dict:
        name = wid[len(SPRACHSERVER):]
        if name not in PHONON_STIMMEN:
            return {"fehler": "Unbekannte Stimme."}
        url = (url or str(self._aktuell()["tts"].get("server_url") or "")).strip().rstrip("/")
        if not SERVER_URL.match(url):
            return {"fehler": "Bitte die Serveradresse eintragen (beginnt mit http:// oder https://)."}
        with self._lock:
            if self.auftrag and not self.auftrag.get("fertig"):
                return {"fehler": "Es läuft schon ein Download."}
            self.auftrag = {"art": "stimme", "id": wid, "geladen": 0, "gesamt": 0, "fertig": False, "datei": "",
                            "text": "Teste den Sprachserver …"}
        threading.Thread(target=self._server_testen, args=(url, name, anwenden), daemon=True,
                         name="sprachserver-test").start()
        return {"ok": True}

    def _server_testen(self, url: str, name: str, anwenden: bool):
        try:
            wav, fehler = self._server_anfrage(url, name, "Hallo, so klinge ich.")
            if wav is None:
                ergebnis = {"fehler": fehler}
            elif anwenden:
                text = self._config_lesen()["text"]
                text = yaml_wert_setzen(text, "tts", "server_url", url)
                text = yaml_wert_setzen(text, "tts", "phonon_stimme", name)
                text = yaml_wert_setzen(text, "tts", "engine", "server")
                ergebnis = self._speichern_und_neustarten(text, f"Phonon-Server mit {name}")
            else:
                ergebnis = {"hinweis": "Der Sprachserver antwortet."}
        except Exception as e:  # noqa: BLE001
            log.warning("Test des Sprachservers fehlgeschlagen", exc_info=True)
            ergebnis = {"fehler": f"Test des Sprachservers fehlgeschlagen: {e}"}
        with self._lock:
            self.auftrag.update(fertig=True, **ergebnis)

    # ------------------------------------------------------------ Gradium (Cloud)

    def _gradium_stimmen(self, tts: dict) -> dict:
        eigene, hinweis = {}, ""
        schluessel = self._schluessel("GRADIUM_API_KEY")
        if schluessel:
            adresse = str(tts["gradium_url"]).rstrip("/") + "/voices/?include_catalog=true&language=de&limit=100"
            try:
                req = urllib.request.Request(adresse, headers={"x-api-key": schluessel,
                                                               "User-Agent": "wohnzimmer-assistent"})
                with self._oeffnen(req, timeout=8) as r:
                    for s in json.loads(r.read()):
                        if GRADIUM_ID.match(str(s["uid"])):
                            eigene[str(s["uid"])] = str(s["name"])
            except Exception as e:  # noqa: BLE001
                log.info("Gradium-Stimmen nicht abrufbar: %s", e)
                hinweis = f"Stimmenliste nicht abrufbar ({e})."
        else:
            hinweis = "GRADIUM_API_KEY fehlt – bitte unten bei den Schlüsseln eintragen."
        stimmen = eigene or dict(GRADIUM_STIMMEN)
        aktiv = str(tts.get("gradium_stimme"))
        stimmen.setdefault(aktiv, aktiv)
        return {"aktiv": GRADIUM + aktiv, "hinweis": hinweis,
                "liste": [{"id": GRADIUM + k, "titel": v, "installiert": False} for k, v in stimmen.items()]}

    def _gradium_anfrage(self, stimme: str, text: str) -> tuple[bytes | None, str]:
        schluessel = self._schluessel("GRADIUM_API_KEY")
        if not schluessel:
            return None, "Für Gradium fehlt der GRADIUM_API_KEY – bitte bei den Schlüsseln eintragen."
        url = str(self._aktuell()["tts"]["gradium_url"]).rstrip("/") + "/speech/tts"
        daten = {"text": text, "voice_id": stimme, "output_format": "wav", "only_audio": True}
        req = urllib.request.Request(url, data=json.dumps(daten).encode(), method="POST",
                                     headers={"x-api-key": schluessel, "Content-Type": "application/json",
                                              "User-Agent": "wohnzimmer-assistent"})
        try:
            with self._oeffnen(req, timeout=20) as r:
                wav = r.read()
        except urllib.error.HTTPError as e:
            grund = e.read().decode(errors="replace")[:200]
            return None, f"Gradium lehnt ab ({e.code}): {grund}"
        except OSError as e:
            return None, f"Gradium ist nicht erreichbar ({e})."
        return (wav, "") if wav.startswith(b"RIFF") else (None, "Gradium hat keinen Ton geliefert.")

    def _gradium_starten(self, wid: str, anwenden: bool) -> dict:
        stimme = wid[len(GRADIUM):]
        if not GRADIUM_ID.match(stimme):
            return {"fehler": "Unbekannte Stimme."}
        with self._lock:
            if self.auftrag and not self.auftrag.get("fertig"):
                return {"fehler": "Es läuft schon ein Download."}
            self.auftrag = {"art": "stimme", "id": wid, "geladen": 0, "gesamt": 0, "fertig": False, "datei": "",
                            "text": "Teste Gradium …"}
        threading.Thread(target=self._gradium_testen, args=(stimme, anwenden), daemon=True, name="gradium-test").start()
        return {"ok": True}

    def _gradium_testen(self, stimme: str, anwenden: bool):
        try:
            wav, fehler = self._gradium_lauf(stimme, "Hallo, so klinge ich.")
            if wav is None:
                ergebnis = {"fehler": fehler}
            elif anwenden:
                text = self._config_lesen()["text"]
                text = yaml_wert_setzen(text, "tts", "gradium_stimme", stimme)
                text = yaml_wert_setzen(text, "tts", "engine", "gradium")
                ergebnis = self._speichern_und_neustarten(text, "Gradium Cloud")
            else:
                ergebnis = {"hinweis": "Gradium antwortet."}
        except Exception as e:  # noqa: BLE001
            log.warning("Gradium-Test fehlgeschlagen", exc_info=True)
            ergebnis = {"fehler": f"Gradium-Test fehlgeschlagen: {e}"}
        with self._lock:
            self.auftrag.update(fertig=True, **ergebnis)

    # ------------------------------------------------------------ ElevenLabs (Cloud)

    def _elevenlabs_stimmen(self, tts: dict) -> dict:
        eigene, hinweis = {}, ""
        schluessel = self._schluessel("ELEVENLABS_API_KEY")
        if schluessel:
            adresse = str(tts["elevenlabs_url"]).rstrip("/") + "/v2/voices?page_size=100"
            try:
                req = urllib.request.Request(adresse, headers={"xi-api-key": schluessel,
                                                               "User-Agent": "wohnzimmer-assistent"})
                with self._oeffnen(req, timeout=8) as r:
                    for s in json.loads(r.read())["voices"]:
                        if ELEVENLABS_ID.match(str(s["voice_id"])):
                            labels = s.get("labels") or {}
                            zusatz = ", ".join(str(labels[k]) for k in ("gender", "accent") if labels.get(k))
                            eigene[str(s["voice_id"])] = str(s["name"]) + (f" ({zusatz})" if zusatz else "")
            except Exception as e:  # noqa: BLE001
                log.info("ElevenLabs-Stimmen nicht abrufbar: %s", e)
                hinweis = f"Stimmenliste nicht abrufbar ({e})."
        else:
            hinweis = "ELEVENLABS_API_KEY fehlt – bitte unten bei den Schlüsseln eintragen."
        stimmen = dict(sorted(eigene.items(), key=lambda x: x[1].lower())) or dict(ELEVENLABS_STIMMEN)
        aktiv = str(tts.get("elevenlabs_stimme"))
        stimmen.setdefault(aktiv, aktiv)
        return {"aktiv": ELEVENLABS + aktiv, "hinweis": hinweis, "modell": str(tts.get("elevenlabs_modell")),
                "liste": [{"id": ELEVENLABS + k, "titel": v, "installiert": False} for k, v in stimmen.items()]}

    def _elevenlabs_anfrage(self, stimme: str, text: str) -> tuple[bytes | None, str]:
        schluessel = self._schluessel("ELEVENLABS_API_KEY")
        if not schluessel:
            return None, "Für ElevenLabs fehlt der ELEVENLABS_API_KEY – bitte bei den Schlüsseln eintragen."
        tts = self._aktuell()["tts"]
        modell = str(tts["elevenlabs_modell"])
        url = f"{str(tts['elevenlabs_url']).rstrip('/')}/v1/text-to-speech/{stimme}?output_format=wav_24000"
        daten = {"text": text, "model_id": modell}
        if "multilingual_v2" not in modell:
            daten["language_code"] = "de"
        req = urllib.request.Request(url, data=json.dumps(daten).encode(), method="POST",
                                     headers={"xi-api-key": schluessel, "Content-Type": "application/json",
                                              "User-Agent": "wohnzimmer-assistent"})
        try:
            with self._oeffnen(req, timeout=20) as r:
                wav = r.read()
        except urllib.error.HTTPError as e:
            grund = e.read().decode(errors="replace")[:200]
            return None, f"ElevenLabs lehnt ab ({e.code}): {grund}"
        except OSError as e:
            return None, f"ElevenLabs ist nicht erreichbar ({e})."
        return (wav, "") if wav.startswith(b"RIFF") else (None, "ElevenLabs hat keinen Ton geliefert.")

    def _elevenlabs_starten(self, wid: str, anwenden: bool) -> dict:
        stimme = wid[len(ELEVENLABS):]
        if not ELEVENLABS_ID.match(stimme):
            return {"fehler": "Unbekannte Stimme."}
        with self._lock:
            if self.auftrag and not self.auftrag.get("fertig"):
                return {"fehler": "Es läuft schon ein Download."}
            self.auftrag = {"art": "stimme", "id": wid, "geladen": 0, "gesamt": 0, "fertig": False, "datei": "",
                            "text": "Teste ElevenLabs …"}
        threading.Thread(target=self._elevenlabs_testen, args=(stimme, anwenden), daemon=True,
                         name="elevenlabs-test").start()
        return {"ok": True}

    def _elevenlabs_testen(self, stimme: str, anwenden: bool):
        try:
            wav, fehler = self._elevenlabs_lauf(stimme, "Hallo, so klinge ich.")
            if wav is None:
                ergebnis = {"fehler": fehler}
            elif anwenden:
                text = self._config_lesen()["text"]
                text = yaml_wert_setzen(text, "tts", "elevenlabs_stimme", stimme)
                text = yaml_wert_setzen(text, "tts", "engine", "elevenlabs")
                ergebnis = self._speichern_und_neustarten(text, "ElevenLabs")
            else:
                ergebnis = {"hinweis": "ElevenLabs antwortet."}
        except Exception as e:  # noqa: BLE001
            log.warning("ElevenLabs-Test fehlgeschlagen", exc_info=True)
            ergebnis = {"fehler": f"ElevenLabs-Test fehlgeschlagen: {e}"}
        with self._lock:
            self.auftrag.update(fertig=True, **ergebnis)

    def laden_abbrechen(self) -> dict:
        self._abbrechen.set()
        return {"ok": True}

    def _laden(self, art: str, wid: str, dateien: list, anwenden: bool, schwelle: float | None):
        erledigt = 0
        try:
            for url, ziel in dateien:
                ziel.parent.mkdir(parents=True, exist_ok=True)

                def melden(geladen, gesamt, _name=ziel.name):
                    with self._lock:
                        self.auftrag.update(datei=_name, geladen=erledigt + geladen,
                                            gesamt=max(self.auftrag["gesamt"], erledigt + gesamt))
                _herunterladen(url, ziel, melden, self._abbrechen, self._oeffnen)
                erledigt = self.auftrag["geladen"]
            ergebnis = {"hinweis": "Heruntergeladen."}
            if anwenden:
                ergebnis = self.anwenden(art, wid, schwelle, neustart=self._neustart)
        except InterruptedError:
            ergebnis = {"fehler": "Download abgebrochen."}
        except Exception as e:  # noqa: BLE001
            log.warning("Download %s fehlgeschlagen: %s", wid, e)
            ergebnis = {"fehler": f"Download fehlgeschlagen: {e}. Ist der Pi mit dem Internet verbunden?"}
        finally:
            for _, ziel in dateien:
                ziel.with_name(ziel.name + ".part").unlink(missing_ok=True)
        with self._lock:
            self.auftrag.update(fertig=True, **ergebnis)

    # ------------------------------------------------------------ Übernehmen

    def anwenden(self, art: str, wid: str, schwelle: float | None = None, neustart: bool = True) -> dict:
        self._neustart = neustart
        text = self._config_lesen()["text"]
        if art == "stimme":
            if not (self.stimmen_ordner / f"{wid}.onnx").exists():
                return {"fehler": "Die Stimme ist noch nicht heruntergeladen."}
            text = yaml_wert_setzen(text, "tts", "stimme", wid)
            if self._aktuell()["tts"].get("engine") != "piper":
                text = yaml_wert_setzen(text, "tts", "engine", "piper")
            name = wid
        elif art == "wakeword":
            erlaubt = {x["id"]: x for x in self.wakewords()["liste"]}
            if wid not in erlaubt:
                return {"fehler": "Unbekanntes Wake Word."}
            if not erlaubt[wid]["installiert"]:
                return {"fehler": "Das Wake Word ist noch nicht heruntergeladen."}
            text = yaml_wert_setzen(text, "wakeword", "modell", wid)
            if schwelle is not None:
                text = yaml_wert_setzen(text, "wakeword", "schwelle", round(min(0.95, max(0.1, float(schwelle))), 2))
            name = erlaubt[wid]["titel"]
        else:
            return {"fehler": "unbekannte Art"}
        return self._speichern_und_neustarten(text, name)

    def nachpruefen(self, erwartet: dict) -> str:
        """Liest config.yaml neu und vergleicht {"abschnitt.schluessel": wert} – "" oder was nicht drinsteht."""
        cfg = self._aktuell()
        falsch = []
        for schluessel, wert in (erwartet or {}).items():
            teile = schluessel.split(".")
            ist = cfg
            for t in teile:
                ist = ist.get(t) if isinstance(ist, dict) else None
            gleich = (str(ist or "").rstrip("/") == str(wert or "").rstrip("/")) if isinstance(wert, str) else ist == wert
            if not gleich:
                falsch.append(f"{schluessel} ist {ist!r} statt {wert!r}")
        if falsch:
            log.warning("config.yaml enthält nach dem Speichern nicht das Erwartete: %s", "; ".join(falsch))
        return "; ".join(falsch)

    def _speichern_und_neustarten(self, text: str, name: str, erwartet: dict | None = None) -> dict:
        e = self._config_speichern(text)
        if "fehler" in e:
            log.warning("%s nicht übernommen: %s", name, e["fehler"])
            return e
        falsch = self.nachpruefen(erwartet or {})
        if falsch:
            return {"fehler": f"Gespeichert, aber beim Nachlesen falsch: {falsch}"}
        log.info("Übernommen: %s%s", name, "" if self._neustart else " (Neustart folgt)")
        if not self._neustart:
            return {"ok": True, "hinweis": f"{name} gespeichert."}
        rc, aus = self._neustarten()
        if rc != 0:
            return {"fehler": f"Gespeichert, aber der Neustart ging nicht: {aus.strip()[:200]}"}
        return {"ok": True, "hinweis": f"{name} übernommen – der Assistent startet neu (etwa 30 Sekunden)."}

    # ------------------------------------------------------------ Regler

    def regler(self) -> dict:
        from .regler import uebersicht

        return uebersicht(self._aktuell())

    def regler_speichern(self, werte: dict) -> dict:
        from .regler import speichern

        if not isinstance(werte, dict) or not werte:
            return {"fehler": "Nichts zu speichern."}
        text, fehler, gesetzt = speichern(self._config_lesen()["text"], werte)
        if fehler:
            return {"fehler": "\n".join(fehler)}
        e = self._config_speichern(text)
        if "fehler" in e:
            return e
        from .regler import pruefen

        falsch = self.nachpruefen({s: pruefen(s, werte[s])[0] for s in gesetzt})
        if falsch:
            return {"fehler": f"Gespeichert, aber beim Nachlesen falsch: {falsch}"}
        return {"ok": True, "hinweis": f"{len(gesetzt)} Einstellung{'en' if len(gesetzt) != 1 else ''} gespeichert."}

    # ------------------------------------------------------------ Spracherkennung

    def spracherkennung(self) -> dict:
        stt = self._aktuell()["stt"]
        return {"aktiv": str(stt.get("anbieter")), "url": str(stt.get("server_url") or "")}

    def _testaufnahme(self) -> tuple[bytes, str]:
        """Ein gesprochener Testsatz (mit der Piper-Stimme), sonst eine Sekunde Stille."""
        stimme = str(self._aktuell()["tts"]["stimme"])
        satz = "Wie warm ist es im Wohnzimmer?"
        if STIMME_NAME.match(stimme) and (self.stimmen_ordner / f"{stimme}.onnx").exists():
            wav, _ = self._probe_lauf(stimme, satz)
            if wav:
                return wav, satz
        puffer = io.BytesIO()
        with wave.open(puffer, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes(bytes(32000))
        return puffer.getvalue(), ""

    def _stt_testen(self, url: str) -> tuple[str | None, str, str]:
        """→ (verstandener Text oder None, Fehler, gesprochener Satz)"""
        from ..config import stt_server_adresse

        wav, satz = self._testaufnahme()
        grenze = "----assistent" + uuid.uuid4().hex
        modell = str(self._aktuell()["stt"].get("server_modell") or "whisper-1")
        teile = [f'--{grenze}\r\nContent-Disposition: form-data; name="{n}"\r\n\r\n{v}\r\n'.encode()
                 for n, v in (("model", modell), ("language", "de"), ("response_format", "json"))]
        teile.append(f'--{grenze}\r\nContent-Disposition: form-data; name="file"; filename="test.wav"\r\n'
                     f"Content-Type: audio/wav\r\n\r\n".encode() + wav + f"\r\n--{grenze}--\r\n".encode())
        kopf = {"Content-Type": f"multipart/form-data; boundary={grenze}", "User-Agent": "wohnzimmer-assistent"}
        schluessel = self._schluessel("STT_API_KEY")
        if schluessel:
            kopf["Authorization"] = f"Bearer {schluessel}"
        try:
            req = urllib.request.Request(stt_server_adresse(url), data=b"".join(teile), headers=kopf, method="POST")
            with self._oeffnen(req, timeout=60) as r:
                return str(json.loads(r.read())["text"]).strip(), "", satz
        except Exception as e:  # noqa: BLE001
            return None, f"Der Server hat nicht wie erwartet geantwortet ({e}). Läuft er, und lässt die Firewall ihn durch?", satz

    def spracherkennung_anwenden(self, anbieter: str, url: str = "", neustart: bool = True) -> dict:
        self._neustart = neustart
        if anbieter == "vosk":
            return self._vosk_starten()
        if anbieter not in ("groq", "openai", "server"):
            return {"fehler": "Unbekannte Auswahl."}
        text = self._config_lesen()["text"]
        zusatz = ""
        if anbieter == "server":
            url = (url or "").strip().rstrip("/")
            if not SERVER_URL.match(url):
                return {"fehler": "Bitte die Serveradresse eintragen (beginnt mit http:// oder https://)."}
            verstanden, fehler, satz = self._stt_testen(url)
            if verstanden is None:
                return {"fehler": fehler}
            if satz:
                zusatz = f" Testsatz „{satz}“ verstanden als „{verstanden}“."
            text = yaml_wert_setzen(text, "stt", "server_url", url)
        else:
            name = f"{anbieter.upper()}_API_KEY"
            if not self._schluessel(name):
                return {"fehler": f"Der {name} fehlt – bitte erst bei den Schlüsseln eintragen."}
        text = yaml_wert_setzen(text, "stt", "anbieter", anbieter)
        namen = {"groq": "Groq", "openai": "OpenAI", "server": "Eigener Server"}
        erwartet = {"stt.anbieter": anbieter, **({"stt.server_url": url} if anbieter == "server" else {})}
        ergebnis = self._speichern_und_neustarten(text, namen[anbieter], erwartet)
        if "hinweis" in ergebnis:
            ergebnis["hinweis"] += zusatz
        return ergebnis

    # ------------------------------------------------------------ Vosk (Spracherkennung auf dem Pi)

    def _vosk_starten(self) -> dict:
        with self._lock:
            if self.auftrag and not self.auftrag.get("fertig"):
                return {"fehler": "Es läuft schon ein Download."}
            self.auftrag = {"art": "stt", "id": "vosk", "geladen": 0, "gesamt": 0, "fertig": False, "datei": ""}
        self._abbrechen.clear()
        threading.Thread(target=self._vosk_einrichten, daemon=True, name="vosk").start()
        return {"ok": True, "laeuft": True}

    def _vosk_herunterladen(self, ziel: Path):
        ziel.parent.mkdir(parents=True, exist_ok=True)
        archiv = ziel.parent / "vosk-de.zip"

        def melden(geladen, gesamt):
            with self._lock:
                self.auftrag.update(geladen=geladen, gesamt=gesamt)

        try:
            _herunterladen(VOSK_URL, archiv, melden, self._abbrechen, self._oeffnen)
            with self._lock:
                self.auftrag.update(gesamt=0, text="Entpacke …")
            with tempfile.TemporaryDirectory(dir=ziel.parent) as tmp:
                with zipfile.ZipFile(archiv) as z:
                    z.extractall(tmp)
                modell = next((p.parent.parent for p in Path(tmp).rglob("final.mdl") if p.parent.name == "am"), None)
                if modell is None:
                    raise IOError("im Archiv steckt kein Vosk-Modell")
                shutil.rmtree(ziel, ignore_errors=True)
                modell.rename(ziel)
        finally:
            archiv.unlink(missing_ok=True)
            archiv.with_name(archiv.name + ".part").unlink(missing_ok=True)

    def _vosk_einrichten(self):
        try:
            ordner = self.basis / VOSK_ORDNER
            if not (ordner / "am" / "final.mdl").is_file():
                self._vosk_herunterladen(ordner)
            with self._lock:
                self.auftrag.update(gesamt=0, text="Teste Vosk …")
            wav, satz = self._testaufnahme()
            verstanden, fehler, sekunden = self._vosk_lauf(ordner, wav)
            if verstanden is None:
                ergebnis = {"fehler": fehler}
            else:
                text = yaml_wert_setzen(self._config_lesen()["text"], "stt", "anbieter", "vosk")
                ergebnis = self._speichern_und_neustarten(text, "Vosk auf dem Pi")
                if satz and "hinweis" in ergebnis:
                    dauer = f"{sekunden:.1f}".replace(".", ",")
                    ergebnis["hinweis"] += f" Testsatz „{satz}“ verstanden als „{verstanden}“ (in {dauer} s)."
        except InterruptedError:
            ergebnis = {"fehler": "Download abgebrochen."}
        except Exception as e:  # noqa: BLE001
            log.warning("Vosk einrichten fehlgeschlagen", exc_info=True)
            ergebnis = {"fehler": f"Vosk ließ sich nicht einrichten: {e}"}
        with self._lock:
            self.auftrag.update(fertig=True, **ergebnis)

    def _vosk_subprozess(self, ordner: Path, wav: bytes):
        try:
            r = subprocess.run([sys.executable, "-m", "assistent.web.probe", "--vosk", str(ordner)],
                               input=wav, capture_output=True, timeout=300, cwd=self.basis)
        except (OSError, subprocess.TimeoutExpired) as e:
            return None, str(e), 0.0
        if r.returncode == -9:
            return None, "Für Vosk hat der Speicher nicht gereicht. Es bleibt bei der bisherigen Erkennung.", 0.0
        ausgabe = r.stderr.decode(errors="replace")
        if "No module named 'vosk'" in ausgabe:
            return None, "Das Paket vosk fehlt. Auf dem Pi: .venv/bin/pip install -r requirements.txt", 0.0
        try:
            d = json.loads(r.stdout.decode().strip().splitlines()[-1])
            return str(d["text"]), "", float(d["sekunden"])
        except (ValueError, KeyError, IndexError):
            return None, f"Vosk-Test fehlgeschlagen: {ausgabe.strip()[-300:]}", 0.0

    # ------------------------------------------------------------ Sprachmodell

    def _schluessel(self, name: str) -> str:
        return self._env().get(name) or os.environ.get(name, "")

    def _modell_liste(self, gehirn: str, url: str) -> tuple[list[dict], str]:
        """Fragt Anthropic bzw. den eigenen Server nach seinen Modellen. → (Liste, Grund, falls es nicht ging)"""
        kopf = {"User-Agent": "wohnzimmer-assistent"}
        if gehirn == "claude":
            ersatz = [{"id": k, "titel": v} for k, v in CLAUDE_OFFLINE.items()]
            schluessel = self._schluessel("ANTHROPIC_API_KEY")
            if not schluessel:
                return ersatz, "ANTHROPIC_API_KEY fehlt – bitte unten bei den Schlüsseln eintragen."
            adresse = ANTHROPIC_MODELLE
            kopf.update({"x-api-key": schluessel, "anthropic-version": "2023-06-01"})
        elif gehirn == "openai":
            ersatz = [{"id": k, "titel": k} for k in OPENAI_OFFLINE]
            schluessel = self._schluessel("OPENAI_API_KEY")
            if not schluessel:
                return ersatz, "OPENAI_API_KEY fehlt – bitte unten bei den Schlüsseln eintragen."
            adresse = OPENAI_MODELLE
            kopf["Authorization"] = f"Bearer {schluessel}"
        else:
            ersatz = []
            if not SERVER_URL.match(url):
                return ersatz, "Bitte die Serveradresse eintragen (beginnt mit http:// oder https://)."
            adresse = url + "/models"
            schluessel = self._schluessel("LOKAL_API_KEY")
            if schluessel:
                kopf["Authorization"] = f"Bearer {schluessel}"
        try:
            with self._oeffnen(urllib.request.Request(adresse, headers=kopf), timeout=8) as r:
                daten = json.loads(r.read())["data"]
            liste = [{"id": str(m["id"]), "titel": str(m.get("display_name") or m["id"])}
                     for m in daten if MODELL_NAME.match(str(m["id"]))]
            if gehirn == "openai":
                liste = sorted((m for m in liste if OPENAI_CHAT.match(m["id"]) and not OPENAI_KEIN_CHAT.search(m["id"])),
                               key=lambda m: m["id"])
        except Exception as e:  # noqa: BLE001
            log.info("Modellliste von %s nicht abrufbar: %s", adresse, e)
            return ersatz, f"Modellliste nicht abrufbar ({e})."
        return (liste, "") if liste else (ersatz, "Es wurden keine Modelle gemeldet.")

    def aktives_gehirn(self) -> str:
        """Der eingestellte Anbieter: claude, lokal oder openai (wie gehirn_erstellen)."""
        g = self._aktuell().get("gehirn")
        return g if g in ("lokal", "openai") else "claude"

    def sprachmodell(self, gehirn: str = "", url: str = "") -> dict:
        """Aktuelle Einstellung und Auswahlliste – für gehirn/url oder, wenn leer, für das Eingestellte."""
        cfg = self._aktuell()
        aktiv = self.aktives_gehirn()
        eingestellt = str(cfg["lokal"].get("url") or "").rstrip("/")
        gehirn = gehirn if gehirn in ("claude", "lokal", "openai") else aktiv
        url = (url or "").strip().rstrip("/") or eingestellt
        liste, hinweis = self._modell_liste(gehirn, url)
        modell = str(cfg[gehirn].get("modell") or "")
        if gehirn == "lokal" and url != eingestellt:
            # Anderer Server: dessen Modelle, nicht das alte hineinmischen. Bietet er das bisherige an oder liefert
            # (noch) keine Liste, bleibt es gewählt – sonst ginge die neue Adresse beim Speichern verloren, weil
            # ohne Modell nichts als geändert gilt.
            if liste and not any(x["id"] == modell for x in liste):
                modell = liste[0]["id"]
        if modell and not any(x["id"] == modell for x in liste):
            liste = [{"id": modell, "titel": modell}] + liste
        return {"aktiv": {"gehirn": aktiv, "modell": str(cfg[aktiv].get("modell") or ""), "url": eingestellt},
                "gehirn": gehirn, "url": url, "modell": modell, "liste": liste, "hinweis": hinweis}

    def sprachmodell_anwenden(self, gehirn: str, modell: str, url: str = "", neustart: bool = True) -> dict:
        self._neustart = neustart
        modell, url = (modell or "").strip(), (url or "").strip().rstrip("/")
        if gehirn not in ("claude", "lokal", "openai"):
            return {"fehler": "Unbekannte Auswahl."}
        if not MODELL_NAME.match(modell):
            return {"fehler": "Bitte ein Modell wählen oder eintragen."}
        cfg = self._aktuell()
        text = self._config_lesen()["text"]
        warnung = ""
        if gehirn == "claude":
            if not self._schluessel("ANTHROPIC_API_KEY"):
                return {"fehler": "Für Claude fehlt der ANTHROPIC_API_KEY – bitte erst bei den Schlüsseln eintragen."}
        elif gehirn == "openai":
            if not self._schluessel("OPENAI_API_KEY"):
                return {"fehler": "Für OpenAI fehlt der OPENAI_API_KEY – bitte erst bei den Schlüsseln eintragen."}
        else:
            eingestellt = str(cfg["lokal"].get("url") or "").rstrip("/")
            url = url or eingestellt
            if not SERVER_URL.match(url):
                return {"fehler": "Bitte die Serveradresse eintragen (beginnt mit http:// oder https://)."}
            if url != eingestellt:
                text = yaml_wert_setzen(text, "lokal", "url", url)
            if self._modell_liste("lokal", url)[1]:
                warnung = " Achtung: Der Server hat gerade keine Modellliste geliefert – Adresse prüfen."
        text = yaml_wert_setzen(text, gehirn, "modell", modell)
        text = yaml_oben_setzen(text, "gehirn", gehirn)
        erwartet = {"gehirn": gehirn, f"{gehirn}.modell": modell}
        if gehirn == "lokal":
            erwartet["lokal.url"] = url
        ergebnis = self._speichern_und_neustarten(text, modell, erwartet)
        if "hinweis" in ergebnis:
            ergebnis["hinweis"] += warnung
        return ergebnis

    # ------------------------------------------------------------ Probehören

    def probe(self, stimme: str, text: str, url: str = "") -> tuple[bytes | None, str]:
        if str(stimme).startswith(SPRACHSERVER):
            if stimme[len(SPRACHSERVER):] not in PHONON_STIMMEN:
                return None, "Unbekannte Stimme."
            url = (url or str(self._aktuell()["tts"].get("server_url") or "")).strip().rstrip("/")
            if not SERVER_URL.match(url):
                return None, "Bitte die Serveradresse eintragen (beginnt mit http:// oder https://)."
            text = (text or "").strip()[:200] or "Hallo, so klinge ich. Was kann ich für dich tun?"
            return self._server_anfrage(url, stimme[len(SPRACHSERVER):], text)
        if str(stimme).startswith(ELEVENLABS):
            if not ELEVENLABS_ID.match(stimme[len(ELEVENLABS):]):
                return None, "Unbekannte Stimme."
            text = (text or "").strip()[:200] or "Hallo, so klinge ich. Was kann ich für dich tun?"
            return self._elevenlabs_lauf(stimme[len(ELEVENLABS):], text)
        if str(stimme).startswith(GRADIUM):
            if not GRADIUM_ID.match(stimme[len(GRADIUM):]):
                return None, "Unbekannte Stimme."
            text = (text or "").strip()[:200] or "Hallo, so klinge ich. Was kann ich für dich tun?"
            return self._gradium_lauf(stimme[len(GRADIUM):], text)
        if str(stimme).startswith(PHONON):
            if stimme[len(PHONON):] not in PHONON_STIMMEN:
                return None, "Unbekannte Stimme."
            text = (text or "").strip()[:200] or "Hallo, so klinge ich. Was kann ich für dich tun?"
            return self._phonon_lauf(stimme[len(PHONON):], text)[:2]
        if not STIMME_NAME.match(stimme or "") or not (self.stimmen_ordner / f"{stimme}.onnx").exists():
            return None, "Stimme nicht installiert."
        text = (text or "").strip()[:200] or "Hallo, so klinge ich. Was kann ich für dich tun?"
        return self._probe_lauf(stimme, text)

    def _probe_subprozess(self, stimme: str, text: str) -> tuple[bytes | None, str]:
        try:
            r = subprocess.run([sys.executable, "-m", "assistent.web.probe", str(self.stimmen_ordner), stimme],
                               input=text.encode(), capture_output=True, timeout=120, cwd=self.basis)
        except (OSError, subprocess.TimeoutExpired) as e:
            return None, str(e)
        if r.returncode != 0 or not r.stdout.startswith(b"RIFF"):
            return None, r.stderr.decode(errors="replace")[-300:]
        return r.stdout, ""
