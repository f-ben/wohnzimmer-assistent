# Audio und Bluetooth

## Zwei Betriebsarten

| | `audio.system: alsa` (nach install.sh) | `audio.system: pipewire` (nach pipewire_einrichten.sh) |
|---|---|---|
| Ausgabe | feste Karte aus `~/.asoundrc` | wählbar: USB-Lautsprecher, HDMI, **Bluetooth-Boxen** |
| Handy als Quelle | nein (bzw. veraltet über bluez-alsa) | ja, wird mit dem Assistenten gemischt |
| Konfiguration | `~/.asoundrc` mit `speexrate_medium` | WirePlumber, Auswahl in `daten/ausgabe.json` |

## Mikrofon und Resampling

Mikros liefern oft 44,1/48 kHz, Wake Word und VAD brauchen 16 kHz. Der Standard-Resampler von ALSA (linear)
verschmiert die Sprache – Wake-Word-Scores waren damit deutlich schlechter. `install.sh` setzt deshalb
`defaults.pcm.rate_converter "speexrate_medium"` (Paket `libasound2-plugins`). Prüfen mit `--test-mikro`:
Wake Word sagen, der Score sollte nahe 1,0 gehen.

## Halbduplex (Mikro ohne Echounterdrückung)

Ohne AEC (Tascam, die meisten USB-Mikros) hört das Mikro die eigene Antwort und kann sich selbst auslösen.
`audio.halbduplex: true` macht das Mikro taub, **solange Sprache läuft** plus Nachlauf
(`halbduplex_nachlauf_s`, bei BT-Boxen `halbduplex_nachlauf_bt_s` wegen der Funkverzögerung).
Kurze Signaltöne (Zuhör-Piep) machen es **nicht** taub – sonst würden die ersten Wörter nach dem Wake Word fehlen.
Nachteil: Unterbrechen per Wake Word während einer Antwort geht nicht. Mit der XVF3800 (AEC) `halbduplex: false`.

## PipeWire einrichten

```bash
./pipewire_einrichten.sh
```

Was passiert (Details in INSTALLATION.md, Schritt 9): bluez-alsa wird abgeschaltet und maskiert; BlueZ meldet
sich als Lautsprecher (Class `0x240414`, `JustWorksRepairing = always`); `bt-agent` (bluez-tools) erlaubt
Kopplung ohne PIN – aber **nur im Kopplungsfenster**; PipeWire läuft per `loginctl enable-linger` ohne
Anmeldung; WirePlumber bekommt `monitor.bluez.seat-monitoring = disabled` und nur A2DP-Rollen; die Dienste
`assistent` und `assistent-web` bekommen `XDG_RUNTIME_DIR=/run/user/<uid>` per Drop-in.

Kontrolle:

```bash
wpctl status                 # * markiert die Standard-Ausgabe/-Eingabe
systemctl --user status pipewire wireplumber
journalctl --user -u wireplumber -f
```

## Bluetooth-Box als Ausgabe

- **Webinterface → Bluetooth → Ausgabe**: gekoppelte Boxen und lokale Ausgaben, „Hierüber spielen“.
  „Neue Box suchen“ (Box muss blinken/koppelbereit sein) → „Koppeln und spielen“.
- **Per Sprache**: „Spiel über die Soundcore“ (bekannte Box) oder „Kopple die neue Box“ (sucht ~12 s).
- Beim Verbinden wartet der Pi bis zu 20 s. Klappt es nicht, sagt die Meldung genauer, woran es liegt
  (nicht gekoppelt / Box antwortet nicht – evtl. ist ein Handy mit ihr verbunden / kein A2DP / kein PipeWire-Knoten).
- **Wachhund** (alle 30 s): Ist die gewählte Box aus, läuft der Ton über den USB-Lautsprecher; kommt sie wieder,
  wird sie neu verbunden und wieder Standard.
- Viele Boxen lassen sich nur mit **einem** Gerät gleichzeitig verbinden: Handy vorher von der Box trennen.
- WLAN auf **5 GHz**: 2,4-GHz-WLAN und Bluetooth stören sich auf dem CM4 gegenseitig (Aussetzer).

## Handy als Musikquelle

„Alexa, Bluetooth koppeln“ (oder Webinterface → Kopplung starten) macht das Gerät `bluetooth.kopplung_s`
Sekunden lang als „Wohnzimmer-Assistent“ sichtbar. Neue Geräte werden automatisch vertraut, danach schließt das
Fenster. Die Musik läuft über die gewählte Ausgabe. Solange der Assistent zuhört oder spricht, wird die
Handy-Musik per AVRCP pausiert und danach fortgesetzt (`bluetooth.musik_pausieren`).

Handy-Kopplung (Gerät ist **Empfänger**) und Box-Kopplung (Gerät ist **Sender**) sind zwei verschiedene Dinge –
im Webinterface sind gekoppelte Geräte mit „Box“ bzw. „Handy“ markiert.

## Bekannte Eigenheiten

- `bluetoothctl` ist auf manchen Pi-Images instabil (Segfault direkt nach dem Neustart des Bluetooth-Dienstes).
  `pipewire_einrichten.sh` nutzt deshalb `busctl` (D-Bus) zum Einschalten des Adapters. Stürzt `bluetoothctl`
  auch im Betrieb ab, sollte die Steuerung in `bt.py`/`audioweg.py` komplett auf D-Bus umgestellt werden
  (siehe OFFENE_PUNKTE.md).
- Nach `pipewire_einrichten.sh` **keine** `~/.asoundrc` mehr anlegen – sie würde PipeWire umgehen.
  `install.sh` lässt sie in diesem Fall in Ruhe.
- Die alten Skripte `bluetooth.sh` (Box über bluez-alsa) und `bt_empfaenger.sh` (Handy über bluez-alsa + dmix)
  sind überholt.
