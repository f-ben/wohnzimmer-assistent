# Geschwindigkeit: Stand und weitere Ideen

Stand: 14.12.2026. Gemessen mit Parakeet (Spracherkennung) und Phonon (Stimme) auf dem Debian-Server,
Qwen4-35B-NVFP4 auf Basalt, `aufnahme.stille_ende_ms: 800`.

## Gemessen (erster Ton nach Ende der Aufnahme)

| Frage | anfangs | jetzt | Engpass jetzt |
|---|---|---|---|
| „Wie wird das Wetter morgen?“ | 5,1 s | **2,3 s** | KI: Werkzeugaufruf, dann zweiter Aufruf für den Text |
| „Wer war der erste Bundeskanzler?“ | 4,0 s | **1,9 s** (Füllsatz nach 0,3 s) | Vorab-Websuche 0,7 s, dann KI |
| „Mach das Licht im Büro an.“ | 2,0 s | **1,5 s** bis zum Bestätigungston | KI 1,3 s für den Smart-Home-Aufruf |
| lange Frage (13,7 s Ton) | – | Spracherkennung allein 1,8 s | Parakeet braucht ≈ 0,16 s je Sekunde Ton |

Davor kommen immer noch `stille_ende_ms` (hier 0,8 s), bis die Aufnahme als fertig gilt.
Die Aufschlüsselung steht bei jeder Frage im Log: `Zeiten: erster Ton …` (siehe FEHLERSUCHE.md, Abschnitt „Langsam“).

## Schon umgesetzt

| | Was | Gewinn |
|---|---|---|
| | Wake Word auch als Verschreibung entfernen („herr jahres …“) | KI sucht nicht mehr unnötig im Netz (bis 1 s) |
| | Fehler des KI-Servers im Datenstrom erkennen (z. B. „RAM low“) | keine stille Hängepartie mehr |
| | KI beim Start aufwärmen (Systemprompt + Werkzeuge vorab) | erste Frage nach Neustart ≈ 3 s schneller |
| A | Stimme vom Server als Strom (`tts.server_strom`) | erster Ton nach 0,1 s statt 0,8–1,1 s |
| | App: Pi-Stimme als Strom bis aufs Handy (22.12.2026), erster Teilsatz endet am Komma | erster Ton nach 0,13 s statt 3,4 s (Satz mit 163 Zeichen) |
| B | Spracherkennung schon in der Sprechpause (`aufnahme.vorab_erkennung_ms`) | Erkennung 0,2–0,3 s statt 0,7–1,1 s |
| D | Standard für `stille_ende_ms` auf 600 ms (Ben bleibt bewusst bei 800) | 0,2 s, wenn gewollt |
| F | „Verstanden“-Ton am Ende der Aufnahme (`aufnahme.verstanden_ton`) | gefühlt: sofortige Rückmeldung |
| G | vorab gerechneter Füllsatz bei Websuchen (`tts.fuellsatz`) | gefühlt: sofort etwas zu hören |
| | Parakeet statt Vosk auf dem Server | gleich schnell, deutlich bessere Erkennung |

## Offene Ideen

### C – Schaltbefehle direkt an Home Assistant (empfohlen)

Sätze, die nach Schaltbefehl aussehen („mach/schalte … an/aus“, „Licht“, „Rollo“, „Heizung“ …), gehen zuerst direkt
an Home Assistants eigene Spracherkennung (`/api/conversation/process`), ohne KI-Umweg. Versteht Home Assistant den
Satz nicht („Sorry, I couldn't understand“), übernimmt wie bisher die KI.

- Gewinn: Licht **1,5 s → etwa 0,5 s**.
- Aufwand: klein. Ein Regex für „sieht nach Befehl aus“ (damit nicht jede Frage erst an HA geht), Rückfall auf
  die KI, Bestätigungston wie bisher. Tests mit HA-Attrappe.
- Achtung: Home-Assistant-Absicherung (Todo 5, keine Heizung per Sprache) muss auch auf diesem Weg greifen –
  `homeassistant.erlaubte_domains` gilt dann dort ebenso.

### Spracherkennung stückweise an Sprechpausen (nur für lange Fragen)

Parakeet kann nicht mitlesen, aber Stücke erkennen: Bei jeder Sprechpause (z. B. ≥ 300 ms) wird das Stück bis dahin
schon erkannt, am Ende nur noch der Rest. Bei „…, sagen wir mal, …“-Fragen wäre der Großteil fertig, wenn man aufhört.

- Gewinn: bei langen Fragen 1–1,5 s, bei kurzen nichts (dafür gibt es schon B).
- Nachteil: An den Schnittstellen fehlt Parakeet der Zusammenhang, die Erkennung kann dort etwas schlechter werden.
- Aufwand: mittel (Stücke sammeln, Texte zusammensetzen, Wake-Word-Entfernung nur im ersten Stück).

### Vosk-Streaming

Vosk kann während des Sprechens mitlesen, das Ergebnis wäre am Aufnahme-Ende sofort da. Lohnt sich nicht mehr: Mit B
ist Parakeet fast genauso schnell fertig und erkennt viel besser.

### E – Kleinerer Ausgabepuffer

`sounddevice.OutputStream(latency="low")` in `audio.Lautsprecher`. Gewinn etwa 0,1 s, bei Bluetooth-Boxen Gefahr von
Knacksern. Nur mit Schalter und nur für USB-Ausgabe ausprobieren.

### KI: weniger zweite Aufrufe

Nach einem Werkzeug (Wetter, Timer …) braucht die KI einen zweiten Aufruf, um den Text zu formulieren
(zusammen ≈ 1,5–2 s). Möglichkeiten:

- Für einfache, feste Antworten (Timer gestellt, Uhrzeit) eine Vorlage direkt sprechen statt zweitem KI-Aufruf.
- Füllsatz auch bei langsamen Werkzeugen außer der Websuche (z. B. Wetter), wenn sie länger als ~0,5 s brauchen.

### Vorab-Websuche schneller

Die Vorab-Suche (0,7–0,9 s) läuft vor der KI. Sie ließe sich schon in der Sprechpause starten, zusammen mit B –
dann wäre sie fertig, wenn die Erkennung fertig ist. Aufwand mittel, Gewinn bis 0,7 s bei Faktenfragen.

### Auf dem KI-PC

Basalt bricht Anfragen ab, wenn der PC unter 2 GB RAM frei hat (`RAM low … guard`). Emulator und Gradle-Dienst
(`gradlew --stop`) beenden, wenn der Assistent zuverlässig antworten soll.
