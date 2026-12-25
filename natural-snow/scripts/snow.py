"""Add natural falling snow to a finished video clip.

  python snow.py SPEC.json --preview 3.0     still at 3.0 s: *_depth.png, *_still.png, *_snow_only.png
  python snow.py SPEC.json --range 2 5       render only seconds 2-5 (silent test)
  python snow.py SPEC.json                   full render, original sound kept

Needs python with numpy + opencv-python, and ffmpeg/ffprobe on PATH.
All coordinates are pixels of the source clip; distances are metres from the camera.

SPEC (only "input" and "output" are required):
{
  "input": "clip.mp4", "output": "clip_snow.mp4",
  "horizon": 207,            y of the horizon; ground below it gets nearer. null = no ground plane
  "camera_height": 1.0,      lens height above the ground
  "fov": 65,                 horizontal field of view, degrees
  "regions": [{"depth": 10, "poly": [[x,y],...]}],      far bank, house wall... painted in order
  "subject": {"depth": 1.2, "frame": 3.0,               the thing snow must pass behind AND in front of
              "likely": [[[x,y],...]], "sure": [[[x,y],...]]},      cut out with grabCut at that second
              or {"depth": 1.2, "mask": "mask.png"}      white = subject. A video mask is used frame by frame
  "frame": 0,                the second your regions were read from, if there is no subject
  "density": 2.2,            flakes per cubic metre. 2.2 suits a close or medium view, 5-7 a wide landscape
  "close": 6,                how many big near flakes exist at once
  "strength": 0.72,          overall opacity
  "wind": 1.0, "drift": 0.28,          gust size; steady sideways push (minus = left)
  "start": 0, "fade_in": 0, "end": null, "fade_out": 0,      seconds
  "track": true,             follow handheld sway / pan (false for a locked camera)
  "snow_color": null,        [B,G,R]; null = taken from the shot's own bright light
  "seed": 23
}"""
import cv2, sys, json, os, subprocess, argparse, numpy as np
cv2.setNumThreads(2)
ap = argparse.ArgumentParser(); ap.add_argument('spec'); ap.add_argument('--preview', type=float)
ap.add_argument('--range', nargs=2, type=float); ap.add_argument('--force', action='store_true')
args = ap.parse_args()
S = dict(horizon=None, camera_height=1.0, fov=65, regions=[], subject=None, density=2.2, close=6, strength=.72, wind=1.,
         drift=.28, start=0, fade_in=0, end=None, fade_out=0, track=True, snow_color=None, seed=23, frame=0)
user = json.load(open(args.spec, encoding='utf8')); bad = set(user) - set(S) - {'input', 'output'}
if bad: sys.exit(f'unknown settings: {sorted(bad)}')
S.update(user); os.chdir(os.path.dirname(os.path.abspath(args.spec)))
SRC, OUT = S['input'], S['output']; STEM = os.path.splitext(OUT)[0]

def probe(p):
    j = json.loads(subprocess.check_output(['ffprobe', '-v', 'error', '-show_streams', '-of', 'json', p]))['streams']
    v = next(s for s in j if s['codec_type'] == 'video'); a, b = map(int, v['r_frame_rate'].split('/'))
    return v['width'], v['height'], a / b, v['r_frame_rate'], any(s['codec_type'] == 'audio' for s in j)
W, H, FPS, RATE, AUDIO = probe(SRC)
def frames(p, w=W, h=H):
    # explicit bt709 both ways: an untagged pipe silently shifts colour on every pass
    r = subprocess.Popen(['ffmpeg', '-v', 'error', '-i', p, '-vf', f'scale={w}:{h}:in_color_matrix=bt709:in_range=tv:out_range=pc,format=bgr24',
                          '-fps_mode', 'passthrough', '-f', 'rawvideo', '-'], stdout=subprocess.PIPE)
    try:
        while True:
            b = r.stdout.read(w * h * 3)
            if len(b) < w * h * 3: break
            yield np.frombuffer(b, np.uint8).reshape(h, w, 3)
    finally: r.kill(); r.wait()                                         # stop decoding if we only wanted the first frames
def frame_at(t):
    f = None
    g = frames(SRC)
    for i, f in enumerate(g):
        if i >= round(t * FPS): break
    g.close(); return f.copy()

# ---------- depth of the scene, in metres
FP = W / 2 / np.tan(np.radians(S['fov']) / 2); PX = FP / 1143.          # PX scales pixel sizes to the frame
CX, HY = W / 2, H * .42                                                # centre of the snow volume
yy, xx = np.mgrid[0:H, 0:W].astype(np.float32); Z = np.full((H, W), 60., np.float32)
if S['horizon'] is not None: Z = np.where(yy > S['horizon'] + 2, FP * S['camera_height'] / np.maximum(yy - S['horizon'], 1), 60.).astype(np.float32)
for r in S['regions']:
    m = np.zeros((H, W), np.uint8); cv2.fillPoly(m, [np.int32(r['poly'])], 1); Z[m > 0] = r['depth']
sub = S['subject']; ZS = float(sub['depth']) if sub else None; MASK = None; MASKV = None; T0 = float(S['frame'])
soft = lambda m: cv2.GaussianBlur(m.astype(np.float32), (0, 0), .8 * max(PX, .6))
if sub:
    T0 = float(sub.get('frame', T0))
    if 'mask' in sub:
        if sub['mask'].lower().endswith(('.png', '.jpg', '.webp')):
            MASK = soft(cv2.resize(cv2.imread(sub['mask'], 0), (W, H)) > 127)
        else: MASKV = sub['mask']
    else:
        g = np.full((H, W), cv2.GC_BGD, np.uint8)
        for q in sub['likely']: cv2.fillPoly(g, [np.int32(q)], cv2.GC_PR_FGD)
        for q in sub.get('sure', []): cv2.fillPoly(g, [np.int32(q)], cv2.GC_FGD)
        cv2.grabCut(frame_at(T0), g, None, np.zeros((1, 65)), np.zeros((1, 65)), 4, cv2.GC_INIT_WITH_MASK)
        MASK = soft(cv2.morphologyEx(((g == 1) | (g == 3)).astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5))))

FAR, NEAR, SPLIT = 10., .64, 1.10
zs = ZS or 1.16; focus = zs * .875 if ZS and ZS < 3 else (ZS or 3.)     # sharpest just in front of a close subject
cut = zs if .7 < zs < FAR else 1.16
ED = np.unique(np.r_[.55, .64, .74, .86, .98, SPLIT, 1.22, 1.4, 1.65, 2, 2.5, 3.2, 4.2, 5.6, 7.5, FAR])
ED = np.unique(np.r_[ED[abs(ED - cut) > .06 * cut], cut])
base = []                                                               # how visible each distance is at each pixel
for a, b in zip(ED[:-1], ED[1:]): base.append(np.clip((Z / ((a + b) / 2) - .92) / .16, 0, 1).astype(np.float32))
def occ(L, mask):
    if mask is None or not sub: return base[L]
    return base[L] * (1 - mask) if (ED[L] + ED[L + 1]) / 2 > ZS else np.maximum(base[L], mask)

# ---------- the flakes. Each belongs to one side of the subject for life, so none can vanish halfway across it.
rng = np.random.default_rng(S['seed']); AX, AY = W / FP, H / FP
bands = [(NEAR, min(SPLIT, cut * .93), S['close'], True)]
for a, b in ([(cut * 1.03, FAR)] if cut <= 1.3 else [(1.22, cut * .96), (cut * 1.04, FAR)]):
    if b > a: bands.append((a, b, int(S['density'] * AX * AY / 3 * (b**3 - a**3) * 2.55), False))
lo = np.concatenate([np.full(n, a) for a, b, n, _ in bands]); hi = np.concatenate([np.full(n, b) for a, b, n, _ in bands])
big = np.concatenate([np.full(n, c) for a, b, n, c in bands]); n = len(lo)
z = rng.uniform(lo**3, hi**3)**(1 / 3); z0 = z.copy()
X = rng.uniform(-.75, .75, n) * z * AX; Y = rng.uniform(-.75, .95, n) * z * AY
ln = lambda m, s, a, b: np.clip(rng.lognormal(np.log(m), s, n), a, b)
sz = np.where(big, ln(.0062, .38, .003, .012), ln(.0046, .38, .002, .009))
fall = np.where(big, rng.uniform(.28, .8, n), ln(.55, .42, .18, 1.4))   # m/s
drag, tau = rng.uniform(.45, 1.25, n), rng.uniform(.12, .5, n)          # own weight: how far, how fast the wind takes it
sr = np.where(rng.random(n) < .45, rng.uniform(.012, .05, n), rng.uniform(0, .008, n))      # about 45% spiral
sw = rng.uniform(3, 9, n) * rng.choice([-1, 1], n); sp = rng.uniform(0, 6.28, n); br = rng.uniform(.4, 1, n)
VX, VY, VZ = np.zeros(n), fall.copy(), np.zeros(n); M = 5; co = rng.normal(0, .19, (n, M, 2)); cr = rng.uniform(-2, 2, n)
MD = [(rng.normal(0, 1, 3) * s, rng.uniform(0, 6.28), rng.uniform(.5, 2.2) * s**.5, rng.uniform(0, 6.28)) for s in (.6, .9, 1.3, 1.9, 2.6, 3.5, 4.6) for _ in (0, 1)]
def wind(t):
    k = S['wind']; x = np.full(n, k * (.55 * np.sin(t * .95 + .3) + .35 * np.sin(t * 1.9 + 1.7)) + S['drift'])   # gust, stall, push back
    y = np.full(n, k * .16 * np.sin(t * 1.35 + .8)); w = np.full(n, k * .35 * np.sin(t * .8 + 2.))
    for kv, p0, om, th in MD:                                           # eddies: neighbours move alike, distant ones don't
        ph = kv[0] * X + kv[1] * Y + kv[2] * z + p0 + om * t; a = k * .20 / np.linalg.norm(kv)**.35
        x += a * np.cos(ph) * np.cos(th); y += a * np.cos(ph) * np.sin(th) * .75; w += a * np.sin(ph) * .6
    return x, y, w
def step(t, dt):
    global X, Y, z, VX, VY, VZ
    wx, wy, wz = wind(t); e = 1 - np.exp(-dt / tau); VX += (wx * drag - VX) * e; VY += (wy * drag + fall - VY) * e; VZ += (wz * drag * .7 - VZ) * e
    ux = VX + sr * sw * np.cos(sp + sw * t); uz = VZ - sr * sw * np.sin(sp + sw * t); uy = VY + .35 * sr * sw * np.sin(sp * 2 + sw * t)
    X = X + ux * dt; Y = Y + uy * dt; z = z + uz * dt
    VZ = np.where((z > hi) | (z < lo), -VZ, VZ); z = np.where(z > hi, 2 * hi - z, np.where(z < lo, 2 * lo - z, z))
    z = np.where(big, np.clip(z0 + .06 * np.sin(sp + t * .9), lo, hi), np.clip(z, lo, hi)); wrap(); return ux, uy
def wrap():                                                             # re-enter only well outside the picture
    global X, Y
    h = z * AX * .75; X = (X + h) % (2 * h) - h; a, b = -z * AY * .75, z * AY * .95; Y = (Y - a) % (b - a) + a
for q in range(48): step(-2 + q / 24, 1 / 24)                           # settle before the first frame

LAST = None; JUMPS = 0; SEEN = 0
def snow(f, t, amt, shift, mask, only=False):
    global LAST, JUMPS, SEEN
    d_ = shift - snow.prev; snow.prev = shift.copy()
    X[:] += d_[0] * z / FP; Y[:] += d_[1] * z / FP; wrap()              # the camera moved: move the air with the scene
    ux, uy = step(t, .5 / FPS); ux, uy = step(t + .5 / FPS, .5 / FPS)
    mv = np.float32([[1, 0, shift[0]], [0, 1, shift[1]]])
    small = cv2.resize(f, (max(W // 10, 8), max(H // 10, 8)), interpolation=cv2.INTER_AREA)
    amb = cv2.resize(cv2.GaussianBlur(small, (0, 0), 9), (W, H))
    if S['snow_color'] is None:                                         # light the flakes with the brightest 5% of the shot
        px = small.reshape(-1, 3); l = px.sum(1); c = px[l >= np.quantile(l, .95)].mean(0); c = .5 * c + .5 * c.mean()
        snow.col = c if snow.col is None else snow.col * .95 + c * .05  # slow, so a lamp or a face can't make it flicker
    else: snow.col = np.float32(S['snow_color'])
    col = amb * .35 + snow.col.astype(np.float32) * .65; T = np.ones((H, W), np.float32); lay = np.clip(np.digitize(z, ED) - 1, 0, len(base) - 1)
    U = CX + FP * X / z; V = HY + FP * Y / z
    # self check: does any flake leap while both ends of the leap are in frame?
    P = np.c_[U, V]; inn = (U > 0) & (U < W) & (V > 0) & (V < H)
    if LAST is not None: JUMPS += int((inn & LAST[1] & (np.hypot(*(P - LAST[0] - d_).T) > .12 * W)).sum())
    LAST = (P, inn); SEEN = max(SEEN, int(inn.sum()))
    for L in range(len(base) - 1, -1, -1):
        s = np.flatnonzero((lay == L) & (U > -.1 * W) & (U < 1.1 * W) & (V > -.1 * H) & (V < 1.1 * H))
        if not len(s): continue
        zz = z[s]; zc = (ED[L] + ED[L + 1]) / 2; lx, ly = FP * ux[s] / zz * .5 / FPS, FP * uy[s] / zz * .5 / FPS     # half-frame shutter streak
        d = FP * sz[s] / zz; near = zc < 1.6; mm = M if near else 1; gain = 1.15 if near else float(np.interp(zc, [1.6, 3, 6], [1.5, 1.9, 2.]))
        ar = .785 * d * d * br[s] * gain * 1.9 / mm; K = max(3, min(40, int(np.hypot(lx, ly).max()) + 1)); I, A_ = [], []
        an = cr[s] * t * 2; ca, sa = np.cos(an), np.sin(an)
        for j in range(mm):                                             # near flakes are ragged clumps that turn, never discs
            a, b = (co[s, j, 0] * d, co[s, j, 1] * d * .7) if near else (0, 0); ox0, oy0 = a * ca - b * sa, a * sa + b * ca
            for q in np.linspace(-.5, .5, K):
                px = U[s] + q * lx + ox0; py = V[s] + q * ly + oy0; ok = (px > 0) & (px < W - 1) & (py > 0) & (py < H - 1)
                px, py, a_ = px[ok], py[ok], ar[ok] / K; ix, iy = px.astype(int), py.astype(int); fx, fy = px - ix, py - iy
                for ox, oy, ww in ((0, 0, (1-fx)*(1-fy)), (1, 0, fx*(1-fy)), (0, 1, (1-fx)*fy), (1, 1, fx*fy)):
                    I.append((iy + oy) * W + ix + ox); A_.append(a_ * ww)
        B = np.bincount(np.concatenate(I), np.concatenate(A_), W * H)
        coc = 3.3 * PX * abs(1 / zc - 1 / focus); core = FP * .0052 / zc * .24 if near else .5
        B = cv2.GaussianBlur(B.reshape(H, W).astype(np.float32), (0, 0), float(np.sqrt(core**2 + coc**2 + .3)))
        o = occ(L, mask) if MASKV is None else occ(L, None)
        if S['track'] and abs(shift).max() > .05: o = cv2.warpAffine(o, mv, (W, H), borderMode=cv2.BORDER_REPLICATE)
        if MASKV is not None and mask is not None: o = o * (1 - mask) if zc > ZS else np.maximum(o, mask)
        T *= 1 - .85 * (1 - np.exp(-B / .85)) * o
    a = ((1 - T) * amt * S['strength'])[:, :, None]; hit = np.maximum(col, f * .9)
    return f * (1 - a) + hit * a, a[:, :, 0]
snow.prev = np.zeros(2); snow.col = None

# ---------- camera sway, measured against a key frame that is renewed when the view has moved on
small = lambda f: cv2.cvtColor(cv2.resize(f, (W // 2, H // 2), interpolation=cv2.INTER_AREA), 6).astype(np.float32)
def sway():
    han = cv2.createHanningWindow((W // 2, H // 2), cv2.CV_32F); key = prev = None; kp = pp = np.zeros(2); out = []; weak = 0
    for f in frames(SRC):
        g = small(f)
        if key is None: key = g; out.append(kp); prev = g; continue
        d, r = cv2.phaseCorrelate(key, g, han); p = kp + 2 * np.array(d)
        if r < .15 or np.hypot(*(p - kp)) > .04 * W:
            key, kp = prev, pp; d, r = cv2.phaseCorrelate(key, g, han); p = kp + 2 * np.array(d)
            if r < .05 or np.hypot(*(p - pp)) > .06 * W: p = pp; weak += 1; key, kp = g, pp
        out.append(p); prev, pp = g, p
    if weak: print(f'! camera tracking lost on {weak} frames (cut, or something large crossing). Treat each shot separately.')
    return np.array(out)

ease = lambda u: (lambda v: v * v * (3 - 2 * v))(min(max(u, 0.), 1.))
def amount(t):
    if t < S['start'] or (S['end'] is not None and t > S['end']): return 0.
    a = ease((t - S['start'] + 1 / FPS) / S['fade_in']) if S['fade_in'] else 1.
    if S['fade_out'] and S['end'] is not None: a *= ease((S['end'] - t) / S['fade_out'])
    return a
def masks():
    if MASKV is None:
        while True: yield MASK
    m = None
    for m in frames(MASKV): m = soft(m[:, :, 0] > 127); yield m
    while True: yield m

if args.preview is not None:
    f = frame_at(args.preview); k = round(args.preview * FPS); mk = masks(); m = next(mk)
    if MASKV:
        for _ in range(k): m = next(mk)
    v = cv2.applyColorMap((255 * np.clip(1 - np.log(np.clip(Z, .6, 30) / .6) / np.log(50), 0, 1)).astype(np.uint8), cv2.COLORMAP_VIRIDIS)
    v = cv2.addWeighted(f, .45, v, .55, 0)
    if m is not None: v = (v * (1 - m[..., None] * .6) + np.float32([40, 40, 255]) * m[..., None] * .6).astype(np.uint8)
    cv2.imwrite(STEM + '_depth.png', v)
    for i in range(12): r, a = snow(f.astype(np.float32), (k - 11 + i) / FPS, 1., np.zeros(2), m)
    cv2.imwrite(STEM + '_still.png', np.clip(r + .5, 0, 255).astype(np.uint8)); cv2.imwrite(STEM + '_snow_only.png', (np.clip(a * 3, 0, 1) * 255).astype(np.uint8))
    print(f'flakes in view {SEEN}, picture covered {100 * (a > .08).mean():.2f}%  ->', STEM + '_depth/_still/_snow_only.png'); sys.exit()

if os.path.abspath(OUT) == os.path.abspath(SRC): sys.exit('output is the input file')
if args.range: OUT = STEM + '_test.mp4'
elif os.path.exists(OUT) and not args.force: sys.exit(f'{OUT} exists; pick a new version name (or --force)')
t0, t1 = args.range or (0, 1e9)
SH = sway() if S['track'] else None
if SH is not None: SH = SH - SH[min(round(T0 * FPS), len(SH) - 1)]; print(f'camera travel: {np.ptp(SH[:, 0]):.0f} x {np.ptp(SH[:, 1]):.0f} px')
cmd = ['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{W}x{H}', '-r', RATE, '-i', '-']
keep = AUDIO and not args.range
if keep: cmd += ['-i', SRC, '-map', '0:v', '-map', '1:a', '-c:a', 'copy']
cmd += ['-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p', '-c:v', 'libx264', '-crf', '15', '-preset', 'fast', '-threads', '3',
        '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-movflags', '+faststart', OUT]
pr = subprocess.Popen(cmd, stdin=subprocess.PIPE); mk = masks(); cover = []; N = 0
snow.prev = np.zeros(2) if SH is None else SH[0].copy()
for i, f in enumerate(frames(SRC)):
    t = i / FPS; m = next(mk)
    if t >= t1: break
    if t < t0: continue
    sh = np.zeros(2) if SH is None else SH[i]
    if not cover and t0: snow.prev = sh.copy()
    a = amount(t)
    if a > 0: r, al = snow(f.astype(np.float32), t, a, sh, m); f = np.clip(r + .5, 0, 255).astype(np.uint8); cover.append(100 * (al > .08).mean())
    else: snow.prev = sh.copy()
    pr.stdin.write(f.tobytes()); N += 1
pr.stdin.close(); pr.wait()
print(f'wrote {OUT}: {N} frames, picture covered avg {np.mean(cover or [0]):.2f}% max {np.max(cover or [0]):.2f}%, flakes leaping inside the picture: {JUMPS}')
