# Musik vom NAS

Der Assistent spielt MP3, OGG und andere Audiodateien von einer Netzwerkfreigabe (SMB, also Windows-Freigabe oder
NAS). Die Musik läuft über dieselbe Ausgabe wie die Stimme, also über USB oder eine Bluetooth-Box. Gesteuert wird sie
per Sprache, im Reiter „Musik“ der Handy-App oder zum Ausprobieren im Webinterface.

YouTube und Spotify sind (noch) nicht eingebaut, siehe [OFFENE_PUNKTE.md](OFFENE_PUNKTE.md).

## Einrichten

1. Einmalig auf dem Pi (per SSH, im Projektordner):

   ```bash
   bash musik_einrichten.sh
   ```

   Das installiert `mpv` (Abspieler) und `cifs-utils` (Freigaben einhängen). Außerdem legt es den Einhäng-Helfer
   `/usr/local/sbin/assistent-musik-einhaengen` an und eine sudo-Regel, die dem Webinterface genau diesen Helfer
   erlaubt. Das Skript lässt sich gefahrlos mehrfach ausführen, z. B. nach einem Update des Helfers.
2. Im Webinterface unter **Einstellungen → Musik vom NAS**:
   - **Freigabe**: z. B. `\\192.168.100.250\public\Musik`. Die Windows-Schreibweise geht, `//server/…` auch.
   - **Benutzer und Passwort**: leer lassen, wenn die Freigabe für Gäste offen ist. Ein leeres Passwortfeld behält
     beim erneuten Verbinden das bisherige.
   - **Verbinden**: hängt die Freigabe nur lesend nach `/mnt/musik` ein und liest die Sammlung ein. Beim ersten Mal
     dauert das je nach Größe ein paar Minuten. Der Fortschritt steht unter dem Knopf.
3. Fertig. Ein Neustart des Assistenten ist nicht nötig.

Die Freigabe wird über systemd-Automount eingehängt (`mnt-musik.automount`). Sie kommt nach einem Neustart von selbst
wieder und blockiert den Start nicht, wenn das NAS aus ist.

## Sprachbefehle

| Gesagt | passiert |
|---|---|
| „Spiel Queen“, „Spiel was von den Ärzten“ | alle Titel des Künstlers, gemischt |
| „Spiel das Album Planet Punk“ | das Album in der richtigen Reihenfolge |
| „Spiel Bohemian Rhapsody“ | der Titel, danach weitere vom selben Künstler |
| „Spiel die Playlist Party“ | eine `.m3u`-Datei aus der Freigabe |
| „Spiel irgendwas“, „Spiel Musik“, „Mach Musik an“ | Zufall aus der ganzen Sammlung, ohne Rückfrage |
| „Spiel die Hörspiele“ | passende Ordnernamen gehen auch |
| „Nächstes Lied“, „weiter“ | nächster Titel |
| „Das letzte Lied nochmal“, „zurück“ | vorheriger Titel |
| „Nochmal von vorn“ | laufender Titel von vorn |
| „Pause“, „weiter“, „Stopp“ | wie gesagt; auch ein bloßes „Alexa, Stopp“ (halt, Ruhe, hör auf) hält die Musik an. „Alexa … nichts“ oder „danke“ lässt sie weiterlaufen |
| „Musik aus“, „halt die Musik an“ | geht immer an die eigene Musik, nicht an Home Assistant (außer ein anderes Gerät ist genannt) |
| „Lauter“, „leiser“, „Musik auf 30 Prozent“, „Lautstärke 50 %“ | Musiklautstärke: Läuft Musik (auch pausiert), gilt jede Lautstärke-Angabe der Musik; die Sprachausgabe lässt sich erst wieder ändern, wenn die Musik gestoppt ist |
| „Misch die Lieder“ | die kommenden Titel neu mischen |
| „Was läuft gerade?“ | Titel, Künstler, Album |
| „Mach die Musik in 30 Minuten aus“ | geplante Aktion (Einschlaf-Timer) |

Kleine Modelle (Kompaktmodus, z. B. Nemotron E4B) bekommen eine kurze Musik-Regel; sagen sie nur „ich spiele …“,
ohne das Werkzeug aufzurufen, werden sie erinnert, und notfalls spielt der Assistent selbst (Notweg, siehe
[GEHIRN_UND_WEBSUCHE.md](GEHIRN_UND_WEBSUCHE.md#andere-und-kleine-modelle)).

Steuerbefehle wie „nächstes Lied“ bestätigt der Assistent nur mit dem kurzen Ton, so wie beim Licht. Bei
`homeassistant.bestaetigung: sprache` antwortet er stattdessen kurz in Worten.

Hört der Assistent zu oder spricht er, pausiert die Musik und läuft danach weiter. Mit `musik.beim_sprechen: leiser`
wird sie stattdessen nur leiser. Sagt man „Pause“, bleibt sie natürlich pausiert. Klingelt ein Timer, pausiert sie
ebenfalls.

## Handy-App: Reiter „Musik“

Neben „Einkauf“ zeigt der Reiter, was gerade läuft: Titel, Künstler, Album, Fortschritt, „Titel 3 von 12“. Darunter
liegen die Knöpfe Zurück, Stopp, Abspielen/Pause, Weiter und Mischen sowie ein Lautstärkeregler. Über das Suchfeld
findet man Künstler, Alben, Playlists und Titel; Antippen spielt sie ab. Ohne Suchbegriff gibt es „Zufall aus der
ganzen Sammlung“. Die Anzeige aktualisiert sich alle 2 Sekunden, solange der Reiter offen ist, so sieht man auch, was
per Sprache gesteuert wurde. Offline (außerhalb des Heimnetzes ohne Tunnel) geht Musik nicht.

## Sammlung und Suche

- Eingelesen werden `.mp3 .ogg .oga .opus .flac .m4a .aac .wav .wma` und Playlists `.m3u .m3u8`. Ordner, die mit
  `.`, `@` oder `#` beginnen (z. B. `@eaDir` von Synology, `#recycle`), werden übersprungen.
- Künstler, Album, Titel und Nummer kommen aus den Tags (tinytag). Fehlen sie, gilt der Dateiname
  `Künstler - Titel.mp3` (auch mit Nummer davor, z. B. `07 - Queen - Bohemian Rhapsody.mp3`; getrennt wird nur an
  „ - “ mit Leerzeichen), sonst der Pfad `Künstler/Album/01 Titel.mp3`. Ein Titel-Tag „Police - So Lonely“ ohne
  Künstler-Tag wird genauso aufgeteilt.
- Ändert sich diese Auswertung mit einem Update, liest der Pi die ganze Sammlung einmal von selbst neu ein
  (innerhalb einer Minute nach dem Start, bei 365 Titeln etwa 4 Minuten).
- Das Verzeichnis liegt in `daten/musik.db` (SQLite). Neu eingelesen wird alle `musik.einlesen_stunden` (Standard 1),
  dabei werden nur neue oder geänderte Dateien gelesen. Sofort geht es mit **Jetzt einlesen** im Webinterface.
- Die Suche vergleicht Wortanfänge ohne Groß-/Kleinschreibung und Umlaute („aerzte“ findet „Ärzte“). Füllwörter wie
  „das Album“ oder „von“ werden notfalls weggelassen.

## Technik

- `assistent/musik.py`: startet `mpv` erst beim ersten Abspielen als eigenen Prozess und steuert ihn über den
  JSON-IPC-Socket `daten/mpv.sock`. Die Abspielliste geht als `daten/warteschlange.m3u` an mpv. Bei „Stopp“ wird mpv
  beendet und belegt keinen RAM mehr (sonst etwa 30 MB). Ist die Liste zu Ende, beendet es sich nach 5 Minuten.
  „Weiter“ nach „Stopp“ startet am selben Titel. Die zuletzt gewählte Lautstärke steht in `daten/musik.json`.
  Die Prozent rechnet der Pi mit derselben Kurve wie die Stimme um (mpv selbst rechnet kubisch, dort wären 40 %
  nur −24 dB). mpv schreibt sein Log nach `daten/mpv.log` (je Start neu); 2 Sekunden nach dem Start steht im
  Assistenten-Log „Musik spielt über pipewire …“ oder eine Warnung, falls mpv keine Audioausgabe öffnen konnte.
- `assistent/bibliothek.py`: Einlesen und Suche.
- `musik_einhaengen.sh`: der Einhäng-Helfer. Er prüft die Eingaben streng, legt das Passwort in
  `/etc/assistent/musik-zugang` ab (nur root lesbar) und schreibt `mnt-musik.mount` und `mnt-musik.automount`.
- `assistent/web/musikquelle.py`: ruft den Helfer per `sudo -n` auf. Das Passwort geht nur über stdin hinein.
- Die Musik braucht PipeWire (`audio.system: pipewire`), damit Stimme und Musik gleichzeitig auf die Ausgabe dürfen.

## Fehlersuche

| Meldung / Problem | Ursache, Abhilfe |
|---|---|
| „Erst auf dem Pi einmal ausführen: bash musik_einrichten.sh“ | Helfer oder sudo-Regel fehlt |
| „Zugriff verweigert …“ | Benutzer/Passwort falsch oder Gastzugang auf dem NAS aus |
| „Freigabe oder Ordner gibt es nicht“ | Schreibweise prüfen, z. B. `public` statt `Public` |
| „Der Server ist nicht erreichbar“ | NAS aus oder andere Adresse |
| „alte SMB-Version“ | unter „Optionen für alte NAS“ `vers=1.0` eintragen |
| „mpv ist nicht installiert“ | `bash musik_einrichten.sh` |
| Musik zu leise/laut im Vergleich zur Stimme | „Musik auf 30 Prozent“ oder Regler in der App; die Stimme ist getrennt (`audio.lautstaerke`) |
| Musik „spielt“, aber kein Ton | im Log nach „Musik spielt über“ bzw. „keine Audioausgabe“ suchen, `daten/mpv.log` ansehen; `wpctl status` muss unter Streams „mpv“ zeigen |
| Wake Word bei laufender Musik schlecht erkannt | leiser drehen; sonst Punkt 23 in [OFFENE_PUNKTE.md](OFFENE_PUNKTE.md) (Echounterdrückung) |

Von Hand prüfen: `sudo assistent-musik-einhaengen status`, `systemctl status mnt-musik.mount`, `ls /mnt/musik`.
Abmelden/Trennen: Knopf **Trennen** im Webinterface oder `sudo assistent-musik-einhaengen aushaengen`.
