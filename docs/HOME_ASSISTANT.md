# Home Assistant

## Anbindung

1. In HA: Profil → Sicherheit → **Langlebiges Zugriffstoken** erstellen → in `.env` als `HA_TOKEN`.
2. `config.yaml`:
   ```yaml
   homeassistant:
     url: http://192.168.100.51:8123
     assist_agent: conversation.home_assistant
     ssl_pruefen: true          # false nur bei https mit selbst signiertem Zertifikat
   ```
3. Prüfen: `.venv/bin/python -m assistent --test-ha` (API, Anzahl Geräte, Bereiche, ein Assist-Test).

Ohne `url` und Token sind alle Smart-Home-Werkzeuge ausgeblendet.

## Zwei Wege zu steuern

**`smarthome_befehl` (erste Wahl)** – schickt einen klaren deutschen Satz an HA Assist
(`/api/conversation/process`). HA kennt Räume (Bereiche), Aliase und Gruppen. Was Assist sehen darf, legst du
in HA fest: **Einstellungen → Sprachassistenten → Entitäten freigeben**. Ergebnis kommt als
`action_done` / Fehler zurück; das Modell bestätigt knapp („Erledigt, Licht ist aus.“).

**`smarthome_geraete` + `smarthome_steuern`** – direkte Dienstaufrufe (`light.turn_on` mit `brightness_pct`,
`color_name` …) für Feinheiten, die Assist nicht kann. Hier gilt die Liste `erlaubte_domains`:

```yaml
  erlaubte_domains: [light, switch, cover, climate, fan, media_player, scene, script, sensor, binary_sensor]
```

Nur diese Domains werden aufgelistet und dürfen geschaltet werden (`sensor`, `binary_sensor` nur lesen).
Absichtlich **nicht** drin: `lock`, `alarm_control_panel`, `automation` – ein Hörfehler soll keine Tür öffnen.
Erweitern z. B. um `vacuum`, `input_boolean`, `button`.

`smarthome_steuern` nimmt ein oder mehrere Geräte in einem Aufruf (für „alle außer …“) und sieht vorher nach, ob es sie
gibt: Home Assistant übergeht unbekannte Kennungen still und meldet trotzdem Erfolg. Passt eine nicht, wird nichts
geschaltet. Nicht erreichbare Geräte werden ausgelassen und genannt.

**`erlaubte_domains` gilt seit dem 23.12.2026 auch für Sätze an Assist** (`smarthome_befehl`, auch geplante): Klingt der
Satz nach einer nicht erlaubten Geräteart („Schließ die Haustür auf“, „Alarmanlage aus“) oder nennt er ein nicht
erlaubtes Schloss beim Namen, geht er nicht an Home Assistant. Wer z. B. `climate` aus der Liste nimmt, sperrt damit die
Heizung per Sprache. Nachschauen („Ist die Haustür zu?“) bleibt möglich. Das ist eine Worterkennung
(`ASSIST_SPERREN` in `werkzeuge.py`): Zweitnamen (Aliase) aus Home Assistant kennt sie nicht. Sicher ausgeschlossen ist
ein Gerät nur, wenn es in Home Assistant für Sprachassistenten **nicht freigegeben** ist. Schaltet Assist trotzdem etwas
Fremdes, steht im Log `Assist hat Geräte außerhalb von erlaubte_domains geschaltet`.

Zeitversetzt: `aktion_planen` führt `smarthome_befehl`, `smarthome_steuern` oder `lautstaerke_setzen` später aus.

## Einkaufsliste

```yaml
einkaufsliste:
  quelle: auto                 # auto = HA, wenn eingerichtet, sonst daten/einkaufsliste.json
  entity: todo.einkaufsliste   # die To-do-Liste in HA (Name prüfen: Entwicklerwerkzeuge → Zustände)
```

Nutzt die `todo`-Dienste (`get_items` mit `return_response`, `add_item`, `update_item`, `remove_item`). Damit ist
die Liste auch in der **HA Companion-App** am Handy und lässt sich im Laden abhaken. Doppelte Artikel werden erkannt,
auch mit Mengenangabe („Äpfel“ steht als „Äpfel (säuerlich) (700 g)“ schon drauf). Links (z. B. zum Rezept) dürfen als
eigener Eintrag auf die Liste. Entfernen findet auch ungefähre Namen.

**Abhaken löscht nicht:** „Streich Milch“, Abhaken in der Handy-App oder im Widget setzt den Eintrag auf
*erledigt* (`completed`) – wie in der HA-App, dort steht er unter „Erledigt“. „Leere die Einkaufsliste“ hakt alles ab.
Wird ein erledigter Artikel wieder hinzugefügt, holt der Assistent ihn zurück, statt ihn doppelt anzulegen. Ganz
gelöscht (`remove_item`) wird nur über die Handy-App (✕ bei „Erledigte anzeigen“, „Alle löschen“) oder in HA selbst.
Die lokale Liste (`daten/einkaufsliste.json`) verhält sich genauso. Gibt HA einen Fehler zurück, steht der HA-Text im Log
(z. B. 500 bei falscher Entity).

## „Kann ich jetzt Wäsche waschen?“ (Stromüberschuss)

Das Werkzeug `strom_ueberschuss_pruefen` beantwortet auch **„Wie viel Strom verbrauchen wir gerade?“** bzw.
„Speisen wir gerade ein?“: Ruft die KI es ohne `geraet` auf, liest es nur `zaehler_sensor` (in beiden Modi, ohne
Wetter) und liefert `netz_w` (+ Bezug, − Einspeisung), `bezug_w`, `einspeisung_w` und einen fertigen Satz
(„Gerade werden 850 Watt aus dem Netz bezogen.“). Ist `erzeugung_sensor` gesetzt, kommen `erzeugung_w` und
`hausverbrauch_w` (Bezug + Erzeugung) dazu – der Zähler allein zeigt nur den Saldo, nicht den Verbrauch im Haus.

Für die Frage nach einem Gerät gibt es zwei Modi:

**`modus: schwelle`** – exakte Portierung des früheren Alexa-Skills (HA-Template):

```yaml
strom:
  modus: schwelle
  zaehler_sensor: sensor.zahler_411_kpl_leistung       # Leistung am Netzzähler in W (auch im Webinterface)
  vorzeichen: bezug_positiv                            # + = Bezug, − = Einspeisung
  wetter_entity: weather.forecast_home_2               # mit Stundenvorhersage
  schwelle_entity: input_number.waesche_schwelle_watt  # Schwelle in W, in HA änderbar
```

Logik: Einspeisung ≥ Schwelle → „Ja, gerade werden X Watt eingespeist“ + Warnung, falls in den nächsten zwei
Stunden Wolken/Regen kommen. Sonst „noch nicht“ mit Zeitpunkt, wann es laut Vorhersage besser wird, oder
„nein“ (Sonne weg, Wetter schlecht). Der Satz kommt fertig zurück (`antwort`) und wird fast wörtlich vorgelesen.

**`modus: prognose`** – rechnet mit Open-Meteo-Einstrahlung, den Dachflächen (`flaechen`) und dem Lastprofil
des Geräts (`geraete`: kWh, Laufzeit, Spitzenleistung), wann es heute oder morgen am besten passt.

Eigene Geräte unter `strom.geraete` ergänzen (`text`, `schwelle_w`, `kwh`, `stunden`, `spitze_w`).

## Bestätigungston statt Antwort

Hat Home Assistant etwas geschaltet, spielt das Gerät nur einen kurzen Ton. Das Sprachmodell wird dafür nicht ein
zweites Mal gefragt, das spart Zeit und Tokens. Gesprochen wird weiterhin, wenn etwas nicht geklappt hat, wenn auch
etwas gefragt war („… und sag mir, wie warm es ist“), wenn andere Werkzeuge beteiligt waren (Timer, Wetter …) und
beim Planen für später. Die Einkaufsliste antwortet ebenfalls wie bisher.

```yaml
homeassistant:
  bestaetigung: ton        # sprache = wie früher eine gesprochene Bestätigung
```
