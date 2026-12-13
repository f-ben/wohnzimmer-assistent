"""Kollisions- und Druckbarkeitsprüfung mit Platzhaltern für Pi 5, Lautsprecher und XVF3800."""
import math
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
dummies = {
    "Pi 5 Platine + Bauteile (20 mm hoch)": box(px0, py0, z_pi, px0 + G.PI_L, py0 + G.PI_B, z_pi + 1.6 + 20),
    "USB-A-Stecker gerade (35 mm)": box(px0 + G.PI_L, py0 + 8, z_pi + 1.6, px0 + G.PI_L + 35, py0 + 48, z_pi + 1.6 + 16),
    "USB-C-Netzstecker (30 mm)": box(px0 + 6, py0 - 30, z_pi + 1.6, px0 + 17, py0, z_pi + 1.6 + 5),
    "Lautsprecher 52,5 mm Korb, 32 mm tief": box(-26.25, -26.25, z_k + G.SCHALLWAND, 26.25, 26.25, z_k + G.SCHALLWAND + 32),
    "XVF3800 Platine Ø99": Manifold.cylinder(G.XVF_DICKE, 49.5, 49.5, 96).translate(
        (0, 0, z_k + G.KOERPER_H + G.DECKEL_H - G.DECKEL_PLATTE - G.XVF_LUFT - G.XVF_DICKE)),
    "USB-C 90° am XVF-Rand (14 mm)": box(49.5, -6, z_k + G.KOERPER_H + 6, 63.5, 6, z_k + G.KOERPER_H + 15.4),
}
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
print(f"Pi-Bereich: Trennplatte oben bis Zapfen = {G.KOERPER_H - G.ZAPFEN_H - G.SCHALLWAND - G.KAMMER_H - G.TRENN_DICKE:.1f} mm")
print(f"Gesamthöhe = {G.FUSS_DICKE + G.FUSS_SPALT + G.KOERPER_H + G.DECKEL_H:.1f} mm, Ø {2 * G.R:.0f} mm")

# Überhänge in Druckausrichtung (Flächen, die steiler als 45° nach unten zeigen und nicht auf dem Bett liegen)
import trimesh
for teil in ["1_fuss", "2_koerper", "3_trennplatte", "4_deckel", "5_klemme"]:
    t = trimesh.load_mesh(f"stl/{teil}.stl")
    n = t.face_normals
    zmin = t.triangles[:, :, 2].min(axis=1)
    ueber = (n[:, 2] < -0.71) & (zmin > 0.05)
    fl = t.area_faces[ueber]
    waag = (n[:, 2] < -0.99) & (zmin > 0.05)
    print(f"{teil:14s} Überhang >45°: {fl.sum():6.1f} mm², davon waagrecht (Brücken): {t.area_faces[waag].sum():6.1f} mm²")
