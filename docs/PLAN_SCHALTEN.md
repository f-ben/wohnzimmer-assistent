# Plan: Schalten über Home Assistant in Version 2

Stand: 23.12.2026. **Nur Planung, nichts davon ist umgesetzt.** Grundlage ist der Vorschlag in
[GEPLANTER_ABLAUF_FUER_VERSION2.md](../GEPLANTER_ABLAUF_FUER_VERSION2.md), verglichen mit dem heutigen Code und mit
echten Modellen gemessen (Home Assistant war dabei nachgebaut).

## Ergebnis

Den Vorschlag nicht eins zu eins übernehmen, sondern als **Mischform**: ein KI-Schritt mit fester Struktur, danach sucht
und prüft das Programm die Geräte. Den zweiten KI-Schritt aus dem Vorschlag gibt es nur, wenn ein Name nicht eindeutig ist.

| | Heute | Vorschlag | Mischform |
|---|---|---|---|
| Absicht | KI schickt meist einen deutschen Satz an Assist | eigener KI-Schritt, JSON | ein KI-Schritt, Liste von Aktionen |
| Geräte und Räume suchen | Assist | Programm | Programm |
| Geräte auswählen | Assist oder KI | zweiter KI-Schritt | Programm, KI nur bei Unklarheit |
| Prüfen | Geräteart, Gerät vorhanden, Sperrwörter | jedes Gerät gegen die Kandidatenliste | wie Vorschlag |
| Bestätigen | Regel im Prompt | SEND je Aktion | Rückfrage nur bei Heiklem |

## Messung vom 23.12.2026

20 Sätze (einfach, mit Ausnahme, mehrere Aktionen, eine Frage), je zweimal. „Sauber“ = Endstand richtig und kein anderes
Gerät zwischendurch geschaltet. Dahinter die mittlere Zeit.

| Modell | Heute | Vorschlag | Mischform |
|---|---|---|---|
| Qwen4-35B | 30/40 · 1,6 s | 32/40 · 1,8 s | **38/40** · 0,7 s |
| Nemotron-3.5-Bolt-E4B | 31/40 · 0,7 s | 32/40 · 1,0 s | **36/40** · 0,5 s |
| Ornith-1.5-9B | 33/40 · 0,8 s | 31/40 · 1,2 s | 29/40 · 0,4 s |
| Qwen3.5-2B | 17/40 · 0,4 s | 13/40 · 0,5 s | 15/40 · 0,3 s |

- **Vorschlag:** stark bei Ausnahmen (Qwen4 8/8), aber das Format kennt nur eine Geräteart, einen Dienst und einen Raum.
  „Licht im Bad aus und im Büro an“ passt nicht hinein (mehrere Aktionen bei Qwen4: 0/6).
- **Heute:** Bei „alle außer …“ geht oft erst alles aus und die Ausnahme dann wieder an.
- **Qwen3.5-2B** verdreht Befehle („Rollos zu“ → „Öffne die Rollos“) und ist zum Schalten ungeeignet.

**Der Prompt entscheidet viel.** Ornith hängte in 10 von 60 Antworten ungefragt Aktionen an (Lampen aus → auch Schalter,
Heizung und Rollos). Wahrscheinlicher Auslöser war der Satz „Je Dienst oder Geräteart eine eigene Aktion“. Gegenprobe mit
je 60 Durchgängen (Denkphase: 20):

| Mischform mit … | Ornith | Nemotron |
|---|---|---|
| Prompt wie vorher | 48/60 | 52/60 |
| **besserem Prompt** (siehe unten) | **55/60** | **57/60** |
| besserem Prompt + Aufräumregeln im Programm | 51/60 | 58/60 |
| Denkphase an, alter Prompt | 18/20, 1,5 s statt 0,4 s | – |

**Grenzen der Messung**
- Assist war nachgebaut; dass es keine Ausnahmen („außer“) versteht, ist eine Annahme.
- Die Mischform lief mit kurzem Prompt ohne die übrigen Werkzeuge. Im echten Betrieb wird sie langsamer sein.
- Dasselbe Modell schwankt zwischen zwei Läufen um mehrere Punkte; kleine Abstände sagen wenig.
- Qwen4 lief im Ablauf „Heute“ noch ohne die Korrekturen vom selben Tag (Commit `130dd36`).
- Prompt und Namenssuche wurden an denselben Sätzen verbessert, an denen gemessen wurde.
- Bei den Aufräumregeln kamen von Ornith 5 leere Antworten; ob Modell oder Regeln schuld waren, ist offen.

## Das neue Werkzeug `smarthome_schalten`

```json
{"aktionen": [{"domain": "light", "dienst": "turn_off", "bereiche": ["Badezimmer"],
               "geraete": [], "alle": true, "ausser": ["kleine Spiegellampe"], "werte": {}}]}
```

- **`alle` muss ausdrücklich dastehen.** In der Messung hieß eine leere Geräteliste „alle“; eine überflüssige Aktion
  schaltete dadurch den ganzen Raum. Künftig gilt: weder `geraete` noch `alle` → nichts schalten.
- Ganzes Haus = leere `bereiche`. Modelle schreiben auch „ganzes Haus“ oder „alle“; das Programm nimmt beides an.
- Der bessere Satz im Prompt: „Meist reicht eine Aktion; eine zweite nur, wenn der Satz wirklich zwei verschiedene Dinge
  verlangt. Was nur so bleiben soll, wie es ist, steht in "ausser" und bekommt keine Aktion.“

## Was das Programm macht

1. **Kandidaten suchen:** Geräteart und Räume, mit der vorhandenen Abfrage hinter `smarthome_geraete` (liefert die Räume schon).
2. **Namen auflösen:** Wortstämme vergleichen („linke Nachttischlampe“ = „Nachttischlampe links“). Bei an/aus auch in der
   anderen Geräteart suchen: Der Weihnachtsbaum ist ein Schalter, die Modelle halten ihn für eine Lampe.
3. **Unklar** (kein oder mehrere Treffer, obwohl einer gemeint ist): zweiter KI-Schritt nur mit den Kandidaten, sonst nachfragen.
4. **Prüfen:** nur Geräte aus der eigenen Kandidatenliste, erlaubte Dienste je Geräteart, Wertgrenzen (z. B. Heizung). Passt
   etwas nicht, wird nichts geschaltet.
5. **Richtung prüfen:** „auf/zu“ und „an/aus“ gegen den gesprochenen Satz, auch bei mehreren Aktionen. Heute gibt es das nur
   für an/aus bei einer einzelnen Aktion (`befehl_pruefen`).
6. **`request_id`** vergeben und im Log durch alle Schritte mitführen.
7. **Schalten** in einem Aufruf je Dienst, danach Bestätigungston wie heute.

**Nachfragen** nur bei vielen Geräten, Heizung oder Toren. SEND je Gerät taugt nicht für Sprache. Nach der Rückfrage muss das
Mikrofon einmal offen bleiben, auch bei `nachfrage_modus: aus`. In der App lässt sich die Geräteliste anzeigen.

**Assist bleibt Ersatzweg** für Szenen und Zustandsfragen, mit der Sperre aus `erlaubte_domains`.

## Vorher in Home Assistant

Räume nachtragen: 50 von 52 Lampen haben einen, aber nur 35 von 67 Schaltern und 19 von 38 Rollos. Geräte ohne Raum findet
die Mischform nur über den Namen.

## Reihenfolge

| Schritt | Inhalt | Fertig, wenn … |
|---|---|---|
| 1. Messung ins Projekt | Vergleichsskript mit nachgebautem Haus, dazu mindestens 30 **neue** Sätze | die Zahlen oben ungefähr wiederkommen |
| 2. Programmteil | Namen auflösen, prüfen, Richtung, `request_id` – ohne KI, mit Tests | alle Sätze mit vorgegebenem JSON richtig schalten |
| 3. Werkzeug | `smarthome_schalten` neben den heutigen, abschaltbar | Qwen4 und Nemotron mit allen Werkzeugen auf den neuen Sätzen besser sind als heute |
| 4. Rückfrage | bei Heiklem, Mikrofon einmal offen, Liste in der App | „Alles aus“ nachfragt und ein „Ja“ versteht |
| 5. Umstellen | Mischform als Standard, heutiger Weg als Ersatz | sie am echten Home Assistant einige Tage fehlerfrei lief |

Für Ornith gilt: Mit dem besseren Prompt spricht nichts gegen die Mischform, das muss Schritt 3 aber noch bestätigen.
