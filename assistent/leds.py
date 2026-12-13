"""LED-Ring des reSpeaker XVF3800 über USB-Steuerbefehle.

Befehlsnummern aus Seeeds xvf_host.py (Ressource 20 = LED):
LED_EFFECT (cmd 12, uint8): 0 aus, 1 atmen, 2 Regenbogen, 3 Einzelfarbe, 4 Richtung (DOA), 5 Ring
LED_BRIGHTNESS (cmd 13, uint8), LED_SPEED (cmd 15, uint8), LED_COLOR (cmd 16, uint32 0xRRGGBB)
"""
from __future__ import annotations

import logging
import struct
import threading

log = logging.getLogger(__name__)

VID, PID = 0x2886, 0x001A
RES_LED = 20
CMD_EFFECT, CMD_HELLIGKEIT, CMD_TEMPO, CMD_FARBE = 12, 13, 15, 16

ZUSTAENDE = {
    #            Effekt, Farbe,    Tempo
    "bereit":    (0, 0x000000, 0),
    "zuhoeren":  (4, 0x0050FF, 0),   # Richtungsanzeige: leuchtet zur sprechenden Person
    "denken":    (1, 0x8A2BE2, 3),   # violett atmend
    "sprechen":  (3, 0x00C8A0, 0),   # türkis
    "fehler":    (3, 0xFF0000, 0),
    "stumm":     (3, 0xFF2000, 0),
}


class Leds:
    def __init__(self, aktiv: bool = True, helligkeit: int = 60):
        self.dev = None
        self._lock = threading.Lock()
        self._zustand = None
        if not aktiv:
            return
        try:
            import usb.core

            self.dev = usb.core.find(idVendor=VID, idProduct=PID)
            if self.dev is None:
                log.warning("reSpeaker XVF3800 für LED-Steuerung nicht gefunden – LEDs aus.")
                return
            self._schreiben(CMD_HELLIGKEIT, struct.pack("B", max(0, min(255, helligkeit))))
            self.setzen("bereit")
        except Exception as e:  # noqa: BLE001
            log.warning("LED-Steuerung nicht verfügbar (%s). udev-Regel installiert?", e)
            self.dev = None

    def _schreiben(self, cmd: int, nutzlast: bytes):
        import usb.util

        self.dev.ctrl_transfer(
            usb.util.CTRL_OUT | usb.util.CTRL_TYPE_VENDOR | usb.util.CTRL_RECIPIENT_DEVICE,
            0, cmd, RES_LED, nutzlast, 1000,
        )

    def setzen(self, zustand: str):
        if not self.dev or zustand == self._zustand or zustand not in ZUSTAENDE:
            return
        effekt, farbe, tempo = ZUSTAENDE[zustand]
        with self._lock:
            try:
                if effekt in (1, 3):
                    self._schreiben(CMD_FARBE, struct.pack("<I", farbe))
                if tempo:
                    self._schreiben(CMD_TEMPO, struct.pack("B", tempo))
                self._schreiben(CMD_EFFECT, struct.pack("B", effekt))
                self._zustand = zustand
            except Exception as e:  # noqa: BLE001
                log.debug("LED-Befehl fehlgeschlagen: %s", e)
