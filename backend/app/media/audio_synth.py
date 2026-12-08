"""Synthèse audio CPU : voix de secours (formants), musique de fond, bruitages. Sortie : WAV 48 kHz / 24 bits."""
import hashlib, re, subprocess
import numpy as np
from .ffutil import run

SR = 48000
VOW = {"a": (800, 1200), "e": (500, 1800), "é": (400, 2200), "è": (550, 1900), "i": (300, 2300), "o": (500, 900), "u": (320, 800), "y": (300, 2200), "ou": (350, 800), "on": (500, 1000), "an": (700, 1100), "in": (450, 1900)}
EMO = {  # hauteur relative, variation, vitesse (syllabes/s), énergie
    "joie": (1.15, .35, 5.6, 1.0), "colère": (1.0, .25, 6.2, 1.15), "peur": (1.3, .5, 6.0, .85), "pleurs": (1.1, .6, 3.2, .7),
    "tristesse": (.88, .12, 3.4, .7), "surprise": (1.25, .5, 5.0, 1.0), "neutre": (1.0, .18, 4.6, .9)}

def write_wav(x: np.ndarray, path, channels=1):
    x = np.clip(x, -1, 1).astype("<f4")
    run(["-f", "f32le", "-ar", SR, "-ac", channels, "-i", "-", "-c:a", "pcm_s24le", "-ar", SR, str(path)], input=x.tobytes())

def _syllables(text: str):
    t = re.sub(r"[^\wÀ-ÿ' ,.!?…-]", "", text.lower()); out = []
    for w in t.split():
        pa = re.findall(r"(ou|on|an|in|[aeiouyéèêàâîôû])", w) or ["a"]
        for i, v in enumerate(pa):
            v = {"ê": "è", "à": "a", "â": "a", "î": "i", "ô": "o", "û": "u"}.get(v, v); out.append((VOW.get(v, VOW["a"]), 1.4 if i == len(pa) - 1 else 1.0))
        out.append((None, 0.6 if w.endswith((",", ".", "!", "?", "…")) else 0.0))
    return out

def synth_voice(text: str, speaker: str, emotion="neutre", pitch_seed=None) -> np.ndarray:
    h = int(hashlib.md5(speaker.encode()).hexdigest(), 16); base = 95 + (h % 130)           # hauteur propre au personnage
    pm, var, rate, energy = EMO.get(emotion, EMO["neutre"]); rng = np.random.default_rng(h % 10_000)
    syl = _syllables(text); out = []
    n_syl = sum(1 for s in syl if s[0]); phase = 0.0; k = 0
    for fm, wt in syl:
        if fm is None:
            if wt: out.append(np.zeros(int(SR * 0.16 * wt)))
            continue
        d = (1 / rate) * wt * (1 + .1 * rng.standard_normal()); n = int(SR * max(.06, d)); t = np.arange(n) / SR
        contour = 1 + var * (np.sin(np.pi * k / max(n_syl, 1)) * .5 - .15 * (k / max(n_syl, 1))) + var * .25 * rng.standard_normal()
        f0 = base * pm * contour; f = f0 * (1 + .01 * np.sin(2 * np.pi * 5.5 * t))
        ph = phase + 2 * np.pi * np.cumsum(f) / SR; phase = ph[-1]
        sig = np.zeros(n)
        for hk in range(1, int(min(4500, SR / 2.2) / f0) + 1):
            fr = hk * f0; g = 1 / hk ** .9
            g *= sum(np.exp(-((fr - c) / bw) ** 2) for c, bw in ((fm[0], 160), (fm[1], 260), (2900, 380))) + .03
            sig += g * np.sin(hk * ph)
        env = np.minimum(1, np.minimum(t / .015, (d - t) / .03).clip(0)) ** .8
        out.append(sig * env * (.6 + .4 * np.sin(np.pi * np.arange(n) / n)) * energy); k += 1
    x = np.concatenate(out) if out else np.zeros(SR // 2)
    x += .004 * rng.standard_normal(len(x)) * (np.abs(x) > .01)
    x = np.concatenate([np.zeros(int(.05 * SR)), x / (np.abs(x).max() + 1e-9) * .7, np.zeros(int(.12 * SR))])
    return x

def music_bed(duration: float, mood="calme", seed=0) -> np.ndarray:
    """Nappe + arpège sur une progression d'accords ; stéréo."""
    rng = np.random.default_rng(seed); n = int(duration * SR); t = np.arange(n) / SR
    bpm = {"joyeuse": 124, "tendue": 100, "intense": 132, "mélancolique": 70, "émouvante": 76, "étonnante": 110}.get(mood, 90)
    minor = mood in ("tendue", "mélancolique", "émouvante", "intense"); beat = 60 / bpm
    roots = [0, 5, 3, 7] if not minor else [0, 8, 5, 7]; chord = [0, 3, 7] if minor else [0, 4, 7]
    f = lambda semi: 110 * 2 ** (semi / 12)
    L = np.zeros(n); R = np.zeros(n); bar = beat * 4
    for i in range(int(duration / bar) + 1):
        r = roots[i % 4]; s0, s1 = int(i * bar * SR), min(n, int((i + 1) * bar * SR))
        if s0 >= n: break
        tt = t[s0:s1] - t[s0]; env = np.minimum(1, tt / .4) * np.minimum(1, (bar - tt) / .5).clip(0)
        pad = sum(np.sin(2 * np.pi * f(r + c) * tt) + .3 * np.sin(2 * np.pi * 2 * f(r + c) * tt + 1) for c in chord) * env * .05
        L[s0:s1] += pad; R[s0:s1] += pad * .9
        for b in range(8):
            a0 = int((i * bar + b * beat / 2) * SR)
            if a0 >= n: break
            m = min(n, a0 + int(beat * SR * .45)); tt2 = np.arange(m - a0) / SR; note = f(r + chord[b % 3] + 12)
            ar = np.sin(2 * np.pi * note * tt2) * np.exp(-tt2 * 9) * .06
            L[a0:m] += ar * (1 if b % 2 else .6); R[a0:m] += ar * (.6 if b % 2 else 1)
        if i % 1 == 0 and bpm > 95:  # grosse caisse douce
            for b in range(4):
                k0 = int((i * bar + b * beat) * SR)
                if k0 >= n: break
                m = min(n, k0 + int(.2 * SR)); tt3 = np.arange(m - k0) / SR; kick = np.sin(2 * np.pi * (60 + 80 * np.exp(-tt3 * 30)) * tt3) * np.exp(-tt3 * 14) * .12
                L[k0:m] += kick; R[k0:m] += kick
    return np.stack([L, R], 1)

def noise_bed(duration: float, kind="vent", seed=0) -> np.ndarray:
    from scipy.signal import butter, lfilter
    rng = np.random.default_rng(seed); n = int(duration * SR); x = rng.standard_normal(n)
    cut = {"ville": 600, "forêt": 1800, "village": 1200, "laboratoire": 300, "plage": 900}.get(kind, 800)
    b, a = butter(2, cut / (SR / 2)); y = lfilter(b, a, x) * (.5 + .5 * np.sin(2 * np.pi * .13 * np.arange(n) / SR)); return y / (np.abs(y).max() + 1e-9) * .12

def whoosh(dur=.7, seed=0) -> np.ndarray:
    from scipy.signal import butter, lfilter
    rng = np.random.default_rng(seed); n = int(dur * SR); x = rng.standard_normal(n); t = np.arange(n) / n
    y = np.zeros(n)
    for i in range(0, n, 2048):
        c = 300 + 3500 * np.sin(np.pi * i / n) ** 2; b, a = butter(2, [c / (SR / 2) * .6, min(.95, c / (SR / 2) * 1.4)], btype="band"); y[i:i + 2048] = lfilter(b, a, x[i:i + 2048])
    return y * np.sin(np.pi * t) ** 2 * .5 / (np.abs(y).max() + 1e-9)


def envelope(path, rate=25):
    """Amplitude lissée (0..1) de la voix à `rate` valeurs par seconde : pilote l'ouverture de la bouche."""
    import subprocess
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", "16000", "-f", "f32le", "-"], capture_output=True).stdout
    x = np.abs(np.frombuffer(raw, dtype="<f4")); hop = 16000 // rate
    if len(x) < hop: return [0.0]
    e = np.array([x[i:i + hop].mean() for i in range(0, len(x) - hop, hop)]); e = e / (np.percentile(e, 95) + 1e-9)
    return [float(v) for v in np.clip(e, 0, 1) ** .8]
