# Offene Punkte und Ideen

Stand: Dezember 2026. Nichts davon ist umgesetzt, sofern nicht anders vermerkt.

## Als Nächstes

- **SearXNG auf dem Server** einrichten und `websuche.anbieter: "searxng, duckduckgo"` setzen –
  DuckDuckGo liefert immer wieder „No results found“. Anleitung: GEHIRN_UND_WEBSUCHE.md.
- **Kühlkörper** aufs CM4 (`throttled=0x80000`, ~69 °C im Leerlauf).
- **RAM im Betrieb messen**, wenn alles läuft (Assistent + Webinterface + PipeWire): `free -m`, `ps_mem`.
- **Bluetooth-Steuerung auf D-Bus umstellen** (`busctl` / `org.bluez` statt `bluetoothctl`), falls `bluetoothctl`
  im Betrieb abstürzt. Betroffen: `bt.py`, `audioweg.py` (Geräte, Kopplung, Verbinden, Info).

## Eigenes Wake Word „Hey Claude“

openWakeWord-Modelle lassen sich mit synthetischen Stimmen trainieren (offizielles Trainings-Notebook,
Piper-Stimmen für Beispielsätze, Negativ-Daten). Ergebnis `hey_claude.onnx` → im Webinterface hochladen.
Training braucht eine GPU (Colab oder eigener Rechner), nicht den Pi.

## Mikrofon

- **reSpeaker XVF3800** (AEC, Beamforming, LED-Ring) – Code ist vorbereitet (`kanal: 0`, `leds.py`), Gehäuse existiert.
- **INMP441 über I²S** als günstige Alternative – Plan: Overlay (`dtoverlay=googlevoicehat-soundcard` o. ä.),
  ALSA-Gerät mit 16/32-Bit-Umrechnung, Kanalwahl; weiterhin Halbduplex (keine AEC). Nicht umgesetzt.

## Funktionen

- Einkaufsliste: eigene Handy-App zum Abhaken im Laden (bis dahin: HA Companion-App).
- Lautstärke der Bluetooth-Box per Sprache über PipeWire (`wpctl set-volume`) statt nur Software-Pegel.
- Musik per Sprache steuern (AVRCP: weiter, zurück) – Pause/Fortsetzen gibt es schon.
- Mehrere Räume / mehrere Geräte mit gemeinsamem Server.

## Dokumentation

- Die frühere Bauanleitung (Claude-Dokument) beschreibt noch Pi 5, Claude als Gehirn und ALSA.
  Aktuell sind die Dateien in `docs/`.
