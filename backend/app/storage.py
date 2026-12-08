import hashlib, mimetypes, shutil
from pathlib import Path
from .config import STORAGE

def pdir(pid: str, *sub) -> Path:
    p = STORAGE / "projects" / pid
    for s in sub: p = p / s
    p.mkdir(parents=True, exist_ok=True); return p

def rel(p: Path) -> str: return str(Path(p).resolve().relative_to(STORAGE))
def absp(r: str) -> Path:
    p = (STORAGE / r).resolve()
    if STORAGE not in p.parents and p != STORAGE: raise ValueError("chemin hors stockage")
    return p
def mime(p) -> str: return mimetypes.guess_type(str(p))[0] or {".wav": "audio/wav", ".srt": "text/plain"}.get(Path(p).suffix, "application/octet-stream")
def sha(p) -> str: return hashlib.sha1(Path(p).read_bytes()).hexdigest()[:12]
def purge(pid: str): shutil.rmtree(STORAGE / "projects" / pid, ignore_errors=True)
