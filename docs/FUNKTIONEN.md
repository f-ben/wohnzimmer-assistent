# Funktionen: Was man sagen kann

Es gibt **keine festen Befehle**. Das Gehirn (Sprachmodell) entscheidet, ob es einfach antwortet oder eines
seiner Werkzeuge benutzt. Die Beispiele zeigen nur, wofür es Werkzeuge gibt. „Alexa“ steht für das eingestellte
Wake Word.

## Ablauf eines Gesprächs

1. Wake Word → kurzer Ton, er hört zu. Man kann auch alles in einem Atemzug sagen („Alexa, wie wird das Wetter?“):
   Die 1,2 s vor dem Wake Word werden mit aufgenommen, das Wake Word wird aus dem Text entfernt.
2. Pause von 0,8 s = Frage zu Ende. Die Antwort wird schon vorgelesen, während das Modell noch schreibt.
3. Danach ist das Mikro aus (`nachfrage_modus: aus`). Für die nächste Frage wieder das Wake Word.
4. „Stopp“, „danke“, „vergiss es“, „tschüss“ … beenden ohne Antwort. Ohne Halbduplex bricht das Wake Word eine
   laufende Anfrage oder Antwort sofort ab: Es wird nichts mehr gesprochen und kein weiteres Werkzeug ausgeführt.
   Also: Wake Word, dann „Stopp“. Ein „Stopp“ ohne Wake Word hört er währenddessen nicht.

## Werkzeuge

Die vollständige Liste mit Beschreibungen und Parametern zeigt das Webinterface im Reiter **Werkzeuge**.

| Werkzeug | Beispiel | Hinweis |
|---|---|---|
| `timer_stellen`, `timer_auflisten`, `timer_loeschen` | „Timer 10 Minuten Nudeln“, „Erinnere mich um 18 Uhr ans Gießen“, „Weck mich morgen um 7 Uhr“, „Timer abbrechen“, „den 10-Minuten-Timer löschen“ | klingelt, spricht die Nachricht und piept dann weiter, bis das Wake Word kommt (höchstens `timer.klingeldauer_s`, Standard 10 Minuten). Bei einer Uhrzeit rechnet das Programm die Dauer aus, nicht die KI (höchstens 7 Tage). Mehrere Timer gleichzeitig: ein zweiter „Timer“ heißt z. B. „Timer 20 Minuten“; gelöscht wird über die ursprüngliche Dauer, den Namen oder – läuft nur einer – ohne Angabe. Aus der Handy-App gestellt, läuft der Timer auf dem Handy (siehe [ANDROID_APP.md](ANDROID_APP.md)) |
| `aktion_planen` | „In 15 Minuten Licht im Büro aus“, „Um 22 Uhr Rollos runter“ | erscheint wie ein Timer, stornierbar |
| `wetter` | „Wie wird das Wetter morgen?“, „Regnet es am Samstag?“ | Open-Meteo, Koordinaten aus der Konfiguration (andere nur, wenn im Gespräch ein Ort genannt wurde); immer die nächsten 7 Tage („heute, Dienstag 22.12.“, „morgen, …“), egal wonach gefragt ist ; Temperatur, Wind und Regenmenge auf ganze Zahlen gerundet (genaue Werte im Log: `Wetter: jetzt …`), mit Sonnenauf- und -untergang |
| `wechselkurs` | „Wie viel Euro sind 60 US-Dollar?“ | Referenzkurs der Europäischen Zentralbank, ohne Schlüssel |
| `notiz_merken`, `notiz_loeschen` | „Merk dir, dass Oma am 12. Mai Geburtstag hat“ | landet dauerhaft im Systemprompt |
| `lautstaerke_setzen` | „Lauter“, „Lautstärke 40“ | Sprachausgabe; läuft Musik (auch pausiert), gilt es immer der Musik |
| `musik_abspielen` | „Spiel Queen“, „Spiel das Album Planet Punk“, „Spiel irgendwas“ | Musik vom NAS, siehe [MUSIK.md](MUSIK.md) |
| `musik_steuern` | „Nächstes Lied“, „Das letzte Lied nochmal“, „Pause“, „Lauter“, „Was läuft gerade?“ | Steuern nur mit Bestätigungston; planbar („Musik in 30 Minuten aus“) |
| `einkaufsliste_hinzufuegen/_entfernen/_anzeigen/_leeren` | „Setz Milch und Eier auf die Einkaufsliste“, „Was steht drauf?“ | HA-To-do-Liste oder lokal |
| `strom_ueberschuss_pruefen` | „Kann ich jetzt Wäsche waschen?“, „Lohnt sich die Spülmaschine?“, „Wie viel Strom verbrauchen wir gerade?“ | braucht Home Assistant; ohne Gerät nur Bezug/Einspeisung am Netzzähler |
| `smarthome_befehl` | „Mach das Licht im Wohnzimmer aus“ | geht an HA Assist (Räume, Aliase) |
| `smarthome_geraete`, `smarthome_steuern` | „Stell das Licht auf 30 % orange“ | direkt, nur erlaubte Domains |
| `websuche`, `webseite_lesen` | „Wer hat gestern gewonnen?“ | nur lokales Gehirn; Claude sucht selbst. Bei Rezepten kommt das erste lesbare gleich mit, damit die Zutaten stimmen |
| `bild_suchen` | „Zeig mir ein Bild von einem Hund“ | **nur Handy-App** (der Lautsprecher hat keinen Bildschirm): Bilder erscheinen im Chat |
| `video_zeigen` | „Zeig mir ein Video, wie man Brot backt“, „Öffne das Video“ | **nur Handy-App und Web-Chat**: Video als Karte, YouTube/Vimeo/Dailymotion direkt abspielbar, Mediatheken öffnen die Seite. Liest der Agent eine Video-Seite, kommt die Karte von selbst |
| `bluetooth_koppeln`, `bluetooth_geraete`, `bluetooth_trennen` | „Bluetooth koppeln“ | macht das Gerät fürs **Handy** sichtbar (Musik zuspielen) |
| `ausgabe_waehlen`, `ausgaben_zeigen` | „Spiel über die Soundcore“, „wieder über den eigenen Lautsprecher“ | nur mit PipeWire |
| `box_neu_koppeln` | „Kopple die neue Box“ (Box blinkt im Kopplungsmodus) | sucht ~12 s, fragt bei mehreren nach |

Welche Werkzeuge das Gehirn sieht, hängt von der Konfiguration ab: Home-Assistant-Werkzeuge nur mit `HA_TOKEN`,
Bluetooth nur mit `bluetooth.empfaenger: true`, Ausgabe nur mit `audio.system: pipewire`, Websuche nur beim
lokalen Gehirn mit `websuche.anbieter`, Musik nur mit eingetragener Freigabe bzw. eingelesener Sammlung.

## Automatische Vorab-Suche (lokales Gehirn)

Kleine Modelle raten gern. Fragen nach Personen, Daten und Zahlen („Wann wurde …“, „Wer ist …“, „Wie viele …“,
„Wann wird das nächste Mal …“, Lotto, Öffnungszeiten) werden deshalb **vor** der Antwort im Netz gesucht, die
Treffer gehen mit. Fragen zum eigenen Haus („Wann wurde die Haustür geöffnet?“), Rechnen, Uhrzeit, Timer,
Wetter usw. sind ausgenommen. Findet die Suche nichts (z. B. kein Internet), antwortet das Modell aus seinem
Wissen und sagt dazu, dass es nicht live nachschauen konnte.

## Was der Pi selbst am Text ändert

Bevor vorgelesen wird (`sprechen.fuer_sprache`): Emojis, Markdown, Links und Fußnoten raus, Einheiten
ausschreiben (°C, %, €, km/h), Abkürzungen (z. B., bzw., ca.), Jahreszahlen 1100–1999 („neunzehnhundert…“),
Uhrzeiten („18:25 Uhr“ → „achtzehn Uhr fünfundzwanzig“, Spielstände wie 2:1 bleiben), Daten als Ordnungszahl
(„am 3. Januar“ → „am dritten Januar“) und das eigene Aussprache-Wörterbuch (`tts.aussprache`).
