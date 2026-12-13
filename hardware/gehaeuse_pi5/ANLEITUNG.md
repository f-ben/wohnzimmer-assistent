# Gehäuse Wohnzimmer-Assistent – Druck und Montage

Zylinder Ø 140 × 138 mm für **Raspberry Pi 5 + reSpeaker XVF3800 + Visaton FRS 5 X (5 cm)**.
Der Lautsprecher sitzt in einer geschlossenen Kammer unten und strahlt nach unten auf einen
Schallkegel (Rundumklang). Darüber liegt der Pi, oben unter dem Lochgitter der XVF3800 mit
seinem LED-Ring.

## Teile

| Datei | Anzahl | Druckausrichtung | Hinweis |
|---|---|---|---|
| `1_fuss.stl` | 1 | flach, Kegel nach oben | Vertiefungen unten für Gummifüße |
| `2_koerper.stl` | 1 | aufrecht, Schallwand auf dem Bett | größtes Teil, 140 × 140 × 100 mm |
| `3_trennplatte.stl` | 1 | flach, Dome nach oben | trägt den Pi |
| `4_deckel.stl` | 1 | Lochgitter nach unten | **zuerst drucken** und Passung der Platine prüfen |
| `5_klemme.stl` | 3 | flach | halten die XVF3800-Platine |

Alle Teile sind ohne Stützmaterial druckbar (Überhänge ≤ 45°, kleine Löcher, kurze Brücken).

## Druckeinstellungen

- **Material: PETG** (oder ASA). PLA wird im Pi-Bereich auf Dauer zu weich.
- Schichthöhe 0,2 mm, Düse 0,4 mm
- 4 Perimeter (die 2,4-mm-Wände werden dann voll), 20 % Gyroid
- **Stützmaterial AUS** – sonst füllt der Slicer die 2,4-mm-Löcher im Mantel
- Körper: Brim 5 mm empfohlen (hohes, dünnwandiges Teil)
- Material insgesamt unter 400 g (Obergrenze bei 100 % Füllung)

## Kleinteile

- 4× Schraube M3 × 25 (Fuß → Körper)
- 3× Schraube M3 × 6 (Klemmfinger)
- 4× Schraube M2,5 × 6 (Pi)
- 2× Schraube M3 × 12 + Mutter (Lautsprecherlaschen, optional)
- 4× Gummifüße Ø 12 mm
- Silikon oder Heißkleber zum Abdichten der Lautsprecherkammer
- **USB-Kabel USB-A auf USB-C, beide Enden 90° gewinkelt, ca. 25 cm** (Pi → XVF3800)
- 2 Litzen ca. 25 cm + JST-Stecker für den Lautsprecher

Die Schraublöcher sind für M3 auf 2,6 mm bzw. für M2,5 auf 2,2 mm vorgebohrt; die Schrauben
schneiden ihr Gewinde selbst. Nicht zu fest anziehen.

## Montage

1. **Testpassung:** Deckel drucken, XVF3800 einlegen. Die Platine liegt mit LED- und Mikrofonseite
   nach oben am Lochgitter und wird von den drei Schraubdomen zentriert.
2. **Lautsprecher:** Litzen anlöten. Den Lautsprecher von oben in den Körper setzen, Membran nach unten
   über den Ausschnitt, die Laschen in den beiden Langlöchern ausrichten. Mit M3 + Mutter verschrauben
   und den Rand rundum mit Silikon abdichten (die Langlöcher dabei mit verschließen).
3. **Trennplatte:** Lautsprecherkabel durch das kleine Loch führen, Platte auf die Leiste legen und rundum
   mit Silikon abdichten. Das Kabelloch mit Heißkleber verschließen. Die Kammer muss luftdicht sein,
   sonst fehlt Bass.
4. **Raspberry Pi:** SD-Karte vorher fertig einrichten (später nur per SSH). Pi mit 4× M2,5 auf die Dome
   schrauben – die USB-A-Buchsen zeigen zur freien Seite, die USB-C-Netzbuchse zeigt zur
   Kabeldurchführung im Mantel. Der Netzstecker reicht durch die Durchführung hindurch.
5. **XVF3800:** Platine so drehen, dass USB-C und Lautsprecherbuchse **zwischen** den drei Domen liegen.
   Die drei Klemmfinger von unten an die Dome schrauben, sie greifen gut 6 mm unter den Platinenrand.
6. **Kabel:** Gewinkeltes USB-Kabel vom Pi zum XVF3800, Lautsprecher an den JST-Anschluss.
7. **Deckel** aufstecken (Steckzapfen mit 0,3 mm Spiel). Sitzt er zu locker: ein Streifen Klebeband
   um den Zapfen.
8. **Fuß:** Gehäuse auf den Kopf legen, Fuß mit 4× M3 × 25 anschrauben, Gummifüße aufkleben.

Nach dem Zusammenbau `./install.sh` ohne Variablen ausführen, damit der XVF3800 als Ein- und
Ausgabe eingerichtet wird (Halbduplex aus).

## Nicht geprüft / bitte nachmessen

Seeed veröffentlicht für den XVF3800 nur Ø 99–100 mm und die Mikrofonlage (±33 mm), nicht die Lage
der Buchsen. Visaton nennt für den FRS 5 X den Ausschnitt 46 mm, nicht den Laschenabstand und die Tiefe.
Deshalb:

- Kammerhöhe 40 mm (Lautsprecher bis 32 mm Tiefe passt mit Luft)
- Laschen über Langlöcher von 27 bis 36 mm Radius statt fester Bohrungen
- Rund um die Platine 15 mm Platz für einen 90°-USB-C-Stecker; ein gerader Stecker passt nicht

Alle Maße sind in `gehaeuse.py` oben als Parameter änderbar. Neu erzeugen:

```bash
pip install manifold3d trimesh numpy scipy networkx
python gehaeuse.py      # schreibt stl/
python pruefen.py       # prüft jede STL auf geschlossen/massiv und schneidet sie in 0,2-mm-Schichten
```
