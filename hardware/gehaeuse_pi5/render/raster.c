// Minimaler Z-Buffer-Renderer für Vorschaubilder.
// Eingabe (stdin, binär): int W, int H, float cam[9] (eye xyz, target xyz, up xyz), float fov_deg,
//   int ntri, dann ntri * (9 float Ecken + 3 float Farbe)
// Ausgabe (stdout): W*H*3 Bytes RGB
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct { float x, y, z; } v3;
static v3 sub(v3 a, v3 b) { return (v3){a.x - b.x, a.y - b.y, a.z - b.z}; }
static v3 cross(v3 a, v3 b) { return (v3){a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x}; }
static float dot(v3 a, v3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
static v3 norm(v3 a) { float l = sqrtf(dot(a, a)); return l > 0 ? (v3){a.x / l, a.y / l, a.z / l} : a; }

int main(void) {
  int W, H, n; float cam[9], fov;
  if (fread(&W, 4, 1, stdin) != 1 || fread(&H, 4, 1, stdin) != 1) return 1;
  if (fread(cam, 4, 9, stdin) != 9 || fread(&fov, 4, 1, stdin) != 1 || fread(&n, 4, 1, stdin) != 1) return 1;
  float *t = malloc((size_t)n * 12 * 4);
  if (fread(t, 4, (size_t)n * 12, stdin) != (size_t)n * 12) return 1;
  v3 eye = {cam[0], cam[1], cam[2]}, tgt = {cam[3], cam[4], cam[5]}, up = {cam[6], cam[7], cam[8]};
  v3 f = norm(sub(tgt, eye)), r = norm(cross(f, up)), u = cross(r, f);
  float sc = (H / 2.0f) / tanf(fov * 0.5f * 3.14159265f / 180.0f);
  float *zb = malloc((size_t)W * H * 4); unsigned char *img = malloc((size_t)W * H * 3);
  float *nb = calloc((size_t)W * H, 4);  // Tiefe für Kantenlinien
  for (int i = 0; i < W * H; i++) { zb[i] = 1e30f; img[3*i] = 246; img[3*i+1] = 245; img[3*i+2] = 242; }
  v3 L1 = norm((v3){-0.45f, -0.6f, 0.75f}), L2 = norm((v3){0.7f, 0.3f, 0.3f});
  for (int k = 0; k < n; k++) {
    float *p = t + (size_t)k * 12; v3 P[3]; float sx[3], sy[3], sz[3];
    for (int j = 0; j < 3; j++) {
      P[j] = (v3){p[3*j], p[3*j+1], p[3*j+2]};
      v3 d = sub(P[j], eye); float zc = dot(d, f); if (zc < 1) goto skip;
      sx[j] = W / 2.0f + sc * dot(d, r) / zc; sy[j] = H / 2.0f - sc * dot(d, u) / zc; sz[j] = zc;
    }
    {
      v3 nrm = norm(cross(sub(P[1], P[0]), sub(P[2], P[0])));
      v3 vd = norm(sub(eye, P[0]));
      if (dot(nrm, vd) < 0) nrm = (v3){-nrm.x, -nrm.y, -nrm.z};
      float li = 0.32f + 0.55f * fmaxf(0, dot(nrm, L1)) + 0.18f * fmaxf(0, dot(nrm, L2));
      float spec = powf(fmaxf(0, dot(norm((v3){L1.x + vd.x, L1.y + vd.y, L1.z + vd.z}), nrm)), 40) * 0.18f;
      float cr = fminf(1, p[9] * li + spec), cg = fminf(1, p[10] * li + spec), cb = fminf(1, p[11] * li + spec);
      int x0 = (int)fmaxf(0, floorf(fminf(sx[0], fminf(sx[1], sx[2]))));
      int x1 = (int)fminf(W - 1, ceilf(fmaxf(sx[0], fmaxf(sx[1], sx[2]))));
      int y0 = (int)fmaxf(0, floorf(fminf(sy[0], fminf(sy[1], sy[2]))));
      int y1 = (int)fminf(H - 1, ceilf(fmaxf(sy[0], fmaxf(sy[1], sy[2]))));
      float area = (sx[1] - sx[0]) * (sy[2] - sy[0]) - (sx[2] - sx[0]) * (sy[1] - sy[0]);
      if (fabsf(area) < 1e-9f) goto skip;
      for (int y = y0; y <= y1; y++) for (int x = x0; x <= x1; x++) {
        float px = x + 0.5f, py = y + 0.5f;
        float w0 = ((sx[1] - px) * (sy[2] - py) - (sx[2] - px) * (sy[1] - py)) / area;
        float w1 = ((sx[2] - px) * (sy[0] - py) - (sx[0] - px) * (sy[2] - py)) / area;
        float w2 = 1 - w0 - w1;
        if (w0 < 0 || w1 < 0 || w2 < 0) continue;
        float z = 1.0f / (w0 / sz[0] + w1 / sz[1] + w2 / sz[2]);
        int i = y * W + x;
        if (z < zb[i]) {
          zb[i] = z; nb[i] = z;
          img[3*i] = (unsigned char)(cr * 255); img[3*i+1] = (unsigned char)(cg * 255); img[3*i+2] = (unsigned char)(cb * 255);
        }
      }
    }
  skip:;
  }
  // Silhouetten: Tiefensprünge abdunkeln
  for (int y = 1; y < H - 1; y++) for (int x = 1; x < W - 1; x++) {
    int i = y * W + x; float z = zb[i]; if (z > 1e29f) continue;
    float m = 0;
    int nbh[4] = {i - 1, i + 1, i - W, i + W};
    for (int q = 0; q < 4; q++) { float d = fabsf((zb[nbh[q]] > 1e29f ? z * 2 : zb[nbh[q]]) - z) / z; if (d > m) m = d; }
    if (m > 0.02f) { float k = 0.55f; img[3*i] *= k; img[3*i+1] *= k; img[3*i+2] *= k; }
  }
  fwrite(img, 1, (size_t)W * H * 3, stdout);
  return 0;
}
