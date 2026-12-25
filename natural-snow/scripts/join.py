"""Join clip A to its extension B so the seam doesn't show. Run this BEFORE adding snow.

  python join.py A.mp4 B.mp4 OUT.mp4 [--skip 1] [--bed 3.4 7.6] [--lead 1.5] [--bed-db -5] [--no-settle] [--hold-exposure] [--force]

B must begin on A's last frame (a real extension). --skip drops B's repeated first frame(s).
Picture: B's tones are matched to A's last frame, and A's camera drift dies away over ~0.5 s instead of stopping dead.
Sound:   --bed S E names seconds of B that hold ONLY ambience (no speech). It enters --lead seconds before the
         picture seam and runs on under B, so the ear crosses first. B's own sound stays in sync. Without --bed: a 0.1 s crossfade.
Prints the seam time: use it for "start" in the snow spec."""
import cv2, sys, os, json, argparse, subprocess, numpy as np
cv2.setNumThreads(2); R = 48000
ap = argparse.ArgumentParser(); ap.add_argument('a'); ap.add_argument('b'); ap.add_argument('out'); ap.add_argument('--skip', type=int, default=1)
ap.add_argument('--bed', nargs=2, type=float); ap.add_argument('--lead', type=float, default=1.5); ap.add_argument('--bed-db', type=float, default=-5)
ap.add_argument('--no-settle', action='store_true'); ap.add_argument('--hold-exposure', action='store_true'); ap.add_argument('--force', action='store_true')
o = ap.parse_args()
if os.path.abspath(o.out) in map(os.path.abspath, (o.a, o.b)): sys.exit('output is an input file')
if os.path.exists(o.out) and not o.force: sys.exit(f'{o.out} exists; pick a new version name (or --force)')
def info(p):
    s = json.loads(subprocess.check_output(['ffprobe', '-v', 'error', '-show_streams', '-of', 'json', p]))['streams']
    v = next(x for x in s if x['codec_type'] == 'video'); return v['width'], v['height'], v['r_frame_rate'], any(x['codec_type'] == 'audio' for x in s)
W, H, RATE, AA = info(o.a); W2, H2, RB, AB = info(o.b); n_, d_ = map(int, RATE.split('/')); FPS = n_ / d_
if (W, H, RATE) != (W2, H2, RB): sys.exit(f'clips differ: {W}x{H}@{RATE} and {W2}x{H2}@{RB}. Convert one first.')
def frames(p):
    r = subprocess.Popen(['ffmpeg', '-v', 'error', '-i', p, '-vf', 'scale=in_color_matrix=bt709:in_range=tv:out_range=pc,format=bgr24', '-fps_mode', 'passthrough', '-f', 'rawvideo', '-'], stdout=subprocess.PIPE)
    try:
        while len(b := r.stdout.read(W * H * 3)) == W * H * 3: yield np.frombuffer(b, np.uint8).reshape(H, W, 3)
    finally: r.kill(); r.wait()
def sound(p, has, n=None):
    if not has: return np.zeros((n or 0, 2))
    return np.frombuffer(subprocess.check_output(['ffmpeg', '-v', 'error', '-i', p, '-vn', '-ac', '2', '-ar', str(R), '-f', 'f32le', '-']), np.float32).reshape(-1, 2).astype(np.float64)
gray = lambda f: cv2.cvtColor(np.clip(f, 0, 255).astype(np.uint8), 6).astype(np.float32)

pr = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{W}x{H}', '-r', RATE, '-i', '-', '-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p',
    '-c:v', 'libx264', '-crf', '14', '-preset', 'fast', '-threads', '3', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', o.out + '.video.mp4'], stdin=subprocess.PIPE)
tail = []; NA = 0
for f in frames(o.a): pr.stdin.write(f.tobytes()); NA += 1; tail = (tail + [f])[-6:]
end = tail[-1]; gb = frames(o.b); head = [next(gb) for _ in range(6)]; first = head[0]
off = np.abs(cv2.GaussianBlur(gray(first), (0, 0), 3) - cv2.GaussianBlur(gray(end), (0, 0), 3)).mean(); print(f'A ends / B begins: mean difference {off:.1f} levels')
if off > 12: pr.stdin.close(); pr.wait(); os.remove(o.out + '.video.mp4'); sys.exit('B does not start on A\'s last frame, so there is no seam to hide. Make a real cut, or trim to matching frames.')

# tone curve per channel, read off the same picture on both sides of the seam
x = np.arange(256.); a_, b_ = (cv2.GaussianBlur(f, (0, 0), 2).astype(np.float32) for f in (end, first)); k = np.exp(-.5 * (np.arange(-24, 25) / 8)**2); LUT = []
for c in range(3):
    i = b_[..., c].astype(int).ravel(); cnt = np.bincount(i, minlength=256); s = np.bincount(i, (a_[..., c] - b_[..., c]).ravel(), 256)
    LUT.append(x + np.convolve(s, k, 'same') / (np.convolve(cnt, k, 'same') + 400))
tone = lambda f: np.dstack([np.interp(f[..., c], x, LUT[c]) for c in range(3)]).astype(np.float32)
print('tone shift at levels 60/120/190 (B,G,R):', [[round(float(L[v] - v), 1) for v in (60, 120, 190)] for L in LUT])
sharp = lambda f: cv2.Laplacian(gray(f), cv2.CV_32F).var(); t0 = tone(first); target = sharp(end)
SOFT = min(np.arange(0, .9, .05), key=lambda s: abs(sharp(cv2.GaussianBlur(t0, (0, 0), float(s)) if s else t0) - target))
speed = lambda F: np.clip(np.mean([cv2.phaseCorrelate(gray(p), gray(q))[0] for p, q in zip(F[:-1], F[1:])], 0), -4, 4)
V = np.zeros(2) if o.no_settle else speed(tail[-5:]) - speed(head[:5]); print('camera drift to carry over, px/frame:', np.round(V, 2), ' soften:', round(float(SOFT), 2))

def rest():
    yield from head
    yield from gb
NB = 0; m0 = end.astype(np.float32).mean((0, 1)); m = None; TAU = .375 * FPS
for i, f in enumerate(rest()):
    if i < o.skip: continue
    g = tone(f)
    if o.hold_exposure:
        q = g.mean((0, 1)); m = q if m is None else m * .9 + q * .1; g *= np.sqrt(m0 / m)
    if SOFT: g = cv2.GaussianBlur(g, (0, 0), float(SOFT))
    s = V * TAU * (1 - np.exp(-i / TAU)) * np.exp(-i / (3 * FPS))
    if abs(s).max() > .02: g = cv2.warpAffine(g, np.float32([[1, 0, s[0]], [0, 1, s[1]]]), (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
    pr.stdin.write(np.clip(g + .5, 0, 255).astype(np.uint8).tobytes()); NB += 1
pr.stdin.close(); pr.wait()

J = int(round(NA / FPS * R)); T = int(round((NA + NB) / FPS * R)); a = sound(o.a, AA, J); b = sound(o.b, AB)[int(o.skip / FPS * R):]
fit = lambda y, n: np.vstack([y[:n], np.zeros((max(0, n - len(y)), 2))]); x_ = int(.05 * R); mix = np.zeros((T, 2))
A2 = fit(a, J + x_); B2 = fit(b, T - J); up = np.sin(np.linspace(0, np.pi / 2, x_))[:, None]
A2[J - x_:J] *= up[::-1]; A2[J:] = 0; B2[:x_] *= up; mix[:J] += A2[:J]; mix[J:] += B2
if o.bed:
    q = sound(o.b, AB)[int(o.bed[0] * R):int(o.bed[1] * R)][::-1].copy(); L = len(q); xf = min(int(.8 * R), L // 3)      # reversed, so a loop never repeats what B is playing
    if L < R: sys.exit('--bed needs at least 1 s of clean ambience')
    w = np.sin(np.linspace(0, np.pi / 2, xf))[:, None]; q[:xf] *= w; q[-xf:] *= w[::-1]; bed = np.zeros((T + L, 2)); i = s0 = max(0, J - int(o.lead * R))
    while i < T: bed[i:i + L] += q; i += L - xf
    bed = bed[:T]; r = min(int(o.lead * R), J - s0) or 1; bed[s0:s0 + r] *= np.linspace(0, 1, r)[:, None]; mix += bed * 10**(o.bed_db / 20)
mix *= min(1, .9 / (abs(mix).max() + 1e-9))
c = ['ffmpeg', '-v', 'error', '-y', '-f', 'f32le', '-ac', '2', '-ar', str(R), '-i', '-', '-i', o.out + '.video.mp4', '-map', '1:v', '-map', '0:a', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '224k', '-movflags', '+faststart', o.out]
subprocess.run(c, input=mix.astype(np.float32).tobytes(), check=True); os.remove(o.out + '.video.mp4')
print(f'wrote {o.out}: {NA}+{NB} frames, seam at {NA / FPS:.3f} s (frame {NA})')
