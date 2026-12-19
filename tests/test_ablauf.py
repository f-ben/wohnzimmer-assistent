"""Ablauftest der Hauptschleife mit simulierter Hardware."""
from __future__ import annotations

import queue
import threading
import time

import numpy as np

from assistent.__main__ import Assistent
from assistent.config import STANDARD, _mischen
from assistent.hoeren import Aufnahme
from assistent.sprechen import Stimme
from tests.test_logik import _frames, _vokal


class FakeLautsprecher:
    def __init__(self):
        self.lautstaerke = 70
        self.gespielt = []
        self._bis = 0.0
        self._lock = threading.Lock()

    def abspielen(self, audio, sprache=True):
        with self._lock:
            self.gespielt.append(len(audio))
            self._bis = max(self._bis, time.monotonic()) + 0.05

    def stop(self):
        self._bis = 0.0

    def beschaeftigt(self):
        return time.monotonic() < self._bis


class FakeTTS:
    rate = 22050

    def __init__(self):
        self.texte = []

    def synthetisieren(self, text):
        self.texte.append(text)
        return np.zeros(100, dtype=np.float32)


class FakeMikro:
    def __init__(self, frames):
        self.q = queue.Queue()
        for f in frames:
            self.q.put(f)

    def lesen(self, timeout=0.3):
        try:
            return self.q.get(timeout=0.02)
        except queue.Empty:
            time.sleep(0.01)
            return None

    def leeren(self):
        pass

    def start(self):
        pass


class FakeWake:
    def __init__(self, ausloesen_bei):
        self.n = 0
        self.ausloesen_bei = set(ausloesen_bei)

    def erkannt(self, frame):
        self.n += 1
        return self.n in self.ausloesen_bei

    def zuruecksetzen(self):
        pass


class FakeSTT:
    def __init__(self, texte):
        self.texte = list(texte)

    def transkribieren(self, pcm):
        assert len(pcm) > 16000
        return self.texte.pop(0) if self.texte else ""


class FakeGehirn:
    def __init__(self):
        self.fragen_liste = []

    def fragen(self, text, bei_text, abbruch=None):
        self.fragen_liste.append(text)
        antwort = "Es ist halb drei. Brauchst du noch etwas?"
        for wort in antwort.split(" "):
            bei_text(wort + " ")
        return antwort


class FakeLeds:
    def __init__(self):
        self.verlauf = []

    def setzen(self, z):
        if not self.verlauf or self.verlauf[-1] != z:
            self.verlauf.append(z)


def baue(frames, wake_bei, stt_texte, nachfrage_s=0.6):
    cfg = _mischen(STANDARD, {"aufnahme": {"nachfrage_s": nachfrage_s, "start_timeout_s": 2,
                                           "nachfrage_modus": "aktion"},
                              "tts": {"fuellsatz": ""}})   # sonst steht der vorab gerechnete Füllsatz in tts.texte
    a = Assistent.__new__(Assistent)
    a.cfg = cfg
    a.leds = FakeLeds()
    a.tts = FakeTTS()
    a.lautsprecher = FakeLautsprecher()
    a.stimme = Stimme(a.tts, a.lautsprecher, beim_sprechen=lambda: a.leds.setzen("sprechen"))
    a.gehirn = FakeGehirn()
    a.stt = FakeSTT(stt_texte)
    a.wakeword = FakeWake(wake_bei)
    a.aufnahme = Aufnahme(1, 800, 15)
    a.mikro = FakeMikro(frames)
    a.zustand = "bereit"
    a.arbeiter = None
    a.abbruch = threading.Event()
    a.nachfrage_erlaubt = False
    a.laeuft = True
    return a


def laufen_lassen(a, sekunden):
    t = threading.Thread(target=a.starten, daemon=True)
    t.start()
    time.sleep(sekunden)
    a.laeuft = False
    t.join(2)


def test_frage_antwort_und_nachfrage():
    stille = np.zeros(1280 * 10, dtype=np.int16)
    signal = np.concatenate([stille, _vokal(1.6), stille, stille, stille])
    a = baue(_frames(signal), wake_bei=[3], stt_texte=["Wie spät ist es?"])
    laufen_lassen(a, 4.0)
    assert a.gehirn.fragen_liste == ["Wie spät ist es?"]
    assert a.tts.texte == ["Es ist halb drei.", "Brauchst du noch etwas?"]
    # Wake → zuhören → denken → sprechen → Nachfrage-Fenster → bereit
    assert a.leds.verlauf[:5] == ["zuhoeren", "denken", "sprechen", "zuhoeren", "bereit"]
    assert a.zustand == "bereit"


def test_stoppwoerter_auch_wiederholt_aber_keine_befehle():
    from assistent.__main__ import STOPPWOERTER

    for text in ["Stopp", "Stop!", "Stopp, stopp.", "Stopp jetzt!", "Bitte aufhören", "Sei still", "Danke dir"]:
        assert STOPPWOERTER.match(text), text
    for text in ["Stopp die Musik", "Stopp den Timer", "Halt mal die Heizung an", "Danke, und wie spät ist es?"]:
        assert not STOPPWOERTER.match(text), text


def test_nach_abbruch_wird_nichts_mehr_gesprochen():
    a = baue([], wake_bei=[], stt_texte=["Erzähl mir was"])
    abbruch = threading.Event()

    class AbbruchGehirn:
        def fragen(self, text, bei_text, abbruch=None):
            abbruch.set()                              # "Stopp", während die Antwort entsteht
            bei_text("Das darf keiner mehr hören. ")
            return "Das darf keiner mehr hören."

    a.gehirn = AbbruchGehirn()
    a._durchgang(np.zeros(32000, dtype=np.int16), abbruch)
    time.sleep(0.2)
    assert a.tts.texte == [] and not a.nachfrage_erlaubt


def test_stoppwort_fragt_claude_nicht():
    stille = np.zeros(1280 * 10, dtype=np.int16)
    signal = np.concatenate([stille, _vokal(1.6), stille, stille])
    a = baue(_frames(signal), wake_bei=[3], stt_texte=["Danke."])
    laufen_lassen(a, 3.0)
    assert a.gehirn.fragen_liste == []
    assert a.zustand == "bereit"


class LangsamesGehirn(FakeGehirn):
    def fragen(self, text, bei_text, abbruch=None):
        self.fragen_liste.append(text)
        for i in range(40):
            if abbruch is not None and abbruch.is_set():
                return "abgebrochen"
            bei_text(f"Satz Nummer {i} kommt jetzt. ")
            time.sleep(0.05)
        return "fertig"


def test_wake_word_unterbricht_antwort():
    stille = np.zeros(1280 * 10, dtype=np.int16)
    signal = np.concatenate([stille, _vokal(1.6), stille] + [stille] * 6)
    a = baue(_frames(signal), wake_bei=[3, 45], stt_texte=["Erzähl was", ""], nachfrage_s=0)
    a.gehirn = LangsamesGehirn()
    laufen_lassen(a, 5.0)
    assert a.gehirn.fragen_liste == ["Erzähl was"]
    assert a.abbruch.is_set() or a.zustand == "bereit"
    assert len(a.tts.texte) < 40
    assert a.leds.verlauf.count("zuhoeren") >= 2


class EchtzeitMikro(FakeMikro):
    """Liefert Frames im echten 80-ms-Takt, wie ein Mikrofon."""

    def lesen(self, timeout=0.3):
        time.sleep(0.08)
        try:
            return self.q.get_nowait()
        except queue.Empty:
            return None


def test_halbduplex_mikrofon_taub_waehrend_ausgabe():
    stille = np.zeros(1280 * 10, dtype=np.int16)
    signal = np.concatenate([stille, _vokal(1.6), stille] + [stille] * 6)
    a = baue(_frames(signal), wake_bei=[3, 20], stt_texte=["Erzähl was"], nachfrage_s=0)
    a.cfg["audio"]["halbduplex"] = True
    a._stumm_bis = 0.0
    a.mikro = EchtzeitMikro(_frames(signal))
    a.gehirn = LangsamesGehirn()
    laufen_lassen(a, 7.0)
    # Das zweite Wake Word fiele mitten in die Antwort: im Halbduplex wird es nicht gehört.
    assert len(a.tts.texte) == 40
    assert not a.abbruch.is_set()


class FakeWerkzeuge:
    aktion_ausgefuehrt = False


class BefehlsGehirn(FakeGehirn):
    """Schaltet das Licht (Aktion) und bestätigt ohne Frage."""
    def __init__(self, werkzeuge):
        super().__init__()
        self.werkzeuge = werkzeuge

    def fragen(self, text, bei_text, abbruch=None):
        self.fragen_liste.append(text)
        self.werkzeuge.aktion_ausgefuehrt = True
        bei_text("Erledigt, Licht ist an.")
        return "Erledigt, Licht ist an."


class WissensGehirn(FakeGehirn):
    def fragen(self, text, bei_text, abbruch=None):
        self.fragen_liste.append(text)
        bei_text("Die Zugspitze ist 2962 Meter hoch.")
        return "Die Zugspitze ist 2962 Meter hoch."


def test_nach_befehl_kein_weiteres_zuhoeren():
    stille = np.zeros(1280 * 10, dtype=np.int16)
    signal = np.concatenate([stille, _vokal(1.6), stille, stille, stille])
    a = baue(_frames(signal), wake_bei=[3], stt_texte=["Mach das Licht an"])
    a.werkzeuge = FakeWerkzeuge()
    a.gehirn = BefehlsGehirn(a.werkzeuge)
    laufen_lassen(a, 4.0)
    assert a.gehirn.fragen_liste == ["Mach das Licht an"]
    assert a.leds.verlauf[:4] == ["zuhoeren", "denken", "sprechen", "bereit"]
    assert "zuhoeren" not in a.leds.verlauf[1:]


def test_nach_wissensantwort_weiter_zuhoeren():
    stille = np.zeros(1280 * 10, dtype=np.int16)
    signal = np.concatenate([stille, _vokal(1.6), stille, stille, stille])
    a = baue(_frames(signal), wake_bei=[3], stt_texte=["Wie hoch ist die Zugspitze?"])
    a.werkzeuge = FakeWerkzeuge()
    a.gehirn = WissensGehirn()
    laufen_lassen(a, 4.0)
    assert a.leds.verlauf[:5] == ["zuhoeren", "denken", "sprechen", "zuhoeren", "bereit"]


def test_nachfrage_modus():
    from assistent.__main__ import nachfrage_noetig
    assert nachfrage_noetig("Die Zugspitze ist 2962 Meter hoch.", "aktion", aktion=False)
    assert not nachfrage_noetig("Erledigt, Licht ist aus.", "aktion", aktion=True)
    assert nachfrage_noetig("Welches Zimmer meinst du?", "aktion", aktion=True)
    assert nachfrage_noetig('Meinst du „Wohnzimmer?“', "frage")
    assert not nachfrage_noetig("Erledigt, Licht ist aus.", "frage")
    assert not nachfrage_noetig("", "immer")
    assert nachfrage_noetig("Erledigt.", "immer")
    assert not nachfrage_noetig("Welches Zimmer?", "aus")


def test_werkzeuge_merken_aktion():
    from assistent.config import STANDARD, _mischen
    from assistent.werkzeuge import Werkzeuge
    import tempfile
    cfg = _mischen(STANDARD, {"daten_ordner": tempfile.mkdtemp()})
    w = Werkzeuge(cfg, ansage=lambda t: None)
    w.ausfuehren("timer_auflisten", {})
    assert not w.aktion_ausgefuehrt
    w.ausfuehren("notiz_merken", {"text": "Milch kaufen"})
    assert w.aktion_ausgefuehrt
    w.aktion_ausgefuehrt = False
    w._ha = lambda *a, **k: {"response": {"response_type": "query_answer",
                                          "speech": {"plain": {"speech": "21 Grad"}}}}
    w.ausfuehren("smarthome_befehl", {"befehl": "Wie warm ist es?"})
    assert not w.aktion_ausgefuehrt
    w._ha = lambda *a, **k: {"response": {"response_type": "action_done",
                                          "speech": {"plain": {"speech": "Licht an"}}}}
    w.ausfuehren("smarthome_befehl", {"befehl": "Licht an"})
    assert w.aktion_ausgefuehrt


def _ende_ton_laenge(a):
    from assistent import audio as au
    return len(au.ton_ende(a.tts.rate))


def test_nachfrage_fenster_schliesst_hoerbar():
    """Nach einer Antwort ohne Rückmeldung: Fenster läuft ab → Ende-Ton, damit man weiß, dass das Mikro zu ist."""
    stille = np.zeros(1280 * 10, dtype=np.int16)
    signal = np.concatenate([stille, _vokal(1.6), stille, stille, stille])
    a = baue(_frames(signal), wake_bei=[3], stt_texte=["Wie hoch ist die Zugspitze?"])
    a.werkzeuge = FakeWerkzeuge()
    a.gehirn = WissensGehirn()
    laufen_lassen(a, 4.0)
    assert a.zustand == "bereit"
    assert a.lautsprecher.gespielt[-1] == _ende_ton_laenge(a)


def test_kurzes_geraeusch_im_nachfrage_fenster_startet_nichts():
    stille = np.zeros(1280 * 10, dtype=np.int16)
    klack = _vokal(0.12)                       # ein kurzer Laut, keine Sprache
    signal = np.concatenate([stille, _vokal(1.6), stille, stille[:1280 * 4], klack, stille, stille, stille])
    a = baue(_frames(signal), wake_bei=[3], stt_texte=["Wie hoch ist die Zugspitze?", "Halluzination"])
    a.werkzeuge = FakeWerkzeuge()
    a.gehirn = WissensGehirn()
    laufen_lassen(a, 5.0)
    assert a.gehirn.fragen_liste == ["Wie hoch ist die Zugspitze?"]
    assert a.zustand == "bereit"


def test_aufnahme_nur_geraeusch_ist_leer():
    from assistent.hoeren import Aufnahme
    auf = Aufnahme(2, 800, 15)
    auf.starten(5.0)
    stati = [auf.feed(f) for f in _frames(np.concatenate([_vokal(0.16), np.zeros(1280 * 15, dtype=np.int16)]))]
    assert "leer" in stati and "fertig" not in stati


def test_standard_nach_jeder_antwort_schluss():
    stille = np.zeros(1280 * 10, dtype=np.int16)
    signal = np.concatenate([stille, _vokal(1.6), stille, stille, stille])
    a = baue(_frames(signal), wake_bei=[3], stt_texte=["Wie spät ist es?"])
    a.cfg["aufnahme"]["nachfrage_modus"] = STANDARD["aufnahme"]["nachfrage_modus"]
    laufen_lassen(a, 4.0)
    assert STANDARD["aufnahme"]["nachfrage_modus"] == "aus"
    # Antwort endet sogar mit einer Frage – trotzdem kein weiteres Zuhören
    assert a.tts.texte[-1] == "Brauchst du noch etwas?"
    assert a.leds.verlauf[:4] == ["zuhoeren", "denken", "sprechen", "bereit"]


class MerkSTT(FakeSTT):
    def transkribieren(self, pcm):
        self.laenge_s = len(pcm) / 16000
        return super().transkribieren(pcm)


class LangerTonLautsprecher(FakeLautsprecher):
    """Signalton spielt 250 ms – wie der echte Zuhör-Ton."""

    def __init__(self):
        super().__init__()
        self._sprache_bis = 0.0

    def abspielen(self, audio, sprache=True):
        with self._lock:
            self.gespielt.append(len(audio))
            self._bis = max(self._bis, time.monotonic()) + (0.25 if not sprache else 0.05)
            if sprache:
                self._sprache_bis = self._bis

    def spricht(self):
        return time.monotonic() < self._sprache_bis


def test_halbduplex_direkt_nach_wakeword_geht_kein_wort_verloren():
    # "Alexa, mach das Licht an" in einem Atemzug: Sprache beginnt im Frame nach dem Wake Word,
    # also während der Zuhör-Ton läuft.
    stille = np.zeros(1280 * 4, dtype=np.int16)
    signal = np.concatenate([stille, _vokal(1.6), stille, stille, stille, stille])
    a = baue(_frames(signal), wake_bei=[4], stt_texte=["Mach das Licht an"], nachfrage_s=0)
    a.cfg["audio"]["halbduplex"] = True
    a.cfg["audio"]["halbduplex_nachlauf_s"] = 0.6
    a._stumm_bis = 0.0
    a.mikro = EchtzeitMikro(_frames(signal))
    a.lautsprecher = LangerTonLautsprecher()
    a.stimme.lautsprecher = a.lautsprecher
    a.stt = MerkSTT(["Mach das Licht an"])
    laufen_lassen(a, 5.0)
    assert a.gehirn.fragen_liste == ["Mach das Licht an"]
    # Die ganzen 1,6 s Sprache sind in der Aufnahme (früher fehlten Ton + Nachlauf + 4 Frames ≈ 1,1 s)
    assert a.stt.laenge_s >= 1.6



def test_wakeword_wird_aus_dem_text_entfernt():
    from assistent.__main__ import wakeword_entfernen as w

    assert w(" Alexa, wann wurde Michael Schumacher geboren?", "alexa") == "Wann wurde Michael Schumacher geboren?"
    assert w("Alexa wann wurde er geboren", "alexa") == "Wann wurde er geboren"
    assert w("Hey Jarvis, mach Licht an", "hey_jarvis") == "Mach Licht an"
    assert w("Jarvis mach Licht an", "hey_jarvis_v0.1") == "Mach Licht an"
    assert w("Hey Claude, wie spät ist es?", "/home/ben/modelle/hey_claude.onnx") == "Wie spät ist es?"
    assert w("Wann wurde Alexa gegründet?", "alexa") == "Wann wurde Alexa gegründet?"   # nur am Anfang
    assert w("Alexander der Große", "alexa") == "Alexander der Große"                  # kein Teilwort
    assert w("Alexa.", "alexa") == ""
    # Regression: Vosk/Parakeet schreiben "Hey Jarvis" als "hey jahr bis" – das stand dann in der Frage
    assert w("hey jahr bis erzähl mir was über michael schumacher", "hey_jarvis") == "Erzähl mir was über michael schumacher"
    assert w("Hei Jarwis, wie spät ist es", "hey_jarvis") == "Wie spät ist es"
    assert w("Jahr bis wann gilt das?", "hey_jarvis") == "Wann gilt das?"
    assert w("Jahresbilanz vorlesen", "hey_jarvis") == "Jahresbilanz vorlesen"          # kein Teilwort
    assert w("Ja wisst ihr was", "hey_jarvis") == "Ja wisst ihr was"
    # Gespräch per Wake Word: auch ähnlich klingende Verschreibungen weg (aus Bens Log)
    for roh, frage in [("herr jahres wie spät ist es", "Wie spät ist es"),
                       ("hey genres mach das licht im büro an", "Mach das licht im büro an"),
                       ("hey jahres wie wird das wetter morgen", "Wie wird das wetter morgen"),
                       ("Hallo Jarvis, wie spät?", "Wie spät?")]:
        assert w(roh, "hey_jarvis", unscharf=True) == frage
        assert w(roh, "hey_jarvis") != frage or roh.startswith("Hallo")   # ohne Wake Word (Nachfrage) bleibt es
    # Hat die Spracherkennung das Wake Word verschluckt, bleiben normale Satzanfänge stehen
    for frage in ["Wie spät ist es", "Wer war der erste Bundeskanzler", "Mach das Licht an", "Heute Abend wird es kalt",
                  "Erzähl mir einen Witz", "Jahresbilanz vorlesen", "Jetzt aber schnell", "Licht"]:
        assert w(frage, "hey_jarvis", unscharf=True) == frage


def test_spaet_erkanntes_wakeword_verliert_die_ersten_woerter_nicht():
    # "Alexa wann wurde …" in einem Atemzug; das Wake Word wird erst 0,8 s nach Sprachbeginn erkannt
    stille = np.zeros(1280 * 4, dtype=np.int16)
    signal = np.concatenate([stille, _vokal(2.4), stille, stille, stille, stille])
    a = baue(_frames(signal), wake_bei=[4 + 10], stt_texte=["Alexa wann wurde er geboren"], nachfrage_s=0)
    a.mikro = EchtzeitMikro(_frames(signal))
    a.stt = MerkSTT(["Alexa wann wurde er geboren"])
    a.cfg["wakeword"]["modell"] = "alexa"
    laufen_lassen(a, 5.0)
    assert a.gehirn.fragen_liste == ["Wann wurde er geboren"]
    # Aufnahme enthält auch die Sprache vor der Erkennung (gesamte 2,4 s)
    assert a.stt.laenge_s >= 2.4


def _aufnahme_mit_wake(vor, nach, start_timeout=3.0):
    from assistent.hoeren import Aufnahme

    auf = Aufnahme(2, 800, 15)
    auf.starten(start_timeout, ignorieren=4, vorlauf=_frames(vor))
    status, n = "aufnahme", 0
    for f in _frames(nach):
        status = auf.feed(f)
        n += 1
        if status != "aufnahme":
            break
    return auf, status, n


def test_wake_dann_pause_dann_befehl():
    # "Alexa" … Pause bis nach dem Piep (1,5 s) … "mach das Licht an"
    stille = np.zeros(1280, dtype=np.int16)
    vor = np.concatenate([stille] * 8 + [_vokal(0.5), stille, stille])
    nach = np.concatenate([stille] * 19 + [_vokal(1.2)] + [stille] * 15)
    auf, status, n = _aufnahme_mit_wake(vor, nach)
    assert status == "fertig"
    assert auf.nach_sprache_ms >= 1000            # der Befehl ist drin, nicht nach dem Piep abgebrochen
    assert n > 19 + 15                            # erst nach dem Befehl + Stille fertig


def test_wake_und_befehl_in_einem_atemzug_ohne_warten():
    # "Alexa, Licht an" komplett vor der Erkennung gesagt, danach Stille → nicht 3 s warten
    stille = np.zeros(1280, dtype=np.int16)
    vor = np.concatenate([stille] + [_vokal(1.3)] + [stille])
    nach = np.concatenate([stille] * 30)
    auf, status, n = _aufnahme_mit_wake(vor, nach)
    assert status == "fertig" and n <= 16         # Piep (4 Frames) + ~0,8 s Stille, kein Warten auf den Timeout


def test_nur_wakeword_ohne_befehl_laeuft_ab():
    stille = np.zeros(1280, dtype=np.int16)
    vor = np.concatenate([stille] * 8 + [_vokal(0.5), stille])
    auf, status, n = _aufnahme_mit_wake(vor, np.zeros(1280 * 8, dtype=np.int16), start_timeout=0.0)
    assert status == "timeout"


def test_bestaetigungston_statt_antwort():
    from assistent import audio as au

    a = baue([], wake_bei=[], stt_texte=["Mach das Licht an"])

    class TonGehirn:
        quittung = True

        def fragen(self, text, bei_text, abbruch=None):
            return ""

    a.gehirn = TonGehirn()
    a._durchgang(np.zeros(32000, dtype=np.int16), threading.Event())
    time.sleep(0.2)
    assert a.tts.texte == [] and not a.nachfrage_erlaubt
    assert a.lautsprecher.gespielt == [len(au.ton_bestaetigung(a.tts.rate))]
    assert a.letzte_antwort == "(Bestätigungston)"


def test_unscharf_nur_nach_dem_wake_word():
    """Nur ein per Wake Word gestartetes Gespräch beginnt sicher mit dem Wake Word – bei der Nachfrage nicht."""
    a = baue([], [], [])
    a._ton = lambda *x: None
    a._zuhoeren(nachfrage=False)
    assert a._mit_wakeword is True
    a._zuhoeren(nachfrage=True)
    assert a._mit_wakeword is False
    a._mit_wakeword = True
    a.stt = FakeSTT(["herr jahres wie spät ist es"])
    a._durchgang(np.zeros(20000, dtype=np.int16), threading.Event())
    assert a.gehirn.fragen_liste == ["Wie spät ist es"]
