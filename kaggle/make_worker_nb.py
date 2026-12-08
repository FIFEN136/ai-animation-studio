import json
cells=[]
def md(t): cells.append({"cell_type":"markdown","metadata":{},"source":t.strip("\n").splitlines(True)})
def code(t): cells.append({"cell_type":"code","metadata":{},"execution_count":None,"outputs":[],"source":t.strip("\n").splitlines(True)})

md("""# AI Animation Studio — worker GPU v3
Lancé par le backend (dataset `aias-gpu-job.json`). Lots : **images** (SDXL + IP-Adapter), **clips** (Wan 2.2 image→vidéo + RIFE + Real-ESRGAN + synchro labiale), **tts** (XTTS-v2 / Piper).
Résultat : `/kaggle/working/results.zip` (un fichier par `id`). Les étapes facultatives échouent sans bloquer : le journal indique le repli utilisé.""")

code("""
import sys, os
WORKER = os.environ.get('AIAS_WORKER', '')      # '1' = 2e processus du notebook, collé au 2e GPU (T4 x2)
if WORKER: os.environ['CUDA_VISIBLE_DEVICES'] = WORKER
import json, glob, subprocess, zipfile, shutil, gc, traceback, urllib.request, time, torch
from pathlib import Path
os.environ['COQUI_TOS_AGREED'] = '1'
os.environ.setdefault('PYTORCH_CUDA_ALLOC_CONF', 'expandable_segments:True')   # moins de fragmentation : cause fréquente des « CUDA out of memory » sur T4
print('GPU :', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'AUCUN (activez le GPU)', '| nombre de GPU visibles :', torch.cuda.device_count(), '| processus :', WORKER or 'principal')
NATIVE_BF16 = torch.cuda.is_available() and torch.cuda.get_device_capability()[0] >= 8     # T4/P100 : bfloat16 seulement émulé (très lent) -> float16
DT = torch.bfloat16 if NATIVE_BF16 else torch.float16
print('précision :', DT)
if WORKER:
    JOB = json.load(open(os.environ['AIAS_JOB'], encoding='utf-8')); BASE = Path(os.environ['AIAS_BASE']); OUT = Path(f'/kaggle/working/out_w{WORKER}'); WORK = Path(f'/kaggle/working/tmp_w{WORKER}')
else:
    jp = glob.glob('/kaggle/input/**/aias-gpu-job.json', recursive=True); assert jp, 'job introuvable'
    JOB = json.load(open(jp[0], encoding='utf-8')); BASE = Path(jp[0]).parent; OUT = Path('/kaggle/working/out'); WORK = Path('/kaggle/working/tmp')
OUT.mkdir(exist_ok=True); WORK.mkdir(exist_ok=True)
import threading
threading.Timer(int(JOB.get('max_minutes', 120)) * 60, lambda: os._exit(1)).start()   # garde-fou : le notebook s'arrête seul, jamais de session GPU oubliée
OPTS = JOB.get('opts') or {}   # corrections automatiques décidées par l'application après un échec précédent
for _k in ('video_model', 'image_model', 'tts_engine', 'post_interpolate', 'post_upscale', 'lipsync'):
    if _k in OPTS: JOB[_k] = OPTS[_k]
WARN = []; DEGRADED = []
NOTES = []
print('options automatiques :', OPTS)
# n'installer que ce dont CE lot a besoin (chaque minute de session compte dans le quota GPU)
PKG = {'images': 'diffusers transformers accelerate sentencepiece ftfy huggingface_hub', 'clips': 'diffusers transformers accelerate sentencepiece ftfy imageio imageio-ffmpeg huggingface_hub',
       'tts': 'coqui-tts piper-tts huggingface_hub', 'selftest': 'huggingface_hub'}
if not WORKER: subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', '-U', *PKG[JOB['kind']].split()], capture_output=True)
print('lot :', JOB['kind'], len(JOB['items']), 'éléments | interpolation', JOB.get('post_interpolate'), '| upscale', JOB.get('post_upscale'), '| lipsync', JOB.get('lipsync'))
import socket; socket.setdefaulttimeout(180)      # aucun téléchargement ne peut rester suspendu indéfiniment
def sh(cmd, **k):
    k.setdefault('timeout', 1500)      # aucune commande externe (ffmpeg, wav2lip…) ne peut bloquer le notebook
    try: return subprocess.run(cmd, capture_output=True, text=True, **k)
    except subprocess.TimeoutExpired: return subprocess.CompletedProcess(cmd, 124, '', 'délai dépassé (' + str(k['timeout']) + ' s) : ' + str(cmd[0]))
def ff(*a): r = sh(['ffmpeg', '-y', '-v', 'error', *map(str, a)]); assert r.returncode == 0, r.stderr[-400:]
""")

code("""
# ---------- Post-traitement : interpolation RIFE, agrandissement Real-ESRGAN (binaires ncnn), replis FFmpeg ----------
TOOLS = Path('/kaggle/working/tools'); TOOLS.mkdir(exist_ok=True)
URLS = {'rife': 'https://github.com/nihui/rife-ncnn-vulkan/releases/download/20221029/rife-ncnn-vulkan-20221029-ubuntu.zip',
        'esrgan': 'https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0/realesrgan-ncnn-vulkan-20220424-ubuntu.zip'}
_bin = {}
def get_tool(name, exe):
    if name in _bin: return _bin[name]
    try:
        z = TOOLS / f'{name}.zip'
        if not z.exists(): urllib.request.urlretrieve(URLS[name], z)
        d = TOOLS / name; d.mkdir(exist_ok=True); zipfile.ZipFile(z).extractall(d)
        p = next(d.rglob(exe)); p.chmod(0o755); _bin[name] = p
    except Exception as e:
        print(f'[post] {name} indisponible ({e}) -> repli FFmpeg'); _bin[name] = None
    return _bin[name]

def frames_of(src, d):
    shutil.rmtree(d, ignore_errors=True); d.mkdir(parents=True); ff('-i', src, str(d / '%06d.png'))
def encode(d, fps, dst): ff('-framerate', fps, '-i', str(d / '%06d.png'), '-c:v', 'libx264', '-crf', 14, '-pix_fmt', 'yuv420p', dst)
def probe_dur(p):
    try: return float(sh(['ffprobe','-v','error','-show_entries','format=duration','-of','csv=p=0',str(p)]).stdout.strip())
    except Exception: return 0.0
def probe_fps(p): 
    a = sh(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=r_frame_rate','-of','csv=p=0',str(p)]).stdout.strip().split('/'); return float(a[0]) / float(a[1])

NO_VULKAN = []   # rempli au premier échec Vulkan : on n'insiste plus (Kaggle n'a pas de Vulkan)
def interpolate(src, dst, target_fps=30):
    fps = probe_fps(src)
    if fps >= target_fps - 1: shutil.copy(src, dst); return 'aucune (déjà fluide)'
    exe = None if NO_VULKAN else get_tool('rife', 'rife-ncnn-vulkan')
    if exe:
        try:
            fr, fo = WORK / 'f_in', WORK / 'f_rife'; frames_of(src, fr); shutil.rmtree(fo, ignore_errors=True); fo.mkdir()
            n = len(list(fr.glob('*.png'))); r = sh([str(exe), '-i', str(fr), '-o', str(fo), '-m', str(next(exe.parent.glob('rife-v4*'))), '-n', str(n * 2)], cwd=exe.parent)
            if r.returncode == 0 and len(list(fo.glob('*.png'))) >= n * 2 - 2: encode(fo, fps * 2, dst); return f'RIFE x2 ({fps:.0f}->{fps*2:.0f} i/s)'
            print('[post] RIFE a échoué :', (r.stderr or r.stdout)[-200:]); NO_VULKAN.append(1)
        except Exception as e: print('[post] RIFE erreur :', e); NO_VULKAN.append(1)
    ff('-i', src, '-vf', f'minterpolate=fps={target_fps}:mi_mode=mci:mc_mode=aobmc:vsbmc=1', '-c:v', 'libx264', '-crf', 14, '-pix_fmt', 'yuv420p', dst); return f'FFmpeg minterpolate ({fps:.0f}->{target_fps} i/s)'

UP = []
def _up_model():
    # agrandisseur PyTorch (Real-ESRGAN x2 via spandrel) : aucun Vulkan ; None si indisponible -> repli Lanczos
    if UP: return UP[0]
    try:
        try: import spandrel
        except Exception: sh([sys.executable, '-m', 'pip', 'install', '-q', 'spandrel']); import spandrel
        p = WORK / 'RealESRGAN_x2plus.pth'
        if not p.exists():
            import urllib.request; urllib.request.urlretrieve('https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.1/RealESRGAN_x2plus.pth', str(p))
        m = spandrel.ModelLoader().load_from_file(str(p)).model.eval().half().cuda(); UP.append(m)
    except Exception as e:
        print('[post] agrandisseur PyTorch indisponible :', str(e)[:200]); UP.append(None)
    return UP[0]

def _up_frame(m, a, tile=256, pad=16):
    import numpy as np
    t = torch.from_numpy(a).permute(2, 0, 1).unsqueeze(0).half().cuda() / 255.0; H, W = t.shape[2:]; out = torch.zeros(1, 3, H * 2, W * 2, device='cuda', dtype=torch.float16)
    with torch.no_grad():
        for y in range(0, H, tile):
            for x in range(0, W, tile):
                y0, x0, y1, x1 = max(0, y - pad), max(0, x - pad), min(H, y + tile + pad), min(W, x + tile + pad)
                o = m(t[:, :, y0:y1, x0:x1]); oy, ox = (y - y0) * 2, (x - x0) * 2; h_, w_ = (min(H, y + tile) - y) * 2, (min(W, x + tile) - x) * 2
                out[:, :, y * 2:y * 2 + h_, x * 2:x * 2 + w_] = o[:, :, oy:oy + h_, ox:ox + w_]
    return (out.clamp(0, 1)[0].permute(1, 2, 0).float().cpu().numpy() * 255).astype('uint8')

def upscale(src, dst, style, factor=2, target_w=0):
    sh_ = sh(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width', '-of', 'csv=p=0', str(src)]).stdout.strip()
    if target_w and sh_.isdigit() and int(sh_) >= target_w * 0.95: shutil.copy(src, dst); return 'agrandissement inutile (déjà à la taille finale)'
    m = None if not torch.cuda.is_available() else _up_model()
    if m is not None:
        try:
            from PIL import Image; import numpy as np
            fr, fo = WORK / 'u_in', WORK / 'u_out'; fps = probe_fps(src); frames_of(src, fr); shutil.rmtree(fo, ignore_errors=True); fo.mkdir()
            for p in sorted(fr.glob('*.png')): Image.fromarray(_up_frame(m, np.array(Image.open(p).convert('RGB')))).save(fo / p.name)
            torch.cuda.empty_cache(); encode(fo, fps, dst); return 'Real-ESRGAN x2 (PyTorch)'
        except Exception as e: print('[post] agrandisseur PyTorch erreur :', str(e)[:200]); WARN.append('agrandisseur PyTorch échoué -> Lanczos'); torch.cuda.empty_cache()
    shutil.copy(src, dst); return 'agrandissement Lanczos (repli)'

def postprocess(src, dst, w, h, dur, style, out_fps=30, stretch_ok=True):
    log = []; cur = Path(src)
    if JOB.get('post_interpolate'): t = WORK / 'p_interp.mp4'; log.append(interpolate(cur, t, out_fps)); cur = t
    if (JOB.get('post_upscale') or JOB.get('restore_full', '1') == '1') and (w > 900): t = WORK / 'p_up.mp4'; log.append('restauration complète (image entière : visages, corps, décor, figurants) : ' + upscale(cur, t, style, target_w=w)); cur = t
    rd = probe_dur(cur); stretch = ''
    if stretch_ok and 0 < rd < dur - .05:   # clip Wan plus court que le plan : léger ralenti (jusqu'à x1,35) plutôt qu'une fin figée
        r = min(dur / rd, 1.35); stretch = f'setpts={r:.4f}*PTS,'
        if dur / rd > 1.35: NOTES.append(f'clip de {rd:.1f}s pour un plan de {dur:.1f}s : ralenti x1,35 puis dernière image tenue')
    vf = stretch + f'scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h},fps={out_fps},tpad=stop_mode=clone:stop_duration={max(dur, 0):.2f},trim=duration={dur:.2f},setsar=1'
    ff('-i', cur, '-vf', vf, '-c:v', 'libx264', '-crf', 17, '-preset', 'medium', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', dst); return ' | '.join(log) or 'aucun'
""")

code("""
# ---------- Synchro labiale (Wav2Lip) : la bouche suit la VOIX. Piste audio = celle du montage (silence initial + répliques), même durée que le plan. ----------
_lip = {'ok': None, 'why': ''}
def patch_wav2lip(text):
    \"\"\"Wav2Lip s'arrête si UNE image n'a pas de visage détecté ; on réutilise alors la dernière boîte connue (visage tourné, main devant la bouche…).\"\"\"
    import re as _re
    if 'AIAS_PATCH' in text: return text
    return _re.sub(r"^(\\s*)cv2\\.imwrite\\('temp/faulty_frame\\.jpg', image\\).*$", lambda m: f"{m.group(1)}if results: results.append(list(results[-1])); continue  # AIAS_PATCH\\n{m.group(0)}", text, flags=_re.M)

def lipsync(video, wav, dst, box=None):
    if JOB.get('lipsync') != 'wav2lip': return False, 'désactivée dans les paramètres'
    if _lip['ok'] is False: return False, 'indisponible : ' + _lip['why']
    try:
        repo = Path('/kaggle/working/Wav2Lip')
        if not repo.exists():
            r = sh(['git', 'clone', '--depth', '1', 'https://github.com/Rudrabha/Wav2Lip', str(repo)]); assert r.returncode == 0, 'clone ' + r.stderr[-200:]
            sh(['pip', 'install', '-q', 'librosa', 'opencv-python-headless', 'numba', 'scikit-image'])
            a = (repo / 'audio.py').read_text().replace('librosa.filters.mel(hp.sample_rate, hp.n_fft,', 'librosa.filters.mel(sr=hp.sample_rate, n_fft=hp.n_fft,'); (repo / 'audio.py').write_text(a)
            fd = repo / 'face_detection/detection/sfd/s3fd.pth'; urllib.request.urlretrieve('https://www.adrianbulat.com/downloads/python-fan/s3fd-619a316812.pth', fd)
            for f in (repo / 'inference.py', repo / 'face_detection/api.py'): f.write_text(patch_wav2lip(f.read_text()))
        from huggingface_hub import hf_hub_download
        ck = hf_hub_download('Nekochu/Wav2Lip', 'wav2lip_gan.pth')
        r = sh(['python', 'inference.py', '--checkpoint_path', ck, '--face', str(video), '--audio', str(wav), '--outfile', str(dst), '--nosmooth', '--pads', '0', '10', '0', '0'] + (['--box'] + [str(int(v)) for v in box] if box else []), cwd=repo)
        if r.returncode != 0 or not Path(dst).exists():
            err = (r.stderr or r.stdout)[-300:]
            if 'Face not detected' in err: return False, 'visage non détecté (style trop stylisé ou visage de dos)'
            raise RuntimeError(err)
        _lip['ok'] = True; return True, 'ok'
    except Exception as e:
        why = str(e)[:200]; print('[lipsync] échec :', why)
        if 'clone' in why or 'hf' in why.lower() or 'urlopen' in why.lower() or 'No module' in why: _lip['ok'] = False; _lip['why'] = why     # panne d'installation : inutile de réessayer sur chaque plan
        return False, why
""")

code("""
def speech_span(wav):
    # (début, fin) de la voix en secondes dans la piste du plan ; None si aucune parole détectée
    import numpy as np
    r = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(wav), '-ac', '1', '-ar', '16000', '-f', 's16le', '-'], capture_output=True)
    if r.returncode != 0 or not r.stdout: return None
    x = np.frombuffer(r.stdout, dtype='int16').astype('float32') / 32768.0; n = 320; k = len(x) // n
    if k < 5: return None
    e = np.sqrt((x[:k * n].reshape(k, n) ** 2).mean(1)); th = max(0.02, 0.12 * float(e.max()))
    on = np.where(e > th)[0]
    return (on[0] * n / 16000.0, (on[-1] + 1) * n / 16000.0) if len(on) else None
def mouth_tail(video, wav, dur):
    # sans synchro labiale, le modèle continue de parler après la voix : on arrête l'animation à l'instant le plus calme près de la fin de la voix et on tient cette image
    import numpy as np
    sp = speech_span(wav)
    if not sp or dur - sp[1] < 0.45: return False, 'pas de silence final à couper'
    fps = 30; r = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(video), '-vf', f'fps={fps},scale=64:36,format=gray', '-f', 'rawvideo', '-'], capture_output=True)
    fr = np.frombuffer(r.stdout, dtype='uint8').reshape(-1, 36, 64).astype('float32') if r.returncode == 0 and r.stdout else None
    if fr is None or len(fr) < 10: return False, 'analyse impossible'
    mv = np.abs(np.diff(fr, axis=0)).mean((1, 2)); a, b = max(1, int((sp[1] - 0.25) * fps)), min(len(mv) - 1, int((sp[1] + 0.35) * fps))
    if b <= a: return False, 'voix en fin de clip'
    k = a + int(np.argmin(np.convolve(mv[a:b + 1], np.ones(3) / 3, mode='same'))); th = (k + 1) / fps; out = WORK / 'mt.mp4'
    th = max(th, sp[1] + 0.2); th = min(th, dur)      # v18o : on COUPE le plan peu après la voix (plus d'image figée en fin de plan) ; le montage suit la durée réelle du clip
    ff('-i', video, '-t', f'{th:.3f}', '-map', '0:v', '-map', '0:a?', '-c:a', 'aac', '-c:v', 'libx264', '-crf', 15, '-pix_fmt', 'yuv420p', out)
    shutil.move(str(out), str(video)); return True, f'voix finie à {sp[1]:.1f}s : plan coupé à {th:.1f}s (sans bouche qui bouge ni image figée)'

# ---------- Restauration des visages (GFPGAN) avant le montage : visages plus nets et plus stables. Tout est protégé : en cas d'échec, le clip reste tel quel. ----------
_gfp = {'ok': None, 'why': '', 'obj': None}
def _gfp_load():
    # v18m : plus de basicsr (son installation plante) : modèle GFPGAN chargé par spandrel (déjà utilisé pour l'agrandisseur) + alignement des visages par facexlib
    r_ = sh([sys.executable, '-m', 'pip', 'install', '-q', 'facexlib', 'filterpy'], timeout=900)
    if r_.returncode != 0:
        sh([sys.executable, '-m', 'pip', 'install', '-q', 'numba', 'scipy', 'tqdm'], timeout=900)
        r_ = sh([sys.executable, '-m', 'pip', 'install', '-q', '--no-deps', 'facexlib', 'filterpy'], timeout=900)
        if r_.returncode != 0: raise RuntimeError('installation facexlib impossible : ' + (r_.stderr or r_.stdout)[-160:])
    try: import spandrel
    except Exception: sh([sys.executable, '-m', 'pip', 'install', '-q', 'spandrel'], timeout=900); import spandrel
    import importlib; importlib.invalidate_caches()
    from facexlib.utils.face_restoration_helper import FaceRestoreHelper
    mp = Path('/kaggle/working/GFPGANv1.4.pth')
    if not mp.exists(): urllib.request.urlretrieve('https://github.com/TencentARC/GFPGAN/releases/download/v1.3.0/GFPGANv1.4.pth', mp)
    m = spandrel.ModelLoader().load_from_file(str(mp)).model.eval().half().cuda()
    helper = FaceRestoreHelper(1, face_size=512, crop_ratio=(1, 1), det_model='retinaface_resnet50', save_ext='png', use_parse=True, device='cuda')
    _gfp['obj'] = (m, helper)
def _gfp_run(cf):
    # v18o : le modèle renvoie un TUPLE (image, rgb intermédiaires) et attend des valeurs dans [-1, 1] (l'ancien code appelait .float() sur le tuple : restauration jamais appliquée)
    import cv2, numpy as np, torch
    t = torch.from_numpy(cv2.cvtColor(cf, cv2.COLOR_BGR2RGB).astype('float32') / 255.).permute(2, 0, 1).unsqueeze(0)
    t = ((t - 0.5) / 0.5).half().cuda()
    with torch.no_grad(): o = _gfp['obj'][0](t)
    if isinstance(o, (tuple, list)): o = o[0]
    o = ((o.float().clamp(-1, 1) + 1) / 2)[0].permute(1, 2, 0).cpu().numpy()
    r = cv2.cvtColor((o * 255).astype('uint8'), cv2.COLOR_RGB2BGR)
    if abs(float(r.mean()) - float(cf.mean())) > 45: return cf      # sortie incohérente : on garde le visage d'origine
    return cv2.addWeighted(r, 0.6, cf, 0.4, 0)
def _gfp_by_boxes(im):
    # v18o : facexlib ne trouve pas les visages de dessin animé : on utilise NOTRE détecteur (cascades Haar + dessin), on recadre en carré, on restaure, on recolle avec un masque doux
    import cv2, numpy as np
    H, W = im.shape[:2]; n = 0; out = im.copy()
    for (x, y, w, h) in _face_boxes(im[:, :, ::-1].copy()):
        if w < 0.05 * W: continue
        c = int(max(w, h) * 1.5); cx, cy = x + w // 2, y + h // 2; x0, y0 = max(0, cx - c // 2), max(0, cy - c // 2); x1, y1 = min(W, x0 + c), min(H, y0 + c)
        crop = out[y0:y1, x0:x1]
        if crop.shape[0] < 24 or crop.shape[1] < 24: continue
        r = cv2.resize(_gfp_run(cv2.resize(crop, (512, 512), interpolation=cv2.INTER_AREA)), (crop.shape[1], crop.shape[0]), interpolation=cv2.INTER_LANCZOS4)
        m = np.zeros(crop.shape[:2], 'float32'); cv2.ellipse(m, (crop.shape[1] // 2, crop.shape[0] // 2), (int(crop.shape[1] * .36), int(crop.shape[0] * .42)), 0, 0, 360, 1.0, -1); m = cv2.GaussianBlur(m, (0, 0), max(2, crop.shape[1] / 18))[..., None]
        out[y0:y1, x0:x1] = (r * m + crop * (1 - m)).astype('uint8'); n += 1
    return out, n
def _gfp_frame(im):
    import cv2, numpy as np
    m, helper = _gfp['obj']; helper.clean_all(); helper.read_image(im)
    try: n = helper.get_face_landmarks_5(only_center_face=False, eye_dist_threshold=5)
    except Exception: n = 0
    if not n: return _gfp_by_boxes(im)
    helper.align_warp_face()
    for cf in helper.cropped_faces: helper.add_restored_face(_gfp_run(cf))
    helper.get_inverse_affine(None); return helper.paste_faces_to_input_image(upsample_img=im), n
def face_restore(video):
    if _gfp['ok'] is False: return False, _gfp['why']
    try:
        if _gfp['obj'] is None: _gfp_load()
        import cv2
        fps = probe_fps(video); d = WORK / 'gfp'; frames_of(video, d); found = 0; fs = sorted(d.glob('*.png'))
        for k, p_ in enumerate(fs):
            im = cv2.imread(str(p_)); out, n = _gfp_frame(im); found = max(found, n)
            if k == 8 and found == 0: shutil.rmtree(d, ignore_errors=True); return False, 'aucun visage détecté (facexlib ni détecteur de dessin) : plan laissé tel quel'
            cv2.imwrite(str(p_), out)
        tmp = WORK / 'gfp_v.mp4'; encode(d, fps, tmp); out_f = WORK / 'gfp_f.mp4'
        ff('-i', tmp, '-i', video, '-map', '0:v', '-map', '1:a?', '-c:v', 'copy', '-c:a', 'copy', '-shortest', out_f); shutil.move(str(out_f), str(video)); shutil.rmtree(d, ignore_errors=True); return True, f'{found} visage(s) restauré(s)'
    except Exception as e:
        why = str(e)[:160]; print('[face_restore] échec :', why); _gfp['ok'] = False; _gfp['why'] = why; return False, why
""")

code("""
# ---------- Lot IMAGES : SDXL-Turbo (+ IP-Adapter pour garder le même visage entre images clés, à partir des fiches générées par le pipeline) ----------
IP_SCALE = 0.5    # un seul personnage : la référence est un PORTRAIT (plus une fiche) ; 0,35 ne gardait pas assez le visage identique, plus haut risque la copie (rejetée par ref_and_bg_check)
IP_PAIR = 0.45    # deux personnages : chaque référence n'agit que sur SA moitié de l'image (masques), sinon les deux prendraient le même visage
REF_SIM_MAX = 0.95
def ref_and_bg_check(img, ref_path):
    # refuse une image clé qui recopie sa référence ou qui n'a pas de décor (fond uni)
    probs = []
    try:
        import numpy as np, cv2
        a = np.array(img.convert('RGB').resize((160, 120)))
        g = cv2.cvtColor(a, cv2.COLOR_RGB2GRAY); e = cv2.Canny(g, 60, 120)
        bord = np.concatenate([a[:18].reshape(-1, 3), a[:, :14].reshape(-1, 3), a[:, -14:].reshape(-1, 3)]).astype('float32')
        be = np.concatenate([e[:18].ravel(), e[:, :14].ravel(), e[:, -14:].ravel()]).mean() / 255.0
        if bord.std(axis=0).mean() < 14 and be < 0.02: probs.append('fond uni (aucun décor visible)')
        if ref_path and Path(ref_path).exists():
            from PIL import Image as _I
            r = np.array(_I.open(ref_path).convert('RGB').resize((160, 120)))
            h1 = cv2.calcHist([a], [0, 1, 2], None, [8, 8, 8], [0, 256] * 3).ravel(); h2 = cv2.calcHist([r], [0, 1, 2], None, [8, 8, 8], [0, 256] * 3).ravel()
            c = float(np.corrcoef(h1, h2)[0, 1]); mad = float(np.abs(a.astype('float32') - r.astype('float32')).mean()) / 255.0
            if (c == c and c > REF_SIM_MAX) or mad < 0.04: probs.append('image trop proche de la référence (copie)')
    except Exception as ex: print('[contrôle] fond/référence indisponible :', str(ex)[:100])
    return probs
def run_images():
    SIGS = {}; it_kind_kf = any(i_.get('kind') == 'keyframe' for i_ in JOB['items'])
    from diffusers import AutoPipelineForText2Image
    from PIL import Image
    mid = JOB['image_model']
    if 'FLUX' in mid:
        from diffusers import FluxPipeline
        fp = FluxPipeline.from_pretrained(mid, torch_dtype=DT); fp.enable_model_cpu_offload()
        for it in JOB['items']:
            dst = OUT / f"{it['id']}.png"
            if dst.exists(): continue
            fp(prompt=it['prompt'], width=(it['w'] // 16) * 16, height=(it['h'] // 16) * 16, num_inference_steps=4, guidance_scale=0.0, max_sequence_length=256, generator=torch.Generator('cpu').manual_seed(it.get('seed', 0))).images[0].save(dst); print('image', it['id'])
        del fp; gc.collect(); torch.cuda.empty_cache(); return
    xl = ('xl' in mid.lower())
    want_ip = any(it.get('refs') for it in JOB['items']) and xl and OPTS.get('ip_adapter', True); extra = {}
    if want_ip:
        try:    # IP-Adapter « vit-h » exige l'encodeur d'images ViT-H (1024) ; sans lui SDXL charge celui de 1280 -> erreur « 1x1280 and 1024x8192 »
            from transformers import CLIPVisionModelWithProjection
            extra['image_encoder'] = CLIPVisionModelWithProjection.from_pretrained('h94/IP-Adapter', subfolder='models/image_encoder', torch_dtype=torch.float16)
        except Exception as e: print('[images] encodeur ViT-H indisponible :', str(e)[:150]); want_ip = False
    pipe = AutoPipelineForText2Image.from_pretrained(mid, torch_dtype=torch.float16, variant='fp16' if xl else None, **extra).to('cuda')
    try: pipe.enable_vae_tiling()
    except Exception: pass
    fast = any(k in mid for k in ('turbo', 'schnell')); ip = False
    SDXL_STEPS = 28
    if xl and not fast and OPTS.get('fast_sampler', True):      # même qualité en ~20 % de temps en moins : DPM++ 2M Karras à 22 étapes au lieu d'Euler à 28
        try:
            from diffusers import DPMSolverMultistepScheduler
            pipe.scheduler = DPMSolverMultistepScheduler.from_config(pipe.scheduler.config, use_karras_sigmas=True, algorithm_type='dpmsolver++'); SDXL_STEPS = 22
        except Exception as e: print('[images] échantillonneur rapide indisponible :', str(e)[:100])
    BUCKETS = [(1024, 1024), (1152, 896), (896, 1152), (1216, 832), (832, 1216), (1344, 768), (768, 1344)]   # tailles d'entraînement de SDXL : au-delà, visages et corps se dupliquent
    def xl_size(w, h): return min(BUCKETS, key=lambda b: abs(b[0] / b[1] - w / h))
    if want_ip:
        for wn in (['ip-adapter-plus-face_sdxl_vit-h.safetensors'] if JOB.get('face_adapter', '1') == '1' else []) + ['ip-adapter_sdxl_vit-h.bin']:      # visage seul d'abord (ne copie plus le fond de la fiche), repli sur l'adaptateur classique
            try: pipe.load_ip_adapter('h94/IP-Adapter', subfolder='sdxl_models', weight_name=wn); pipe.set_ip_adapter_scale(IP_SCALE); ip = True; NOTES.append(f'adaptateur d identité : {wn}'); break
            except Exception as e: print('[images] IP-Adapter', wn, 'indisponible :', str(e)[:150])
        if not ip: print('[images] IP-Adapter indisponible, texte seul')
    i2i = None
    if xl and not fast and JOB.get('decor_ref', '1') == '1' and any(it.get('decor') for it in JOB['items']):
        try:
            from diffusers import AutoPipelineForImage2Image
            i2i = AutoPipelineForImage2Image.from_pipe(pipe)
        except Exception as e: NOTES.append(f"décor imposé indisponible ({str(e)[:100]}) -> texte seul")
    def decor_init(it, gw, gh):      # recadrage de l'image de décor selon l'échelle du plan : gros plan = centre du décor, plan large = décor entier
        d = Image.open(BASE / it['decor']).convert('RGB'); t = str(it.get('shot_type', '')).lower(); z = .55 if any(k in t for k in ('gros', 'rapproch', 'close')) else (.8 if 'moyen' in t or 'medium' in t else 1.0)
        W, H = d.size; cw, ch = int(W * z), int(H * z); x0, y0 = (W - cw) // 2, (H - ch) // 2
        return d.crop((x0, y0, x0 + cw, y0 + ch)).resize((gw, gh), Image.LANCZOS)
    for it in JOB['items']:
        dst = OUT / f"{it['id']}.png"
        if dst.exists(): continue
        gw, gh = (it['w'] // 8) * 8, (it['h'] // 8) * 8
        if xl and not fast: gw, gh = xl_size(it['w'], it['h'])
        kw = dict(prompt=it['prompt'], width=gw, height=gh, num_inference_steps=4 if fast else SDXL_STEPS, guidance_scale=0.0 if fast else 7.0, generator=torch.Generator('cuda').manual_seed(it.get('seed', 0)))
        if not fast and it.get('negative'): kw['negative_prompt'] = it['negative']
        if ip:
            refs = [r_ for r_ in (it.get('refs') or []) if (BASE / r_).exists()]
            if it.get('refs') and len(refs) < len(it['refs']): NOTES.append(f"image de référence introuvable pour {it['id']} : visage non fixé pour ce personnage")
            ref = refs[0] if len(refs) == 1 else None
            kw['ip_adapter_image'] = Image.open(BASE / ref).convert('RGB') if ref else Image.new('RGB', (224, 224), (127, 127, 127))
            pipe.set_ip_adapter_scale(IP_SCALE if ref else 0.0)
            if len(refs) == 2:      # plan à deux : personnage 1 = moitié gauche, personnage 2 = moitié droite (le prompt dit « on the left / on the right »)
                try:
                    from diffusers.image_processor import IPAdapterMaskProcessor
                    ml, mr = Image.new('L', (gw, gh), 0), Image.new('L', (gw, gh), 0); ml.paste(255, (0, 0, gw // 2, gh)); mr.paste(255, (gw // 2, 0, gw, gh))
                    mk = IPAdapterMaskProcessor().preprocess([ml, mr], height=gh, width=gw); mk = [mk.reshape(1, mk.shape[0], mk.shape[2], mk.shape[3])]
                    kw['ip_adapter_image'] = [[Image.open(BASE / refs[0]).convert('RGB'), Image.open(BASE / refs[1]).convert('RGB')]]
                    kw['cross_attention_kwargs'] = {'ip_adapter_masks': mk}; pipe.set_ip_adapter_scale([[IP_PAIR, IP_PAIR]])
                except Exception as e: NOTES.append(f"{it['id']} : références à deux personnages indisponibles ({str(e)[:100]}) -> texte seul"); kw['ip_adapter_image'] = Image.new('RGB', (224, 224), (127, 127, 127)); pipe.set_ip_adapter_scale(0.0)
        best = None
        for att in range(3):      # une image clé avec des personnes dupliquées est refusée et refaite (graine différente) AVANT de lancer la vidéo
            kw['generator'] = torch.Generator('cuda').manual_seed(it.get('seed', 0) + 7919 * att)
            try:
                if i2i is not None and it.get('decor') and (BASE / it['decor']).exists():
                    try:
                        k2 = {k_: v_ for k_, v_ in kw.items() if k_ not in ('width', 'height')}; k2.update(image=decor_init(it, gw, gh), strength=0.72); img = i2i(**k2).images[0]
                    except Exception as e2: NOTES.append(f"{it['id']} : décor imposé impossible ({str(e2)[:100]}) -> texte seul"); img = pipe(**kw).images[0]
                else: img = pipe(**kw).images[0]
            except Exception as e:
                if not ip: raise
                WARN.append(f"IP-Adapter échoué sur {it['id']} ({str(e)[:150]}) -> texte seul"); print(WARN[-1]); ip = False
                try: pipe.unload_ip_adapter()
                except Exception: pass
                kw.pop('ip_adapter_image', None); kw.pop('cross_attention_kwargs', None); img = pipe(**kw).images[0]
            q = visual_check([img], it.get('people', 0))
            if it.get('people'):
                xp = outfit_check(img, it.get('tops')) + ref_and_bg_check(img, (BASE / it['refs'][0]) if it.get('refs') else None) + (ref_and_bg_check(img, BASE / it['refs'][1])[-1:] if len(it.get('refs') or []) > 1 else [])
                if xp: q['problems'] += xp; q['ok'] = False; q['score'] -= 8 * len(xp)
            if it.get('refs') and (BASE / it['refs'][0]).exists():
                sd = style_drift(img, Image.open(BASE / it['refs'][0]))
                if sd: q.setdefault('warn', []).append(sd)
            if q.get('warn') and it['id'] not in REVIEW: REVIEW.append(it['id']); NOTES.append(f"{it['id']} : à vérifier dans la galerie — " + '; '.join(q['warn']))
            if best is None or q['score'] > best[1]['score']: best = (img, q)
            if q['ok']: break
            NOTES.append(f"{it['id']} : image clé refusée (essai {att + 1}/3) : {', '.join(q['problems'])} -> nouvelle image")
        img, q = best
        if not q['ok']: FLAGGED.append(it['id']); NOTES.append(f"{it['id']} : image clé NON conforme après 3 essais : {', '.join(q['problems'])}")
        img.save(dst); print('image', it['id'], 'ok' if q['ok'] else 'À VÉRIFIER')
        try:
            if it.get('kind') == 'keyframe': SIGS[it['id']] = style_sig(img)
        except Exception: pass
    if it_kind_kf:
        for k_, why_ in style_outliers(SIGS).items():
            if k_ not in REVIEW: REVIEW.append(k_)
            NOTES.append(f"{k_} : à vérifier dans la galerie — {why_}")
    del pipe; gc.collect(); torch.cuda.empty_cache()
""")

code("""
# ---------- Lot CLIPS : image clé -> Wan 2.2 (image vers vidéo) -> RIFE -> Real-ESRGAN -> montage du plan ----------
def zoom_clip(img, dst, w, h, dur, fps=25):
    ff('-loop', 1, '-i', img, '-vf', f"scale={w*2}:{h*2}:force_original_aspect_ratio=increase,crop={w*2}:{h*2},zoompan=z='min(zoom+0.0007,1.15)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={int(dur*fps)}:s={w}x{h}:fps={fps},format=yuv420p", '-t', f'{dur:.2f}', '-c:v', 'libx264', '-crf', 18, dst)

def fit_size(ar, frames, budget):
    # Plus grande taille (multiples de 32) dont le nombre de jetons vidéo reste sous le budget : c'est ce nombre qui fixe mémoire ET durée de calcul.
    lat = (frames - 1) // 4 + 1; per = max(budget // lat, 400)
    h = max(256, int((per * 256 / ar) ** .5) // 32 * 32); w = max(256, int(h * ar) // 32 * 32)
    return (min(w, 1280), min(h, 1280))

def frames_broken(fr):
    import numpy as np
    a = np.asarray(fr, dtype='float32')
    return bool(np.isnan(a).any() or a.std() < 0.01 or a.mean() < 0.02)       # noir / uniforme / NaN : débordement float16


# ---------- Contrôle visuel de chaque image clé / chaque plan : doublons de personnes, plan figé, caméra qui bouge ----------
FLAGGED = []; REVIEW = []; RESTORE_FAIL = []; _CASC = []
def _to_u8(fr):
    import numpy as np
    out = []
    for f in fr:
        a = np.asarray(f)
        if a.dtype != np.uint8: a = (np.clip(a, 0, 1) * 255).astype('uint8') if a.max() <= 1.5 else a.astype('uint8')
        out.append(a)
    return out
def style_sig(img):
    import numpy as np
    a = np.asarray(img.convert('RGB').resize((256, 256)))
    q = (a // 32).reshape(-1, 3); u = len({tuple(x) for x in q[::7]}); gy = np.abs(np.diff(a.astype('int16'), axis=0)).mean()
    return u, float(gy)
def style_drift(img, ref):      # 2D à aplats : peu de teintes ; 3D ombré : beaucoup de teintes et de dégradés
    try:
        u1, g1 = style_sig(img); u2, g2 = style_sig(ref)
        if u1 > 1.9 * u2 + 8 or u1 * 1.9 + 8 < u2: return f"style différent de la fiche personnage ({u1} teintes contre {u2})"
    except Exception: pass
    return ''
def style_outliers(sigs):
    # v18o : contrôleur de style — une image dont le nombre de teintes ou les dégradés s'écartent nettement du reste du film (ex. une image « photo » parmi des images 3D/2D) est signalée avant les clips
    import numpy as np
    if len(sigs) < 3: return {}
    mu, mg = float(np.median([v[0] for v in sigs.values()])), float(np.median([v[1] for v in sigs.values()])); bad = {}
    for k_, (u, g) in sigs.items():
        if u > 1.6 * mu + 8: bad[k_] = f'style différent du reste du film : trop de nuances ({u} teintes contre {mu:.0f}) — probablement plus réaliste/photo'
        elif u * 1.6 + 8 < mu: bad[k_] = f'style différent du reste du film : trop plat ({u} teintes contre {mu:.0f})'
        elif g > 1.8 * mg + 2.5: bad[k_] = f'style différent du reste du film : trop de détails/texture ({g:.1f} contre {mg:.1f}) — probablement plus réaliste/photo'
    return bad
def _face_boxes(a):
    import cv2
    if not _CASC:
        for nm in ('haarcascade_frontalface_default.xml', 'haarcascade_frontalface_alt2.xml'):
            c = cv2.CascadeClassifier(cv2.data.haarcascades + nm)
            if not c.empty(): _CASC.append(c)
        try:      # visages de dessin (2D stylisé) : le détecteur classique ne les voit pas
            ap = Path('/kaggle/working/lbpcascade_animeface.xml')
            if not ap.exists(): urllib.request.urlretrieve('https://raw.githubusercontent.com/nagadomi/lbpcascade_animeface/master/lbpcascade_animeface.xml', ap)
            c = cv2.CascadeClassifier(str(ap))
            if not c.empty(): _CASC.append(c)
        except Exception as e: print('[faces] détecteur de dessins indisponible :', str(e)[:100])
        if not _CASC: raise RuntimeError('détecteur de visages absent')
    g = cv2.cvtColor(a, cv2.COLOR_RGB2GRAY); sc = 480.0 / g.shape[0]
    if sc < 1: g = cv2.resize(g, None, fx=sc, fy=sc)
    m = max(24, int(g.shape[0] * 0.05)); k = (1.0 / sc) if sc < 1 else 1.0; boxes = []
    for c in _CASC: boxes += [tuple(int(v * k) for v in b) for b in c.detectMultiScale(g, 1.1, 4, minSize=(m, m))]
    kept = []
    for b in sorted(boxes, key=lambda b: -b[2]):      # fusion : un visage vu par plusieurs détecteurs ne compte qu'une fois
        cx, cy = b[0] + b[2] / 2, b[1] + b[3] / 2
        if not any(abs(cx - (q[0] + q[2] / 2)) < q[2] * .6 and abs(cy - (q[1] + q[3] / 2)) < q[3] * .6 for q in kept): kept.append(b)
    return kept
def _faces(a): return [b[2] for b in _face_boxes(a)]
def _color_ratio(hsv, name):
    H, S, V = hsv[..., 0].astype(int), hsv[..., 1].astype(int), hsv[..., 2].astype(int); n = (name or '').lower().split()[-1]
    rules = {'black': V < 70, 'white': (S < 45) & (V > 170), 'grey': (S < 50) & (V >= 70) & (V <= 190), 'gray': (S < 50) & (V >= 70) & (V <= 190),
             'red': ((H < 8) | (H > 170)) & (S > 90) & (V > 60), 'orange': (H >= 8) & (H < 20) & (S > 100) & (V > 80), 'yellow': (H >= 20) & (H < 36) & (S > 90) & (V > 90),
             'green': (H >= 36) & (H < 86) & (S > 60) & (V > 50), 'turquoise': (H >= 86) & (H < 98) & (S > 60), 'blue': (H >= 98) & (H < 130) & (S > 60) & (V > 40),
             'purple': (H >= 130) & (H < 155) & (S > 50), 'pink': (H >= 155) & (H <= 170) & (S > 50) & (V > 120), 'brown': (H >= 5) & (H < 22) & (S > 70) & (V > 30) & (V < 170),
             'beige': (H >= 12) & (H < 30) & (S > 30) & (S < 120) & (V > 150), 'burgundy': ((H < 8) | (H > 165)) & (S > 80) & (V < 130)}
    return float(rules[n].mean()) if n in rules else None
def outfit_check(img, tops):
    # le haut porté (couleur) doit être celui de la fiche personnage : sinon image refusée (v17d : 5 tenues différentes pour le même personnage)
    probs = []
    try:
        import numpy as np, cv2
        if not tops: return probs
        a = np.array(img.convert('RGB')); boxes = sorted(_face_boxes(a), key=lambda b: b[0])
        if not boxes: return probs
        if len(tops) == 1: boxes = [max(boxes, key=lambda b: b[2])]
        elif len(boxes) >= 2: boxes = [boxes[0], boxes[-1]]
        else: return probs
        hsv = cv2.cvtColor(a, cv2.COLOR_RGB2HSV); H, W = a.shape[:2]
        for k, (x, y, w_, h_) in enumerate(boxes[:len(tops)]):
            x0, x1, y0, y1 = max(0, int(x - 0.1 * w_)), min(W, int(x + 1.1 * w_)), min(H - 1, int(y + 1.4 * h_)), min(H, int(y + 2.8 * h_))
            if x1 - x0 < 8 or y1 - y0 < 8: continue
            r = _color_ratio(hsv[y0:y1, x0:x1], tops[k])
            if r is not None and tops[k].lower().split()[-1] in ('grey', 'gray', 'white', 'black') and (_color_ratio(hsv[y0:y1, x0:x1], 'blue') or 0) > 0.22: probs.append(f"vêtement : « {tops[k]} » attendu pour la personne {k + 1}, mais le haut est bleu")
            if r is not None and r < 0.30: probs.append(f"vêtement : « {tops[k]} » attendu pour la personne {k + 1}, couleur absente du torse ({r:.0%})")
    except Exception as ex: print('[contrôle] vêtements indisponible :', str(ex)[:100])
    return probs
def _count_faces(a): return len(_faces(a))
def visual_check(frames, expected, motion=False):
    # retourne {ok, problems, score, faces, motion}. Un contrôle qui ne peut pas tourner ne bloque jamais (ok=True).
    r = {'ok': True, 'problems': [], 'score': 0.0, 'faces': 0, 'motion': 0.0}
    try:
        import cv2, numpy as np
        arr = _to_u8(frames); n = len(arr); idx = sorted({0, n // 3, (2 * n) // 3, n - 1})
        cnt = []
        if expected:
            try: cnt = sorted(_count_faces(arr[i]) for i in idx)
            except Exception as e: print('[contrôle] visages indisponible :', str(e)[:100])
        if cnt:
            r['faces'] = cnt[-2] if len(cnt) > 1 else cnt[-1]
            if r['faces'] > expected: r['problems'].append(f"{r['faces']} visages pour {expected} personne(s) (doublons)"); r['score'] -= 10 * (r['faces'] - expected)
            if not motion and expected >= 2 and r['faces'] < expected: r.setdefault('warn', []).append(f"visage(s) détecté(s) : {r['faces']} pour {expected} personnes (détecteur peu fiable sur dessin : à vérifier à l'œil)")
        if motion and n > 8:      # coupure interne : saut brusque entre deux images consécutives (le modèle « change de plan » tout seul)
            g = [cv2.resize(cv2.cvtColor(a_, cv2.COLOR_RGB2GRAY), (64, 36)).astype('float32') for a_ in arr]; dd = [float(np.abs(g[k + 1] - g[k]).mean()) for k in range(n - 1)]
            med = float(np.median(dd)) + 1e-3; mx = max(dd)
            if mx > max(18.0, 8 * med): r['cut_at'] = dd.index(mx) + 1; r['problems'].append(f"coupure interne au plan à l'image {r['cut_at']}/{n}"); r['score'] -= 8
        if motion and n > 4:
            sm = [cv2.cvtColor(cv2.resize(arr[i], (128, 72)), cv2.COLOR_RGB2GRAY).astype('float32') for i in idx]
            r['motion'] = float(np.mean([np.abs(sm[k + 1] - sm[k]).mean() for k in range(len(sm) - 1)]))
            if r['motion'] < 0.8: r['problems'].append(f"plan quasi figé (mouvement {r['motion']:.2f})"); r['score'] -= 5
            if expected:      # le sujet ne doit pas se rapprocher de la caméra : taille du plus grand visage au début et à la fin
                try:
                    f0, f1 = _faces(arr[0]), _faces(arr[-1])
                    if f0 and f1 and max(f1) > 1.3 * max(f0): r['problems'].append(f"le sujet se rapproche de la caméra (visage x{max(f1) / max(f0):.1f})"); r['score'] -= 6; r['grow'] = max(f1) / max(f0)
                except Exception as ex: print('[contrôle] taille du visage indisponible :', str(ex)[:100])
            (dx, dy), resp = cv2.phaseCorrelate(sm[0], sm[-1])
            if resp > 0.3 and max(abs(dx), abs(dy)) > 128 * 0.04: r['problems'].append(f"caméra qui bouge (décalage {max(abs(dx), abs(dy)):.0f}px)"); r['score'] -= 4
    except Exception as e: print('[contrôle] indisponible :', str(e)[:120])
    r['ok'] = not r['problems']; return r

FAST_ID = 'FastVideo/FastWan2.2-TI2V-5B-FullAttn-Diffusers'; STD_ID = 'Wan-AI/Wan2.2-TI2V-5B-Diffusers'
def wan_cls(mid):
    from diffusers import WanImageToVideoPipeline, WanPipeline
    return (WanImageToVideoPipeline, True) if (('TI2V' in mid) or ('I2V' in mid)) else (WanPipeline, False)

def encode_prompts(mid, dtype, prompts, negs, fast):
    # ÉTAPE A : l'encodeur de texte (UMT5-XXL, ~11 Go) tourne SEUL sur le GPU, puis il est supprimé : il ne cohabite jamais avec le modèle vidéo.
    cls, _ = wan_cls(mid); out = {}
    tp = cls.from_pretrained(mid, transformer=None, vae=None, torch_dtype=dtype).to('cuda')
    with torch.no_grad():
        for k, (p, n) in enumerate(zip(prompts, negs)):
            pe, ne = tp.encode_prompt(prompt=p, negative_prompt=None if fast else n, do_classifier_free_guidance=not fast, max_sequence_length=512, device='cuda')
            out[k] = (pe.detach().cpu(), None if ne is None else ne.detach().cpu())
    del tp; gc.collect(); torch.cuda.empty_cache(); return out

def load_pipe(mid, dtype, embeds_mode=True):
    from diffusers import AutoencoderKLWan, UniPCMultistepScheduler
    cls, i2v = wan_cls(mid)
    vae = AutoencoderKLWan.from_pretrained(mid, subfolder='vae', torch_dtype=torch.float32)
    kw = dict(vae=vae, torch_dtype=dtype)
    if embeds_mode: kw.update(text_encoder=None, tokenizer=None)          # prompts déjà encodés : l'encodeur n'est même pas chargé
    pipe = cls.from_pretrained(mid, **kw)
    if 'FastWan' in mid: pipe.scheduler = UniPCMultistepScheduler.from_config(pipe.scheduler.config, flow_shift=8.0)
    try: pipe.vae.enable_tiling(); pipe.vae.enable_slicing()          # le décodage vidéo est un pic mémoire
    except Exception as e: print('[clips] VAE tiling indisponible :', str(e)[:100])
    total = torch.cuda.get_device_properties(0).total_memory / 1e9; fp8 = False
    if embeds_mode:
        if total < 20:   # T4/P100 : poids du modèle vidéo stockés en fp8 (~5 Go au lieu de ~10 Go), calcul en fp16
            try: pipe.transformer.enable_layerwise_casting(storage_dtype=torch.float8_e4m3fn, compute_dtype=dtype); fp8 = True
            except Exception as e: WARN.append('fp8 indisponible (' + str(e)[:100] + ') -> poids en 16 bits')
        pipe.to('cuda')
    else: pipe.enable_model_cpu_offload()
    NOTES.append(f"[GPU] {torch.cuda.get_device_name(0)} {total:.1f} Go | après chargement : {torch.cuda.memory_allocated() / 1e9:.1f} Go utilisés | précision {str(dtype).split('.')[-1]} | poids fp8 : {fp8} | encodeur texte séparé : {embeds_mode}")
    return pipe, i2v

def hard_reset(state):
    # Après un échec mémoire : on libère TOUT (une exception garde les tenseurs en vie) et on recharge le modèle si le GPU reste plein.
    gc.collect(); torch.cuda.empty_cache()
    free = torch.cuda.mem_get_info()[0] / 1e9
    if free < 5.0:
        print(f'[clips] GPU encore plein ({free:.1f} Go libres) -> rechargement du modèle'); state['pipe'] = None; gc.collect(); torch.cuda.empty_cache()
        state['pipe'], state['i2v'] = load_pipe(state['mid'], state['dtype'], state.get('embeds') is not None)

def run_clips():
    from diffusers.utils import export_to_video
    from PIL import Image, ImageOps
    low = OPTS.get('low_vram', False)
    mid = JOB['video_model']; dtype = DT
    state = {'mid': mid, 'dtype': dtype, 'embeds': None}
    def start(mid_):
        fast_ = 'FastWan' in mid_
        try: state['embeds'] = encode_prompts(mid_, dtype, [it['prompt'] for it in JOB['items']], [it.get('negative') or '' for it in JOB['items']], fast_)
        except Exception as e: state['embeds'] = None; WARN.append('encodage du texte séparé impossible (' + str(e)[:140] + ') -> chargement classique avec décharge CPU'); print(WARN[-1]); gc.collect(); torch.cuda.empty_cache()
        state['pipe'], state['i2v'] = load_pipe(mid_, dtype, state['embeds'] is not None)
    try: start(mid)
    except Exception as e:
        if mid == STD_ID: raise
        WARN.append(f'modèle {mid} indisponible ({str(e)[:120]}) -> Wan 2.2 standard (plus lent)'); print(WARN[-1]); gc.collect(); torch.cuda.empty_cache()
        mid = state['mid'] = STD_ID; start(mid)
    fast = 'FastWan' in state['mid']; native = 24 if 'TI2V' in state['mid'] else 16
    steps = 4 if fast else (24 if low else 30); guidance = 0.0 if fast else 5.0
    budget = int((18000 if low else (30000 if fast else 22000)) * min(1.6, max(0.8, float(JOB.get('clip_detail', '1') or 1))))                # jetons vidéo : réglé pour 15 Go (T4/P100)
    style = 'realiste' if 'photorealistic' in (JOB['items'][0]['prompt'] if JOB['items'] else '') else '3d'
    print(f"[clips] modèle {state['mid']} | {steps} étapes | guidance {guidance} | précision {dtype} | budget {budget} jetons")
    cur = {'dtype': dtype, 'scale': 1.0}; RETRY_USED = [0]; RETRY_BUDGET = int(OPTS.get('retry_budget', 4)); MAX_RETRY = int(OPTS.get('max_retry', 2)); T_START = time.time()
    def gen_clip(it, i, frames, ar, seed):
        fr = None; used = ''; budget_ = budget; dtype_ = cur['dtype']; scale_ = cur['scale']
        ladder = [(int(budget_ * scale_), frames, dtype_, scale_), (int(budget_ * scale_ * .65), frames, dtype_, scale_ * .65), (int(budget_ * scale_ * .4), max(49, (frames // 2) // 4 * 4 + 1), dtype_, scale_ * .4)]
        for k, (bud, nf, dt, sc) in enumerate(ladder):
            gw, gh = fit_size(ar, nf, bud); err = None
            if state['dtype'] != dt: state['dtype'] = dt; state['pipe'] = None; gc.collect(); torch.cuda.empty_cache(); state['pipe'], state['i2v'] = load_pipe(state['mid'], dt, state['embeds'] is not None)
            kw = dict(height=gh, width=gw, num_frames=nf, num_inference_steps=steps, guidance_scale=guidance, generator=torch.Generator('cuda').manual_seed(seed))
            if state['embeds'] is not None:
                pe, ne = state['embeds'][i]; kw['prompt_embeds'] = pe.to('cuda', dtype=state['dtype'])
                if ne is not None: kw['negative_prompt_embeds'] = ne.to('cuda', dtype=state['dtype'])
            else:
                kw['prompt'] = it['prompt']
                if not fast and it.get('negative'): kw['negative_prompt'] = it['negative']
            if state['i2v'] and it.get('image'): kw['image'] = ImageOps.fit(Image.open(BASE / it['image']).convert('RGB'), (gw, gh), method=Image.LANCZOS)
            try:
                with torch.inference_mode(): out = state['pipe'](**kw).frames[0]
                if frames_broken(out):
                    err = 'images noires/NaN (débordement float16)'
                    if dt == torch.float16 and torch.cuda.is_available(): ladder.insert(k + 1, (bud, nf, torch.bfloat16, sc))
                else: fr = out; used = f'{gw}x{gh}, {nf} images'; cur['dtype'] = dt; cur['scale'] = sc
            except Exception as e: err = f'{type(e).__name__}: {str(e)[:170]}'
            if fr is not None: break
            WARN.append(f"{it['id']} : essai {k + 1} ({gw}x{gh}, {nf} images) échoué : {err} [GPU utilisé {torch.cuda.memory_allocated() / 1e9:.1f} Go, pic {torch.cuda.max_memory_allocated() / 1e9:.1f} Go]"); print(WARN[-1]); hard_reset(state)
        return fr, used
    NOTES_OK = []
    for i, it in enumerate(JOB['items']):
        dst = OUT / f"{it['id']}.mp4"
        if dst.exists(): continue
        t0 = time.time(); secs = min(3.0 if low else 5.0, max(2.0, it['dur'])); frames = min(121, int(secs * native) // 4 * 4 + 1)
        ar = it['w'] / it['h']; fr = None; used = ''; best = None
        for att in range(1 + MAX_RETRY):     # le plan est contrôlé tout de suite ; s'il est défectueux, SEUL ce plan est refait (modèle déjà chargé : pas de nouveau chargement)
            fr_, used_ = gen_clip(it, i, frames, ar, it.get('seed', 0) + 7919 * att)
            if fr_ is None: break
            q = visual_check(fr_, it.get('people', 0), motion=True)
            if q.get('cut_at'):      # coupure tardive : on garde la partie avant la coupure ; trop tôt : le plan est refait
                k_ = q['cut_at']
                if k_ <= 3:      # la 1re image du clip ne ressemble pas à l'image clé : on la retire (au lieu de refaire le plan : ≈ 13 min GPU)
                    fr_ = fr_[k_:]; q['problems'] = [x_ for x_ in q['problems'] if 'coupure' not in x_]; q['score'] += 8; q['ok'] = not q['problems']; NOTES.append(f"{it['id']} : {k_} première(s) image(s) parasite(s) retirée(s)")
                elif k_ >= 0.4 * len(fr_):
                    fr_ = fr_[:k_ - 1]; q['problems'] = [x_ for x_ in q['problems'] if 'coupure' not in x_]; q['score'] += 8; q['ok'] = not q['problems']; NOTES.append(f"{it['id']} : coupure interne détectée, plan tronqué avant la coupure ({k_ - 1} images gardées)")
            if best is None or q['score'] > best[1]['score']: best = (fr_, q, used_)
            if q['ok']: break
            NOTES.append(f"{it['id']} : contrôle qualité essai {att + 1} : {', '.join(q['problems'])}" + (' -> nouvel essai de ce plan seul' if att < MAX_RETRY and RETRY_USED[0] < RETRY_BUDGET else ''))
            RETRY_USED[0] += 1
            if att >= 1 and q['problems'] and all('coupure' in x_ for x_ in q['problems']): break      # coupure seule : un seul nouvel essai
            if RETRY_USED[0] > RETRY_BUDGET or time.time() - T_START > 8400: break
        if best:
            fr, q, used = best
            if not q['ok']: FLAGGED.append(it['id']); NOTES.append(f"{it['id']} : plan NON conforme après contrôle (meilleur essai gardé) : {', '.join(q['problems'])}")
            else: NOTES.append(f"{it['id']} : contrôle visuel OK (visages {q['faces']}/{it.get('people', 0)}, mouvement {q['motion']:.1f})")
        if fr is None:
            if not it.get('image') or not NOTES_OK: raise RuntimeError(f"{it['id']} : Wan impossible malgré 3 essais — arrêt immédiat du lot pour ne pas gaspiller d'heures GPU ({WARN[-1][:300]})")
            WARN.append(f"{it['id']} : Wan impossible -> image clé animée par zoom (DÉGRADÉ)"); DEGRADED.append(it['id']); print(WARN[-1])
            zoom_clip(BASE / it['image'], dst, it['w'], it['h'], it['dur']); continue
        raw = WORK / f"{it['id']}_raw.mp4"; export_to_video(fr, str(raw), fps=native)
        final = OUT / f"{it['id']}.mp4"; info = postprocess(raw, final, it['w'], it['h'], it['dur'], style, stretch_ok=not it.get('audio'))
        try:      # v18o : contrôleur de style du clip — le clip ne doit pas devenir plus réaliste (ou plus plat) que son image clé
            if it.get('image') and len(fr) > 2:
                k0 = style_sig(Image.open(BASE / it['image'])); k1 = style_sig(Image.fromarray(_to_u8(fr[len(fr) // 2:len(fr) // 2 + 1])[0]))
                if k1[0] > 1.7 * k0[0] + 8 or k1[0] * 1.7 + 8 < k0[0]:
                    NOTES.append(f"{it['id']} : le style du clip dérive de l'image clé ({k1[0]} teintes contre {k0[0]}) : à vérifier")
                    if it['id'] not in REVIEW: REVIEW.append(it['id'])
        except Exception as e_: NOTES.append(f"{it['id']} : contrôle de style indisponible ({str(e_)[:80]})")
        NOTES_OK.append(1); NOTES.append(f"{it['id']} : animé par Wan ({used}, {steps} étapes) en {time.time() - t0:.0f}s")
        big = False; box = None; tp_ = str(it.get('shot_type', '')).lower(); close = any(k_ in tp_ for k_ in ('gros', 'rapproch', 'close', 'moyen', 'medium')) or (it.get('faces', 0) == 1 and 'ensemble' not in tp_ and 'large' not in tp_)
        try:      # détecteur de visages (cascades Haar + dessin) : taille et boîte du visage principal
            a0 = _to_u8(fr[:1])[0]; fz = _face_boxes(a0)
            if fz:
                bx = max(fz, key=lambda b_: b_[2]); big = bx[2] >= 0.10 * a0.shape[1]; sc_ = it['w'] / a0.shape[1]; pd = int(bx[3] * .2)
                box = (max(0, (bx[1] - pd) * sc_), (bx[1] + bx[3] + pd) * sc_, max(0, (bx[0] - pd) * sc_), (bx[0] + bx[2] + pd) * sc_)
        except Exception as e_: NOTES.append(f"{it['id']} : détecteur de visage indisponible ({str(e_)[:80]})")
        lip_ok = False
        if it.get('audio') and it.get('lip') and not (big or close): NOTES.append(f"{it['id']} : synchro labiale non appliquée (cadrage « {tp_ or '?'} », {it.get('faces', '?')} personnage(s), visage {'détecté mais petit' if box else 'non détecté'} : évite la déformation)")
        elif it.get('audio') and it.get('lip'):
            ls = WORK / f"{it['id']}_ls.mp4"; ok, why = lipsync(final, BASE / it['audio'], ls, box if big else None)
            if ok: shutil.move(str(ls), str(final)); lip_ok = True
            NOTES.append(f"{it['id']} : synchro labiale " + ('Wav2Lip appliquée (bouche pilotée par la voix)' if ok else f'NON appliquée — {why}'))
        elif it.get('audio'): NOTES.append(f"{it['id']} : synchro labiale non demandée (plan à plusieurs personnages ou locuteur hors champ)")
        if it.get('audio') and it.get('lip') and not lip_ok:
            try: ok_t, why_t = mouth_tail(final, BASE / it['audio'], float(it['dur'])); NOTES.append(f"{it['id']} : bouche après la voix : " + why_t)
            except Exception as e_: NOTES.append(f"{it['id']} : bouche après la voix non traitée ({str(e_)[:100]})")
        if it.get('people') and JOB.get('face_restore', '1') == '1' and time.time() - T_START < 7500:
            ok_r, why_r = face_restore(final); NOTES.append(f"{it['id']} : restauration du visage " + ('appliquée' if ok_r else f'NON appliquée — {why_r}'))
            if not ok_r and it['id'] not in REVIEW: REVIEW.append(it['id']); RESTORE_FAIL.append(it['id'])      # v18o : visage non restauré = plan signalé (pénalise le score, apparaît dans le résultat)
        print(f"clip {i+1}/{len(JOB['items'])} {it['id']} en {time.time()-t0:.0f}s : {info}"); del fr; gc.collect(); torch.cuda.empty_cache()
    state['pipe'] = None; gc.collect(); torch.cuda.empty_cache()
""")

code("""
# ---------- Lot TTS : XTTS-v2 (voix intégrées, expressif) ; repli Piper ----------
EMO = {'joie': (1.12, .85), 'colère': (1.18, .9), 'peur': (1.1, .9), 'pleurs': (.88, .95), 'tristesse': (.85, .7), 'surprise': (1.1, .85), 'neutre': (1.0, .7)}   # (vitesse, température)
LANG = {'fr': 'fr', 'en': 'en', 'es': 'es'}
def run_tts():
    xtts = None
    def _eng(it): return it.get('engine') or ('piper' if JOB.get('tts_engine') == 'piper' else 'xtts')      # v18j : moteur choisi par réplique (français -> Piper)
    if any(_eng(it) == 'xtts' for it in JOB['items']):
        try:
            from TTS.api import TTS
            xtts = TTS('tts_models/multilingual/multi-dataset/xtts_v2').to('cuda')
        except Exception as e: print('[tts] XTTS indisponible -> Piper :', str(e)[:200])
    cache = {}
    for it in JOB['items']:
        dst = OUT / f"{it['id']}.wav"
        if dst.exists(): continue
        raw = str(dst) + '.raw.wav'; sp, tmp = EMO.get(it.get('emotion'), EMO['neutre'])
        done = False
        if xtts and _eng(it) == 'xtts':
            try:
                txt = it['text'] + (' !' if it.get('emotion') in ('joie', 'colère', 'surprise') and not it['text'].rstrip().endswith(('!', '?')) else '')
                xtts.tts_to_file(text=txt, speaker=it.get('xtts_speaker') or 'Claribel Dervla', language=LANG.get(it.get('lang'), 'fr'), file_path=raw, speed=sp, temperature=tmp, split_sentences=True); done = True
            except Exception as e: print('[tts] XTTS erreur sur', it['id'], str(e)[:150])
        if not done:
            from huggingface_hub import hf_hub_download
            v = it.get('voice') or 'fr_FR-siwis-medium'; lg, loc = v.split('_')[0], v.split('-')[0]; nm, q = v.split('-')[1], v.split('-')[2]; base = f'{lg}/{loc}/{nm}/{q}/{v}'
            if v not in cache:
                try: cache[v] = (hf_hub_download('rhasspy/piper-voices', base + '.onnx'), hf_hub_download('rhasspy/piper-voices', base + '.onnx.json'))
                except Exception as e:      # voix introuvable : voix de secours DU MÊME GENRE (jamais une voix de l'autre genre)
                    v2 = ('fr_FR-siwis-medium' if it.get('gender') == 'woman' else 'fr_FR-tom-medium') if it.get('lang', 'fr') == 'fr' else ('en_US-amy-medium' if it.get('gender') == 'woman' else 'en_US-ryan-medium')
                    NOTES.append(f"voix {v} indisponible ({str(e)[:80]}) -> {v2}"); v = v2; base = f"{v.split('_')[0]}/{v.split('-')[0]}/{v.split('-')[1]}/{v.split('-')[2]}/{v}"
                    if v not in cache: cache[v] = (hf_hub_download('rhasspy/piper-voices', base + '.onnx'), hf_hub_download('rhasspy/piper-voices', base + '.onnx.json'))
            r = sh(['python', '-m', 'piper', '-m', cache[v][0], '-c', cache[v][1], '-f', raw, '--length-scale', str(1 / sp)], input=it['text']); assert r.returncode == 0, r.stderr[-300:]
        ff('-i', raw, '-ar', 48000, '-ac', 1, '-c:a', 'pcm_s24le', dst); os.remove(raw); print('voix', it['id'])
    if xtts: del xtts; gc.collect(); torch.cuda.empty_cache()
""")

code("""
def run_selftest():
    rep = {'gpu': torch.cuda.get_device_name(0) if torch.cuda.is_available() else None, 'vram_go': round(torch.cuda.get_device_properties(0).total_memory / 1e9, 1) if torch.cuda.is_available() else 0, 'bf16': DT == torch.bfloat16, 'checks': {}}
    from huggingface_hub import HfApi
    api = HfApi()
    for name, mid in (('video', JOB['video_model']), ('image', JOB['image_model']), ('xtts', 'coqui/XTTS-v2'), ('piper', 'rhasspy/piper-voices'), ('wav2lip', 'Nekochu/Wav2Lip')):
        try: api.model_info(mid); rep['checks'][name] = 'ok'
        except Exception as e: rep['checks'][name] = 'ERREUR ' + str(e)[:120]
    for name, fn in (('ffmpeg', lambda: ff('-version')), ('rife', lambda: get_tool('rife', 'rife-ncnn-vulkan') or (_ for _ in ()).throw(RuntimeError('indisponible')))):
        try: fn(); rep['checks'][name] = 'ok'
        except Exception as e: rep['checks'][name] = 'ERREUR ' + str(e)[:120]
    import importlib.util as iu
    rep['preinstalles'] = {m: bool(iu.find_spec(m)) for m in ('diffusers', 'transformers', 'TTS')}
    json.dump(rep, open(OUT / 'selftest.json', 'w'), ensure_ascii=False, indent=1); print(json.dumps(rep, ensure_ascii=False, indent=1))

PROC = None; B_ITEMS = []
def launch_worker():
    # T4 x2 : la moitié des éléments part sur le 2e GPU. Le quota Kaggle compte la durée de session : deux GPU en parallèle = environ moitié moins d'heures pour le même travail.
    global PROC, B_ITEMS
    if WORKER or JOB['kind'] not in ('images', 'clips') or OPTS.get('single_gpu') or not torch.cuda.is_available() or torch.cuda.device_count() < 2 or len(JOB['items']) < 2: return
    try:
        code = '\\n'.join(c for c in get_ipython().user_ns['_ih'][1:] if c.strip())      # le code des cellules déjà exécutées (la courante comprise)
        costs = [0.0, 0.0]; parts = [[], []]
        for it in sorted(JOB['items'], key=lambda i: -float(i.get('dur', 1) or 1)):
            k = 0 if costs[0] <= costs[1] else 1; parts[k].append(it); costs[k] += float(it.get('dur', 1) or 1) + 3
        order = {it['id']: n for n, it in enumerate(JOB['items'])}
        A, B = (sorted(p, key=lambda i: order[i['id']]) for p in parts)
        if not A or not B: return
        jb = dict(JOB); jb['items'] = B; Path('/kaggle/working/job_b.json').write_text(json.dumps(jb)); Path('/kaggle/working/worker_nb.py').write_text(code, encoding='utf-8')
        env = dict(os.environ, AIAS_WORKER='1', AIAS_JOB='/kaggle/working/job_b.json', AIAS_BASE=str(BASE))
        PROC = subprocess.Popen([sys.executable, '-u', '/kaggle/working/worker_nb.py'], env=env, stdin=subprocess.DEVNULL, stdout=open('/kaggle/working/w1.log', 'w'), stderr=subprocess.STDOUT)
        def _tail():      # le journal du 2e GPU est recopié en direct : plus de blocage invisible
            pos = 0
            while PROC is not None and PROC.poll() is None:
                time.sleep(5)
                try:
                    with open('/kaggle/working/w1.log', encoding='utf-8', errors='ignore') as fh:
                        fh.seek(pos); new = fh.read(); pos = fh.tell()
                    for ln in new.splitlines():
                        if ln.strip() and not any(w_ in ln for w_ in ('Warning', 'warn', 'deprecat', 'torchao', 'Debugger', 'frozen')): print('[GPU1]', ln[:200], flush=True)
                except Exception: pass
        threading.Thread(target=_tail, daemon=True).start()
        JOB['items'] = A; B_ITEMS = B; print(f"2 GPU : {len(A)} élément(s) sur le GPU 0, {len(B)} sur le GPU 1 (en parallèle)")
    except Exception as e: print('2e GPU indisponible, traitement sur un seul GPU :', str(e)[:200]); PROC = None
T_START = time.time()
launch_worker()
RUN = {'selftest': run_selftest, 'images': run_images, 'clips': run_clips, 'tts': run_tts}[JOB['kind']]
ERR = None
try: RUN()
except Exception:
    ERR = traceback.format_exc(); print(ERR)   # l'erreur est renvoyée à l'application (manifest.json) au lieu de rester cachée dans le journal Kaggle
if PROC is not None:      # fusion du 2e GPU ; ce qu'il n'a pas produit (panne, mémoire) est refait ici, un seul essai
    # garde-fou : le 2e GPU a au plus 2 fois la durée du principal + 4 min (images) / + 12 min (clips) ; au-delà il est arrêté et ses éléments sont refaits ici
    _slack = 240 if JOB['kind'] == 'images' else 720
    _limit = min(int(JOB.get('max_minutes', 120)) * 60 - 600, 2 * (time.time() - T_START) + _slack)
    try: PROC.wait(timeout=max(60, _limit))
    except Exception:
        PROC.kill(); NOTES.append('2e GPU arrêté (trop lent ou bloqué) : ses éléments sont refaits sur le GPU principal'); print(NOTES[-1])
    try: print('--- journal du 2e GPU (fin) ---\\n' + ''.join(open('/kaggle/working/w1.log', encoding='utf-8', errors='ignore').readlines()[-25:]))
    except Exception: pass
    W1 = Path('/kaggle/working/out_w1')
    if W1.exists():
        for f_ in W1.iterdir():
            if f_.name == 'manifest.json':
                try:
                    m_ = json.load(open(f_, encoding='utf-8')); WARN += m_.get('warnings', []); NOTES += m_.get('notes', []); DEGRADED += m_.get('degraded', []); FLAGGED += m_.get('flagged', []); REVIEW += m_.get('review', [])
                    if m_.get('error'): NOTES.append('2e GPU : ' + str(m_['error'])[-300:])
                except Exception as e: NOTES.append(f'manifeste du 2e GPU illisible : {e}')
            else: shutil.move(str(f_), str(OUT / f_.name))
    miss = [it for it in B_ITEMS if not any(f_.name.rsplit('.', 1)[0] == it['id'] or f_.name.startswith(it['id'] + '.') for f_ in OUT.iterdir())]
    if miss and not ERR:      # un seul essai de rattrapage
        NOTES.append(f"2e GPU incomplet : {len(miss)} élément(s) refaits sur le GPU principal"); print(NOTES[-1]); JOB['items'] = miss
        try: RUN()
        except Exception: ERR = traceback.format_exc(); print(ERR)
man = {'job_id': JOB.get('job_id'), 'kind': JOB['kind'], 'ids': sorted({f.name.rsplit('.', 1)[0] for f in OUT.iterdir()}), 'warnings': WARN, 'notes': NOTES, 'degraded': DEGRADED, 'flagged': FLAGGED, 'review': REVIEW}
if ERR: man['error'] = ERR[-2500:]
json.dump(man, open(OUT / 'manifest.json', 'w'))
if WORKER: sys.exit(0)      # le 2e processus s'arrête ici : seul le principal fabrique results.zip
with zipfile.ZipFile('/kaggle/working/results.zip', 'w', zipfile.ZIP_STORED) as z:
    for f in OUT.iterdir(): z.write(f, f.name)
shutil.rmtree(OUT); shutil.rmtree(WORK, ignore_errors=True); shutil.rmtree(TOOLS, ignore_errors=True); print('results.zip prêt')
""")
json.dump({"cells":cells,"metadata":{"kernelspec":{"display_name":"Python 3","language":"python","name":"python3"},"language_info":{"name":"python"}},"nbformat":4,"nbformat_minor":5},open('aias_gpu_worker.ipynb','w'),ensure_ascii=False,indent=1)
