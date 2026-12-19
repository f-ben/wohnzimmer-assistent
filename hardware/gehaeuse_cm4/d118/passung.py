"""Kollisions- und Druckbarkeitsprüfung mit Platzhaltern für CM4, Lautsprecher und XVF3800."""
import math
from pathlib import Path
import numpy as np
import gehaeuse as G
from manifold3d import Manifold

bg = G.baugruppe()
z_k = G.FUSS_DICKE + G.FUSS_SPALT
z_trenn_oben = z_k + G.SCHALLWAND + G.KAMMER_H + G.TRENN_DICKE
z_pi = z_trenn_oben + G.PI_DOM_H

def box(x0, y0, z0, x1, y1, z1):
    return Manifold.cube((x1 - x0, y1 - y0, z1 - z0)).translate((x0, y0, z0))

px0 = G.PI_MITTE[0] - G.PI_L / 2; py0 = G.PI_MITTE[1] - G.PI_B / 2
px1, py1 = px0 + G.PI_L, py0 + G.PI_B
oben = z_pi + G.PI_PLATINE + G.STAPEL_H
dummies = {
    "CM4-NANO + CM4 (55 × 40, 15,6 mm hoch)": box(px0, py0, z_pi, px1, py1, oben),
    # Gerade Stecker inkl. Knickschutz. Grenze ist der Steckzapfen des Deckels (Innenkante r = 54,5):
    # an den kurzen Kanten (±x, 40 mm lang) bis 26 mm, an den langen Kanten (±y, 55 mm lang) bis 33 mm.
    "USB-C gerade 26 mm an +x-Kante": box(px1, -5, z_pi + 1.6, px1 + 26, 5, z_pi + 1.6 + 7),
    "USB-C gerade 26 mm an −x-Kante": box(px0 - 26, -5, z_pi + 1.6, px0, 5, z_pi + 1.6 + 7),
    "USB-C gerade 33 mm an ±y-Kante": box(-5, py1, z_pi + 1.6, 5, py1 + 33, z_pi + 1.6 + 7),
    "USB-A 90° gewinkelt 22 mm an +x-Kante": box(px1, -8, z_pi + 1.6, px1 + 22, 8, z_pi + 1.6 + 9),
    "USB-A 90° gewinkelt 22 mm an −x-Kante": box(px0 - 22, -8, z_pi + 1.6, px0, 8, z_pi + 1.6 + 9),
    "USB-A gerade 26 mm an ±x-Kante": box(px1, -8, z_pi + 1.6, px1 + 26, 8, z_pi + 1.6 + 8),
    "USB-A gerade 33 mm an ±y-Kante": box(-8, py0 - 33, z_pi + 1.6, 8, py0, z_pi + 1.6 + 8),
    "Lautsprecher 52,5 mm Korb, 32 mm tief": box(-26.25, -26.25, z_k + G.SCHALLWAND, 26.25, 26.25, z_k + G.SCHALLWAND + 32),
    "XVF3800 Platine Ø99": Manifold.cylinder(G.XVF_DICKE, 49.5, 49.5, 96).translate(
        (0, 0, z_k + G.KOERPER_H + G.DECKEL_H - G.DECKEL_PLATTE - G.XVF_LUFT - G.XVF_DICKE)),
    # FPC-Flachbandkabel, USB-C 90° gewinkelt: Stecker bis XVF_STECKER hinter dem Platinenrand, 12 mm breit
    "USB-C 90° FPC am XVF-Rand": box(49.5, -6, z_k + G.KOERPER_H + 6, 50 + G.XVF_STECKER, 6, z_k + G.KOERPER_H + 15.4),
}
# Klemmfinger in Einbaulage: Schraube unter dem Deckeldom, Finger zeigt zur Mitte, liegt unter der Platine
z_xvf_unten = z_k + G.KOERPER_H + G.DECKEL_H - G.DECKEL_PLATTE - G.XVF_LUFT - G.XVF_DICKE
for w in (90, 210, 330):
    k = G.klemme().translate((G.DOM_DECKEL_R - (G.KLEMME_L - G.KLEMME_LOCH), -G.KLEMME_B / 2,
                              z_xvf_unten - G.KLEMME_T)).rotate((0, 0, w))
    dummies[f"Klemmfinger bei {w}°"] = k
huelle = Manifold.cylinder(500, G.RI, G.RI, 240)
for name, d in dummies.items():
    treffer = []
    for teil, m in bg.items():
        v = (m ^ d).volume()
        if v > 0.5:
            treffer.append(f"{teil}: {v:.0f} mm³")
    ausserhalb = (d - huelle).volume()
    print(f"{name:42s} {'frei' if not treffer else 'KOLLISION ' + ', '.join(treffer)}"
          f"{'' if ausserhalb < 0.5 else f'  (ragt {ausserhalb:.0f} mm³ über den Innenradius)'}")

# Teile untereinander
namen = list(bg)
for i in range(len(namen)):
    for j in range(i + 1, len(namen)):
        v = (bg[namen[i]] ^ bg[namen[j]]).volume()
        if v > 0.5:
            print(f"Überschneidung {namen[i]} / {namen[j]}: {v:.1f} mm³")
print("Teile untereinander geprüft.")

# Abstände
print(f"Kammer: Schallwand-Oberseite bis Trennplatte = {G.KAMMER_H} mm, Volumen ≈ "
      f"{(math.pi * (G.RI) ** 2 * G.KAMMER_H) / 1e6:.2f} l (brutto)")
print(f"Elektronikbereich: Trennplatte oben bis Zapfen = {G.KOERPER_H - G.ZAPFEN_H - G.SCHALLWAND - G.KAMMER_H - G.TRENN_DICKE:.1f} mm")
print(f"Gesamthöhe = {G.FUSS_DICKE + G.FUSS_SPALT + G.KOERPER_H + G.DECKEL_H:.1f} mm, Ø {2 * G.R:.0f} mm")

# Überhänge in Druckausrichtung (Flächen, die steiler als 45° nach unten zeigen und nicht auf dem Bett liegen)
import trimesh
for teil in ["1_fuss", "2_koerper", "3_trennplatte", "4_deckel", "4_deckel_grosse_loecher",
             "4_deckel_sehr_grosse_loecher", "5_klemme"]:
    t = trimesh.load_mesh(Path(__file__).resolve().parent / "stl" / f"{teil}.stl")
    n = t.face_normals
    zmin = t.triangles[:, :, 2].min(axis=1)
    ueber = (n[:, 2] < -0.71) & (zmin > 0.05)
    fl = t.area_faces[ueber]
    waag = (n[:, 2] < -0.99) & (zmin > 0.05)
    print(f"{teil:14s} Überhang >45°: {fl.sum():6.1f} mm², davon waagrecht (Brücken): {t.area_faces[waag].sum():6.1f} mm²")
