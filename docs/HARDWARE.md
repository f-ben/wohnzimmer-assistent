# Hardware

## Getestete Kombination (läuft so im Wohnzimmer)

| Teil | Modell | Hinweis |
|---|---|---|
| Rechner | Raspberry Pi **Compute Module 4, 1 GB RAM** | reicht, aber knapp: siehe „Speicher und Leistung“ |
| Trägerplatine | **Waveshare CM4-NANO** | USB-A, USB-C (Strom), WLAN/BT vom CM4 |
| Mikrofon | **Tascam DR-05X** per USB (Audio-Interface-Modus) | ALSA-Karte `Series`, Stereo, **keine Echounterdrückung** → `halbduplex: true` empfohlen |
| Lautsprecher | **Jabra Evolve 65** per USB | ALSA-Karte `J65` |
| Bluetooth-Box (optional) | z. B. **Anker Soundcore Boom 2** | über PipeWire wählbar, siehe AUDIO_UND_BLUETOOTH.md |
| Netzteil | 5 V / 3 A USB-C | Unterspannung zeigt `vcgencmd get_throttled` (Bit 0/16) |
| Server fürs Gehirn (optional) | eigener KI-Server, z. B. Basalt mit Qwen | OpenAI-kompatibel im LAN |

## Geplante „fertige“ Variante (Gehäuse dafür liegt unter `hardware/`)

| Teil | Modell | Warum |
|---|---|---|
| Mikrofon + LED-Ring | **Seeed reSpeaker XVF3800** (USB) | 4 Mikrofone, Beamforming, **Echounterdrückung** (AEC) – man kann ihn beim Sprechen unterbrechen; LED-Ring wird angesteuert (`leds.py`) |
| Lautsprecher | **Visaton FRS 5 X** (5 cm, 8 Ω) | in geschlossener Kammer, strahlt auf einen Schallkegel (Rundumklang) |
| Rechner | CM4 + CM4-NANO (flaches Gehäuse) oder Pi 5 (hohes Gehäuse) | |

Die XVF3800 ist teuer. Günstigere Ideen und ihre Grenzen:

- **Tascam / beliebiges USB-Mikro**: funktioniert, aber ohne AEC hört das Mikro die eigene Ausgabe →
  Halbduplex (Mikro ist taub, solange er spricht). Wake-Word-Fehlauslösungen sind häufiger.
- **INMP441 (I²S, MEMS)**: billig, aber ebenfalls ohne AEC und ohne Beamforming; braucht Overlay und eigenen
  Eingang – **noch nicht umgesetzt** (siehe OFFENE_PUNKTE.md).
- **Bluetooth-Headset als Mikro**: nur HFP mit 16 kHz und schlechter Qualität – nicht empfehlenswert.

## Speicher und Leistung (CM4 mit 1 GB)

Gemessen im Betrieb: ca. 650 MB belegt, ~240 MB verfügbar, Swap kaum genutzt.

- **Stimme**: Piper rechnet auf dem Pi. `…-high`-Stimmen sind auf dem CM4 **zu langsam**
  (gemessen: 21 s Rechenzeit für 5,6 s Sprache). `medium` geht, `low`/`x_low` ist am schnellsten.
  Im Log steht pro Satz `Sprachausgabe: X s gerechnet für Y s Ton` – X muss kleiner als Y sein.
- **Spracherkennung** läuft in der Cloud (Groq), lokal (`faster-whisper`) wäre auf dem CM4 sehr langsam.
- **Gehirn** läuft nie auf dem Pi, sondern bei Anthropic oder auf deinem Server.
- **SearXNG** gehört nicht auf den Pi (RAM), sondern auf den Server.

## Kühlung

Der CM4 hat ohne Kühlkörper schon im Leerlauf um 65–70 °C und erreicht unter Last die Temperaturgrenze
(`vcgencmd get_throttled` → `0x80000` = „Temperaturgrenze seit dem Start erreicht“). Im geschlossenen Gehäuse
unbedingt einen **Kühlkörper** aufs CM4 kleben; das flache Gehäuse belüftet die Elektronik über das Lochband im Deckel.

`vcgencmd get_throttled` lesen:

| Bit | Wert | Bedeutung |
|---|---|---|
| 0 / 16 | `0x1` / `0x10000` | Unterspannung jetzt / seit Start → Netzteil oder Kabel |
| 2 / 18 | `0x4` / `0x40000` | gedrosselt jetzt / seit Start |
| 3 / 19 | `0x8` / `0x80000` | Temperaturgrenze jetzt / seit Start → Kühlung |

## Audio-Kartennamen herausfinden

```bash
cat /proc/asound/cards
#  2 [Series ]: USB-Audio - DR Series      ← Tascam
#  3 [J65    ]: USB-Audio - Jabra EVOLVE 65
```

Der Name in eckigen Klammern kommt in `install.sh` als `EINGANG_KARTE` / `AUSGANG_KARTE`.

## Gehäuse

Zwei parametrische 3D-Druck-Gehäuse mit STL, Montageanleitung und Prüfskripten: [../hardware/README.md](../hardware/README.md).
