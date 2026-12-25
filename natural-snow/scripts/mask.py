"""Cut a moving person or object out of a clip, as the black and white mask video that snow.py wants.

  python mask.py clip.mp4 outlines.json clip_mask.mp4

outlines.json holds rough outlines drawn by hand on a few frames, in pixels of the clip, keyed by frame number:
  {"0": [[x,y],[x,y],...], "24": [[x,y],...], "48": [[x,y],...]}
The outline is carried from frame to frame by the picture's own movement and tightened to the edge as it goes.

ALWAYS look at the *_check.jpg it writes (red = subject). Where red spills into the background, add an outline on a
frame near the spill and run again. Plain backgrounds need an outline about every 35 frames; dark or busy ones, or a
fast camera, every 6-12. One shot at a time: a cut inside the clip breaks it. Needs numpy, opencv-python and ffmpeg."""
import cv2, sys, os, json, subprocess, numpy as np
if len(sys.argv) != 4: sys.exit(__doc__)
SRC, KEYS, OUT = sys.argv[1:]; cv2.setNumThreads(2)
if os.path.abspath(OUT) == os.path.abspath(SRC): sys.exit('output is the input file')
K = {int(k): np.float32(v) / 2 for k, v in json.load(open(KEYS, encoding='utf8')).items()}
c = cv2.VideoCapture(SRC); W, H = int(c.get(3)), int(c.get(4)); F = []
while True:
    ok, f = c.read()
    if not ok: break
    F.append(cv2.resize(f, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA))
N = len(F); h, w = F[0].shape[:2]
if not K or min(K) < 0 or max(K) >= N: sys.exit(f'outlines must be on frames 0 to {N - 1}')
yy, xx = np.mgrid[0:h, 0:w].astype(np.float32); flow = cv2.DISOpticalFlow_create(1); gray = lambda f: cv2.cvtColor(f, 6)
el = lambda r: cv2.getStructuringElement(2, (2 * r + 1, 2 * r + 1)); R = max(3, round(5 * w / 735))
def tight(f, m, r):                                                     # settle the outline on the nearest real edge
    b = cv2.copyMakeBorder(m, 40, 40, 40, 40, cv2.BORDER_REPLICATE); g = np.zeros((h, w), np.uint8)
    g[cv2.dilate(b, el(r))[40:-40, 40:-40] > 0] = 2; g[m > 0] = 3; g[cv2.erode(b, el(r))[40:-40, 40:-40] > 0] = 1
    if not ((g == 1).any() and (g == 0).any()): return m
    cv2.grabCut(f, g, None, np.zeros((1, 65)), np.zeros((1, 65)), 2, 1)
    q = cv2.morphologyEx(cv2.morphologyEx(((g == 1) | (g == 3)).astype(np.uint8), cv2.MORPH_OPEN, el(1)), cv2.MORPH_CLOSE, el(3))
    n, l, s, _ = cv2.connectedComponentsWithStats(q); return (l == 1 + np.argmax(s[1:, 4])).astype(np.uint8) if n > 1 else m
KM = {}
for k, p in K.items(): m = np.zeros((h, w), np.uint8); cv2.fillPoly(m, [np.int32(p)], 1); KM[k] = tight(F[k], m, R + 1)
ks = sorted(K); expected = lambda i: float(np.interp(i, ks, [KM[k].sum() for k in ks]))
M, D = [None] * N, [N + 1] * N
for k in ks:                                                            # each outline works outward, to halfway to the next
    for s in (1, -1):
        i, m = k, KM[k]
        while 0 <= i < N and abs(i - k) <= min(abs(i - q) for q in ks):
            if abs(i - k) < D[i]: M[i], D[i] = m, abs(i - k)
            j = i + s
            if not 0 <= j < N: break
            fl = flow.calc(gray(F[j]), gray(F[i]), None)
            q = cv2.remap(m, xx + fl[..., 0], yy + fl[..., 1], cv2.INTER_NEAREST, borderMode=cv2.BORDER_REPLICATE); t = tight(F[j], q, R)
            spill = ((t > 0) & (cv2.dilate(q, el(2)) == 0)).sum() / max(q.sum(), 1)         # grew too fast: that is background
            m = t if spill < .006 and .9 < t.sum() / max(expected(j), 1) < 1.1 else q; i = j
rate = subprocess.check_output(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=r_frame_rate', '-of', 'csv=p=0', SRC], text=True).strip().strip(',')
p = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'gray', '-s', f'{W}x{H}', '-r', rate, '-i', '-',
                      '-c:v', 'libx264', '-crf', '8', '-pix_fmt', 'yuv420p', '-threads', '2', OUT], stdin=subprocess.PIPE)
for m in M: p.stdin.write(((cv2.GaussianBlur(cv2.resize(m * 255, (W, H), interpolation=cv2.INTER_CUBIC), (0, 0), 1.5) > 127) * np.uint8(255)).tobytes())
p.stdin.close(); p.wait(); T = []
for i in np.linspace(0, N - 1, 16).astype(int):
    v = F[i].copy(); v[M[i] > 0] = v[M[i] > 0] // 2 + np.uint8([20, 20, 127]); v = cv2.resize(v, (480, round(480 * h / w)))
    cv2.putText(v, f'{i}', (8, 24), 0, .7, (0, 255, 255), 2); T.append(v)
chk = os.path.splitext(OUT)[0] + '_check.jpg'; cv2.imwrite(chk, np.vstack([np.hstack(T[i:i + 4]) for i in (0, 4, 8, 12)]))
print(f'wrote {OUT} ({N} frames). Now look at {chk}')
