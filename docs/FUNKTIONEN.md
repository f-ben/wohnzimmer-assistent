# Funktionen: Was man sagen kann

Es gibt **keine festen Befehle**. Das Gehirn (Sprachmodell) entscheidet, ob es einfach antwortet oder eines
seiner Werkzeuge benutzt. Die Beispiele zeigen nur, wofür es Werkzeuge gibt. „Alexa“ steht für das eingestellte
Wake Word.

## Ablauf eines Gesprächs

1. Wake Word → kurzer Ton, er hört zu. Man kann auch alles in einem Atemzug sagen („Alexa, wie wird das Wetter?“):
   Die 1,2 s vor dem Wake Word werden mit aufgenommen, das Wake Word wird aus dem Text entfernt.
2. Pause von 0,8 s = Frage zu Ende. Die Antwort wird schon vorgelesen, während das Modell noch schreibt.
3. Danach ist das Mikro aus (`nachfrage_modus: aus`). Für die nächste Frage wieder das Wake Word.
4. „Stopp“, „danke“, „vergiss es“, „tschüss“ … beenden ohne Antwort. Mit XVF3800 (ohne Halbduplex) unterbricht
   das Wake Word eine laufende Antwort.

## Werkzeuge

| Werkzeug | Beispiel | Hinweis |
|---|---|---|
| `timer_stellen`, `timer_auflisten`, `timer_loeschen` | „Timer 10 Minuten Nudeln“, „Erinnere mich um 18 Uhr ans Gießen“ | klingelt und spricht die Nachricht |
| `aktion_planen` | „In 15 Minuten Licht im Büro aus“, „Um 22 Uhr Rollos runter“ | erscheint wie ein Timer, stornierbar |
| `wetter` | „Wie wird das Wetter morgen?“ | Open-Meteo, Koordinaten aus der Konfiguration |
| `notiz_merken`, `notiz_loeschen` | „Merk dir, dass Oma am 12. Mai Geburtstag hat“ | landet dauerhaft im Systemprompt |
| `lautstaerke_setzen` | „Lauter“, „Lautstärke 40“ | |
| `einkaufsliste_hinzufuegen/_entfernen/_anzeigen/_leeren` | „Setz Milch und Eier auf die Einkaufsliste“, „Was steht drauf?“ | HA-To-do-Liste oder lokal |
| `pv_ueberschuss_pruefen` | „Kann ich jetzt Wäsche waschen?“, „Lohnt sich die Spülmaschine?“ | braucht Home Assistant |
| `smarthome_befehl` | „Mach das Licht im Wohnzimmer aus“ | geht an HA Assist (Räume, Aliase) |
| `smarthome_geraete`, `smarthome_steuern` | „Stell das Licht auf 30 % orange“ | direkt, nur erlaubte Domains |
| `websuche`, `webseite_lesen` | „Wer hat gestern gewonnen?“ | nur lokales Gehirn; Claude sucht selbst |
| `bluetooth_koppeln`, `bluetooth_geraete`, `bluetooth_trennen` | „Bluetooth koppeln“ | macht das Gerät fürs **Handy** sichtbar (Musik zuspielen) |
| `ausgabe_waehlen`, `ausgaben_zeigen` | „Spiel über die Soundcore“, „wieder über den eigenen Lautsprecher“ | nur mit PipeWire |
| `box_neu_koppeln` | „Kopple die neue Box“ (Box blinkt im Kopplungsmodus) | sucht ~12 s, fragt bei mehreren nach |

Welche Werkzeuge das Gehirn sieht, hängt von der Konfiguration ab: Home-Assistant-Werkzeuge nur mit `HA_TOKEN`,
Bluetooth nur mit `bluetooth.empfaenger: true`, Ausgabe nur mit `audio.system: pipewire`, Websuche nur beim
lokalen Gehirn mit `websuche.anbieter`.

## Automatische Vorab-Suche (lokales Gehirn)

Kleine Modelle raten gern. Fragen nach Personen, Daten und Zahlen („Wann wurde …“, „Wer ist …“, „Wie viele …“,
„Wann wird das nächste Mal …“, Lotto, Öffnungszeiten) werden deshalb **vor** der Antwort im Netz gesucht, die
Treffer gehen mit. Fragen zum eigenen Haus („Wann wurde die Haustür geöffnet?“), Rechnen, Uhrzeit, Timer,
Wetter usw. sind ausgenommen. Findet die Suche nichts (z. B. kein Internet), antwortet das Modell aus seinem
Wissen und sagt dazu, dass es nicht live nachschauen konnte.

## Was der Pi selbst am Text ändert

Bevor vorgelesen wird (`sprechen.fuer_sprache`): Markdown, Links und Fußnoten raus, Einheiten
ausschreiben (°C, %, €, km/h), Abkürzungen (z. B., bzw., ca.), Jahreszahlen 1100–1999 („neunzehnhundert…“),
Uhrzeiten („18:25 Uhr“ → „achtzehn Uhr fünfundzwanzig“, Spielstände wie 2:1 bleiben), Daten als Ordnungszahl
(„am 3. Januar“ → „am dritten Januar“) und das eigene Aussprache-Wörterbuch (`tts.aussprache`).
