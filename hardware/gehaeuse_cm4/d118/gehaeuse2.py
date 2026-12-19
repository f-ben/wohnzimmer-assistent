"""Kompaktes Gehäuse für den Wohnzimmer-Assistenten (CM4 auf Waveshare CM4-NANO + reSpeaker XVF3800 + Visaton FRS 7 A).
Parametrisch: Maße oben anpassen, dann  python gehaeuse.py  → STL-Dateien in ./stl/ 
Benötigt: pip install manifold3d trimesh numpy 
Aufbau von unten nach oben: 
  fuss        Bodenplatte mit Schallkegel und 4 Säulen (Lautsprecher strahlt nach unten, 360° Klang) 
  koerper     Rohr mit Schallwand (unten), geschlossener Lautsprecherkammer, Auflage für die Trennplatte, 
              Pi-Bereich mit Lüftungsschlitzen und Kabeldurchführung 
  trennplatte Deckel der Lautsprecherkammer, trägt CM4 + CM4-NANO (55 × 40 mm, Löcher wie das CM4) 
  deckel      Lochgitter oben, nimmt die XVF3800-Platine auf (Ø100), Schallschlitze rundum 
  klemme      3× Klemmfinger, halten die XVF3800-Platine im Deckel 
""" 
from __future__ import annotations 
import math 
from pathlib import Path 
import numpy as np 
from manifold3d import CrossSection, Manifold, OpType 
# ------------------------------------------------------------------ Parameter (mm) 
FN_GROSS = 240          # Segmente für große Rundungen 
FN_KLEIN = 48           # Segmente für Löcher 
# Außenradius aus dem Platz, den der USB-C-Stecker am Rand der XVF3800 braucht: 
# Platinenrand r = 50 + Stecker (FPC-Flachbandkabel, 90° gewinkelt) + Luft + Wand = Ø118. 
# Mit einem normalen gewinkelten USB-C-Stecker (12 mm) waren es Ø131 (Ordner ../d131/). 
XVF_STECKER = 6.0       # Überstand des gewinkelten FPC-Steckers hinter dem Platinenrand 
XVF_STECKER_LUFT = 0.6 
WAND = 2.4 
R = 50.0 + XVF_STECKER + XVF_STECKER_LUFT + WAND   # 59.0 → Ø118 
RI = R - WAND           # Innenradius 56.6 
SPIEL = 0.3             # Passungsspiel für Steckteile 
# Fuß 
FUSS_DICKE = 4.0 
FUSS_R = R - 4.0        # etwas kleiner als der Körper → "schwebende" Optik 
FUSS_SPALT = 8.0        # Höhe des Schallaustritts zwischen Fuß und Körper (Ringfläche ≈ 2,7 cm², Membran ≈ 1,7 cm²) 
KEGEL_R = 32.0 
KEGEL_ABSTAND = 3.0     # Kegelspitze unterhalb der Schallwand 
SAEULE_R = 47.0         # Lage der Säulen/Schrauben (innerhalb des Fußes, neben dem Lautsprecherkorb) 
SAEULE_D = 10.0 
M3_DURCH = 3.4 
M3_KERN = 2.6           # Vorbohrung für M3 (gewindeformend in PLA/PETG) 
M3_KOPF_D = 6.5 
M3_KOPF_T = 3.0 
FUESSCHEN_D = 12.5      # Vertiefung für Gummifüße Ø12 
FUESSCHEN_T = 1.0 
# Körper 
KOERPER_H = None        # wird unten aus Kammer, Elektronik und Deckel berechnet 
SCHALLWAND = 3.0 
KAMMER_H = 40.0         # Innenhöhe der Lautsprecherkammer (≈ 0,40 l brutto) 
LEISTE = 2.0            # Auflage-Leiste für die Trennplatte (radial) 
TRENN_DICKE = 3.0 
LS_AUSSCHNITT_D = 61.0  # Visaton FRS 7 A (Art. 2412): Schallwandöffnung Ø61
LS_RAHMEN = 66.5        # quadratischer Korb 66,5 × 66,5 mm, Einbautiefe 32 mm (passt in KAMMER_H)
LS_LOCHKREIS_D = 75.7   # 4 Langlöcher 4,5 × 5,8 in den Korbecken auf Lochkreis Ø75,7
LS_LOCH_WINKEL = (0, 90, 180, 270)   # Korb um 45° gedreht: Ecken zwischen den Fuß-Domen (45°, 135° …)
LS_LOCH_D = M3_KERN     # M3 gewindeformend von innen; für Schraube + Mutter M3_DURCH eintragen
DOM_D = 10.0 
DOM_H = 13.0            # Schraubdome in der Kammer (von unten gemessen) 
LUEFTUNG_Z = None            # kein Lochband im Körper: die Elektronik liegt jetzt auf Höhe des Deckel-Lochbands 
LOCH_D = 2.4                 # Lochdurchmesser im Mantel (waagrecht, druckt ohne Stützen) 
LOCH_RASTER = 4.2 
FASE_UNTEN = 2.0             # Fase an der Unterkante des Körpers 
KABEL_W = 15.0          # Durchführung für das USB-C-Netzkabel (Stecker passt hindurch) 
KABEL_H = 9.0 
KABEL_WINKEL = 180.0    # hinten 
# CM4 auf Waveshare CM4-NANO: Platine so groß wie das CM4, Löcher wie beim CM4 (48 × 33 mm, M2,5) 
PI_L, PI_B = 55.0, 40.0 
PI_MITTE = (0.0, 0.0)    # mittig: an jeder Kante ≥ 35 mm Platz für Stecker – Buchsenlage egal 
PI_LOCH = [(3.5, 3.5), (51.5, 3.5), (3.5, 36.5), (51.5, 36.5)] 
PI_DOM_D = 6.0 
PI_DOM_H = 5.0 
PI_PLATINE = 1.6 
STAPEL_H = 14.0          # über der CM4-NANO-Platine: CM4, flacher Kühlkörper, Stiftleiste 
LUFT_XVF = 4.0           # Luft zwischen höchstem Punkt und XVF3800-Unterseite 
M25_KERN = 2.2 
KABELLOCH_LS = (32.5, -32.5)  # Durchführung Lautsprecherkabel in der Trennplatte (r = 46, neben dem CM4) 
KABELLOCH_D = 6.0 
# Deckel + XVF3800 
DECKEL_H = 20.0 
DECKEL_PLATTE = 2.0 
FASE_OBEN = 2.5 
XVF_D = 100.0 
XVF_DICKE = 1.6          # Platine (Zeichnung: 1.2) mit Reserve 
XVF_LUFT = 1.0           # Abstand Platine – Gitter 
GITTER_R = 50.0          # Lochfeld (Mikrofone sitzen bei r ≈ 46,7) 
GITTER_LOCH = 2.2 
GITTER_RASTER = 4.0 
ZAPFEN_H = 6.0           # Steckzapfen des Deckels in den Körper 
ZAPFEN_DICKE = 1.8 
DOM_DECKEL_R = 53.3      # Dome zentrieren zugleich die Platine (Innenkante r = 50,3), mit Steg zur Wand 
DOM_DECKEL_D = 6.0 
SCHLITZ_Z = (5.0, 14.4)  # Lochband im Deckelrand (öffnet die Platinen-Rückseite mit den Mikrofoneinlässen) 
LOCH_FAKTOR_GROSS = 2.0  # Variante 4_deckel_grosse_loecher: Gitter- und Randlöcher mit doppeltem Durchmesser, 
                         # Stege zwischen den Löchern bleiben gleich breit (Raster wächst mit) 
LOCH_FAKTOR_SEHR_GROSS = 4.0  # Variante 4_deckel_sehr_grosse_loecher: nochmal doppelt so groß (4× Original); 
                              # das Randloch (Ø9,6) ist etwas höher als SCHLITZ_Z und ragt je 0,1 mm darüber 
# Körperhöhe so, dass die XVF3800 direkt über dem CM4-Stapel liegt. Der 90°-USB-C-Stecker der XVF3800 
# hängt am Rand nach unten – neben dem Stapel, der in der Mitte sitzt. 
_xvf_unten_im_deckel = DECKEL_H - DECKEL_PLATTE - XVF_LUFT - XVF_DICKE 
KOERPER_H = round(SCHALLWAND + KAMMER_H + TRENN_DICKE + PI_DOM_H + PI_PLATINE + STAPEL_H + LUFT_XVF 
                  - _xvf_unten_im_deckel, 2) 
KABEL_Z = KOERPER_H - 3.7   # Mitte der Kabeldurchführung: oben offen, reicht in den Steckzapfen des Deckels 
# Klemmfinger 
# Klemmfinger: außen rund (Radius 3 um die Schraube), damit sie in den engen Rand passen 
KLEMME_B, KLEMME_L, KLEMME_T = 8.0, 12.5, 2.5 
KLEMME_LOCH = 3.0        # Schraubenmitte vom äußeren Ende 
AUS = Path(__file__).resolve().parent / "stl"
 
# ------------------------------------------------------------------ Helfer
def zyl(h, r, r2=None, fn=FN_KLEIN, z=0.0, x=0.0, y=0.0): 
    return Manifold.cylinder(h, r, r if r2 is None else r2, fn).translate((x, y, z)) 

def ring(h, r_aussen, r_innen, fn=FN_GROSS, z=0.0): 
    return zyl(h, r_aussen, fn=fn, z=z) - zyl(h + 0.02, r_innen, fn=fn, z=z - 0.01) 

def vereinigen(teile): 
    teile = [t for t in teile if not t.is_empty()] 
    return Manifold.batch_boolean(teile, OpType.Add) if len(teile) > 1 else teile[0] 

def polar(r, winkel): 
    a = math.radians(winkel) 
    return r * math.cos(a), r * math.sin(a) 

def langloch_vertikal(breite, z0, z1, tiefe): 
    """Senkrechtes Langloch mit runden Enden, radial ausgerichtet (Achse x).""" 
    r = breite / 2 
    a = Manifold.cylinder(tiefe, r, r, FN_KLEIN).rotate((0, 90, 0)).translate((-tiefe / 2, 0, z0 + r)) 
    b = Manifold.cylinder(tiefe, r, r, FN_KLEIN).rotate((0, 90, 0)).translate((-tiefe / 2, 0, z1 - r)) 
    return Manifold.batch_hull([a, b]) 

def langloch_flach(breite, r0, r1, h, z=0.0): 
    """Waagrechtes Langloch entlang x von r0 bis r1.""" 
    a = zyl(h, breite / 2, z=z, x=r0) 
    b = zyl(h, breite / 2, z=z, x=r1) 
    return Manifold.batch_hull([a, b]) 

def lochband(z0, z1, d=LOCH_D, raster=LOCH_RASTER, fn=16, mittig=False): 
    """Waagrechte Löcher im Sechseckraster rund um den Mantel zwischen z0 und z1. 
    mittig=True verteilt den Rest gleichmäßig oben und unten (sonst beginnen die Reihen bei z0).""" 
    loch = Manifold.cylinder(WAND * 4, d / 2, d / 2, fn).rotate((0, 90, 0)).translate((R - WAND * 2, 0, 0)) 
    zeilen_abstand = raster * 0.866 
    n_zeilen = int((z1 - z0 - d) / zeilen_abstand) + 1 
    n_umfang = int(2 * math.pi * R / raster) 
    rest = (z1 - z0 - d - (n_zeilen - 1) * zeilen_abstand) / 2 if mittig else 0.0 
    teile = [] 
    for j in range(n_zeilen): 
        z = z0 + rest + d / 2 + j * zeilen_abstand 
        versatz = 180.0 / n_umfang if j % 2 else 0.0 
        for i in range(n_umfang): 
            teile.append(loch.translate((0, 0, z)).rotate((0, 0, versatz + 360.0 * i / n_umfang))) 
    return vereinigen(teile) 

def rund_um(form, radius, anzahl, start=0.0, auslassen=None): 
    teile = [] 
    for i in range(anzahl): 
        w = start + 360.0 * i / anzahl 
        if auslassen and auslassen(w): 
            continue 
        teile.append(form.translate((radius, 0, 0)).rotate((0, 0, w))) 
    return vereinigen(teile) 

def profil(punkte, fn=FN_GROSS): 
    return Manifold.revolve(CrossSection([punkte]), fn) 

# ------------------------------------------------------------------ Teile 
def fuss(): 
    # Bodenplatte mit unterer Fase 
    platte = profil([(0, 0), (FUSS_R - 1.5, 0), (FUSS_R, 1.5), (FUSS_R, FUSS_DICKE), (0, FUSS_DICKE)]) 
    # Schallkegel, leicht konkav (3 Stufen) für weichere Umlenkung 
    # Stufenhöhen im selben Verhältnis wie beim ersten Entwurf (3,5 / 7 / 9 mm bei 12 mm Spalt) 
    kh = FUSS_SPALT - KEGEL_ABSTAND 
    kegel = profil([(0, FUSS_DICKE - 0.01), (KEGEL_R, FUSS_DICKE - 0.01), (KEGEL_R * 0.55, FUSS_DICKE + kh * 3.5 / 9), 
                    (KEGEL_R * 0.25, FUSS_DICKE + kh * 7.0 / 9), (1.0, FUSS_DICKE + kh), (0, FUSS_DICKE + kh)]) 
    saeulen, loecher = [], [] 
    for w in (45, 135, 225, 315): 
        x, y = polar(SAEULE_R, w) 
        saeulen.append(zyl(FUSS_SPALT + 0.01, SAEULE_D / 2, z=FUSS_DICKE - 0.01, x=x, y=y)) 
        loecher.append(zyl(FUSS_DICKE + FUSS_SPALT + 2, M3_DURCH / 2, z=-1, x=x, y=y)) 
        loecher.append(zyl(M3_KOPF_T + 0.01, M3_KOPF_D / 2, z=-0.01, x=x, y=y)) 
    for w in (0, 90, 180, 270): 
        x, y = polar(SAEULE_R, w) 
        loecher.append(zyl(FUESSCHEN_T + 0.01, FUESSCHEN_D / 2, z=-0.01, x=x, y=y)) 
    return vereinigen([platte, kegel] + saeulen) - vereinigen(loecher) 

def koerper(): 
    leiste_z = SCHALLWAND + KAMMER_H 
    # Rohr mit Leiste (Fase 45° nach unten → druckbar ohne Stützen) 
    aussen = profil([(0, 0), (R - FASE_UNTEN, 0), (R, FASE_UNTEN), (R, KOERPER_H), (0, KOERPER_H)]) 
    innen = profil([ 
        (0, SCHALLWAND), (RI, SCHALLWAND), (RI, leiste_z - LEISTE), (RI - LEISTE, leiste_z), 
        (RI - LEISTE, leiste_z + 0.01), (RI, leiste_z + 0.01), (RI, KOERPER_H + 1), (0, KOERPER_H + 1), 
    ]) 
    k = aussen - innen 
    # Schraubdome für den Fuß (Sackloch von unten, oben geschlossen → Kammer bleibt dicht) 
    dome, weg = [], [] 
    for w in (45, 135, 225, 315): 
        x, y = polar(SAEULE_R, w) 
        dome.append(zyl(DOM_H, DOM_D / 2, x=x, y=y)) 
        weg.append(zyl(DOM_H - 1.5 + 0.01, M3_KERN / 2, z=-0.01, x=x, y=y)) 
    k = vereinigen([k] + dome) - vereinigen(weg) 
    # Lautsprecherausschnitt mit Fase auf der Außenseite (unten) 
    ausschnitt = profil([(0, -0.01), (LS_AUSSCHNITT_D / 2 + 2.0, -0.01), (LS_AUSSCHNITT_D / 2, 2.0), 
                         (LS_AUSSCHNITT_D / 2, SCHALLWAND + 0.01), (0, SCHALLWAND + 0.01)], FN_KLEIN * 3) 
    # Befestigungslöcher auf dem Lochkreis des FRS 7 A (Korb sitzt innen auf der Schallwand)
    ls_loecher = [zyl(SCHALLWAND + 0.02, LS_LOCH_D / 2, z=-0.01,
                      x=polar(LS_LOCHKREIS_D / 2, w)[0], y=polar(LS_LOCHKREIS_D / 2, w)[1])
                  for w in LS_LOCH_WINKEL]
    k = k - vereinigen([ausschnitt] + ls_loecher)
    if LUEFTUNG_Z: 
        k = k - lochband(*LUEFTUNG_Z) 
    return k - kabel_ausschnitt() 

def kabel_ausschnitt(): 
    """Kabeldurchführung hinten (Körperkoordinaten). Reicht bis in den Steckzapfen des Deckels – 
    dort wird sie mit ausgeschnitten, die Kerbe legt zugleich die Drehlage des Deckels fest.""" 
    r = KABEL_H / 2 
    a = Manifold.cylinder(WAND * 4, r, r, FN_KLEIN).rotate((0, 90, 0)).translate((-WAND * 2, -(KABEL_W / 2 - r), KABEL_Z)) 
    b = Manifold.cylinder(WAND * 4, r, r, FN_KLEIN).rotate((0, 90, 0)).translate((-WAND * 2, KABEL_W / 2 - r, KABEL_Z)) 
    return Manifold.batch_hull([a, b]).translate((R - WAND / 2, 0, 0)).rotate((0, 0, KABEL_WINKEL)) 

def trennplatte(): 
    p = zyl(TRENN_DICKE, RI - SPIEL, fn=FN_GROSS) 
    ox, oy = PI_MITTE[0] - PI_L / 2, PI_MITTE[1] - PI_B / 2 
    dome, weg = [], [] 
    for lx, ly in PI_LOCH: 
        dome.append(zyl(PI_DOM_H + 0.01, PI_DOM_D / 2, z=TRENN_DICKE - 0.01, x=ox + lx, y=oy + ly)) 
        weg.append(zyl(TRENN_DICKE + PI_DOM_H + 1, M25_KERN / 2, z=0.8, x=ox + lx, y=oy + ly)) 
    weg.append(zyl(TRENN_DICKE + 1, KABELLOCH_D / 2, z=-0.5, x=KABELLOCH_LS[0], y=KABELLOCH_LS[1])) 
    return vereinigen([p] + dome) - vereinigen(weg) 

def deckel_einbaulage(loch_faktor=1.0): 
    """Deckel in Einbaulage (z=0 = Unterkante auf dem Körper). 
    loch_faktor vergrößert den Durchmesser der Gitter- und Randlöcher. Die Stege bleiben gleich breit, 
    die Außenkante des Lochfelds bleibt, wo sie ist (Abstand zu Nasen und Domen wie beim Original). 
    Schraublöcher und Kabelkerbe bleiben unverändert.""" 
    h = DECKEL_H 
    schale = profil([(0, 0), (R, 0), (R, h - FASE_OBEN), (R - FASE_OBEN, h), (0, h)]) 
    innen = zyl(h - DECKEL_PLATTE + 0.01, RI, fn=FN_GROSS, z=-0.01) 
    d = schale - innen 
    # Steckzapfen nach unten in den Körper, oben mit dem Deckelrand verbunden 
    # (45°-Übergang zur Wand, damit der Deckel kopfüber ohne Stützen druckbar ist) 
    ri_z = RI - SPIEL - ZAPFEN_DICKE 
    d = d + profil([(ri_z, -ZAPFEN_H), (RI - SPIEL, -ZAPFEN_H), (RI - SPIEL, 0.0), (RI + 0.5, 0.0), 
                    (RI + 0.5, RI + 0.5 - ri_z), (ri_z, 0.0)]) 
    # Lochgitter (Sechseckraster) 
    g_loch = GITTER_LOCH * loch_faktor 
    g_raster = GITTER_RASTER + g_loch - GITTER_LOCH          # Steg bleibt gleich breit 
    g_feld = GITTER_R - (g_loch - GITTER_LOCH) / 2           # Außenkante des Lochfelds bleibt 
    g_fn = round(16 * loch_faktor) 
    abstand_nase = 2.0 + g_loch / 2 + 0.1                    # Nase Ø4 + Loch + 0,1 mm Steg 
    loecher = [] 
    zeilen = int(g_feld / (g_raster * 0.866)) + 1 
    for j in range(-zeilen, zeilen + 1): 
        y = j * g_raster * 0.866 
        versatz = g_raster / 2 if j % 2 else 0.0 
        for i in range(-zeilen - 1, zeilen + 2): 
            x = i * g_raster + versatz 
            frei_von_nasen = all(math.hypot(x - nx, y - ny) > abstand_nase for nx, ny in 
                                 [polar(XVF_D / 2 - 2.5, w) for w in (0, 90, 180, 270)]) 
            if math.hypot(x, y) <= g_feld and frei_von_nasen: 
                loecher.append(zyl(DECKEL_PLATTE + 1, g_loch / 2, fn=g_fn, z=h - DECKEL_PLATTE - 0.5, x=x, y=y)) 
    d = d - vereinigen(loecher) 
    # Platinenlage: Oberseite der Platine XVF_LUFT unter dem Gitter 
    xvf_oben = h - DECKEL_PLATTE - XVF_LUFT 
    xvf_unten = xvf_oben - XVF_DICKE 
    # Abstandsnasen (4×) zwischen Gitter und Platine, am Platinenrand 
    nasen = [zyl(XVF_LUFT + 0.01, 2.0, x=polar(XVF_D / 2 - 2.5, w)[0], y=polar(XVF_D / 2 - 2.5, w)[1], z=xvf_oben) 
             for w in (0, 90, 180, 270)] 
    # Schraubdome für die Klemmfinger (3×), von der Decke bis zur Platinenunterseite 
    dome, weg = [], [] 
    for w in (90, 210, 330): 
        x, y = polar(DOM_DECKEL_R, w) 
        dom_h = h - DECKEL_PLATTE - xvf_unten + 0.01 
        # Steg vom Dom bis in die Wand (sonst bliebe ein 0,3-mm-Spalt, der sich schlecht druckt) 
        steg = Manifold.cube((RI + 1.0 - DOM_DECKEL_R, DOM_DECKEL_D, dom_h)).translate( 
            (DOM_DECKEL_R, -DOM_DECKEL_D / 2, xvf_unten)).rotate((0, 0, w)) 
        dome.append(Manifold.batch_hull([zyl(dom_h, DOM_DECKEL_D / 2, z=xvf_unten, x=x, y=y), steg])) 
        # Sackloch bis 0,6 mm unter die Oberfläche (Gitterplatte bleibt außen geschlossen) 
        weg.append(zyl(h - 0.6 - xvf_unten, M3_KERN / 2, z=xvf_unten - 0.01, x=x, y=y)) 
    d = vereinigen([d] + nasen + dome) - vereinigen(weg) 
    # Lochband im Rand (öffnet den Raum unter der Platine nach außen) 
    if loch_faktor == 1.0: 
        d = d - lochband(*SCHLITZ_Z) 
    else: 
        r_loch = LOCH_D * loch_faktor 
        # +0,05 mm: Lochscheitel nicht genau auf eine 0,2-mm-Schichtmitte legen (dort verrechnen sich Slicer) 
        d = d - lochband(SCHLITZ_Z[0] + 0.05, SCHLITZ_Z[1] + 0.05, d=r_loch, raster=LOCH_RASTER + r_loch - LOCH_D, 
                         fn=20, mittig=True)   # 20 Segmente: Scheitel-Facetten 9° geneigt, keine Flachbrücke 
    # Kerbe im Steckzapfen für die Kabeldurchführung des Körpers 
    d = d - kabel_ausschnitt().translate((0, 0, -KOERPER_H)) 
    return d 

def deckel(loch_faktor=1.0): 
    """Druckausrichtung: Gitter nach unten auf dem Druckbett.""" 
    return deckel_einbaulage(loch_faktor).rotate((180, 0, 0)).translate((0, 0, DECKEL_H)) 

def deckel_grosse_loecher(): 
    """Variante des Deckels mit doppelt so großen Löchern (LOCH_FAKTOR_GROSS).""" 
    return deckel(LOCH_FAKTOR_GROSS) 

def deckel_sehr_grosse_loecher(): 
    """Variante des Deckels mit viermal so großen Löchern wie das Original (LOCH_FAKTOR_SEHR_GROSS).""" 
    return deckel(LOCH_FAKTOR_SEHR_GROSS) 

def klemme(): 
    # innen eckig (liegt unter dem Platinenrand), außen rund um die Schraube 
    loch_x = KLEMME_L - KLEMME_LOCH 
    k = Manifold.batch_hull([Manifold.cube((1.0, KLEMME_B, KLEMME_T)), 
                             zyl(KLEMME_T, KLEMME_LOCH, fn=FN_KLEIN, x=loch_x, y=KLEMME_B / 2)]) 
    return k - zyl(KLEMME_T + 1, M3_DURCH / 2, z=-0.5, x=loch_x, y=KLEMME_B / 2) 

# ------------------------------------------------------------------ Ausgabe 
def als_trimesh(m: Manifold): 
    import trimesh 
    mesh = m.to_mesh() 
    v = np.asarray(mesh.vert_properties)[:, :3] 
    f = np.asarray(mesh.tri_verts) 
    return trimesh.Trimesh(vertices=v, faces=f, process=False) 

TEILE = { 
    "1_fuss": (fuss, 1), 
    "2_koerper": (koerper, 1), 
    "3_trennplatte": (trennplatte, 1), 
    "4_deckel": (deckel, 1), 
    "4_deckel_grosse_loecher": (deckel_grosse_loecher, 1),   # Alternative zu 4_deckel, nur einen drucken 
    "4_deckel_sehr_grosse_loecher": (deckel_sehr_grosse_loecher, 1),   # ebenso 
    "5_klemme": (klemme, 3), 
} 

def baugruppe(): 
    """Alle Teile in Einbaulage (für Vorschau und Kollisionsprüfung).""" 
    z_k = FUSS_DICKE + FUSS_SPALT 
    return { 
        "fuss": fuss(), 
        "koerper": koerper().translate((0, 0, z_k)), 
        "trennplatte": trennplatte().translate((0, 0, z_k + SCHALLWAND + KAMMER_H)), 
        "deckel": deckel_einbaulage().translate((0, 0, z_k + KOERPER_H)), 
    } 

if __name__ == "__main__": 
    AUS.mkdir(exist_ok=True) 
    for name, (fn, anzahl) in TEILE.items(): 
        m = fn() 
        t = als_trimesh(m) 
        t.export(AUS / f"{name}.stl") 
        bb = m.bounding_box() 
        print(f"{name:15s} {anzahl}x  Status={m.status().name}  Volumen={m.volume() / 1000:7.1f} cm³  " 
              f"Dreiecke={m.num_tri():7d}  Maße={bb[3] - bb[0]:.1f} x {bb[4] - bb[1]:.1f} x {bb[5] - bb[2]:.1f} mm") 
