import base64, datetime as dt, hashlib, hmac, os
import jwt
from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session
from .config import SECRET_KEY, TOKEN_HOURS
from .db import SessionLocal
from .models import User

def hash_password(pw: str) -> str:
    salt = os.urandom(16); h = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 200_000)
    return "pbkdf2$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(h).decode()

def verify_password(pw: str, stored: str) -> bool:
    try:
        _, s, h = stored.split("$"); salt = base64.b64decode(s)
        return hmac.compare_digest(hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 200_000), base64.b64decode(h))
    except Exception: return False

def make_token(uid: str) -> str:
    return jwt.encode({"sub": uid, "exp": dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=TOKEN_HOURS)}, SECRET_KEY, algorithm="HS256")

def decode_token(t: str) -> str:
    try: return jwt.decode(t, SECRET_KEY, algorithms=["HS256"])["sub"]
    except jwt.ExpiredSignatureError: raise HTTPException(401, "Session expirée, reconnectez-vous")
    except Exception: raise HTTPException(401, "Jeton invalide")

def get_db():
    db = SessionLocal()
    try: yield db
    finally: db.close()

def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    t = None; a = request.headers.get("authorization", "")
    if a.lower().startswith("bearer "): t = a[7:]
    t = t or request.query_params.get("token")      # <video>, <img>, EventSource ne peuvent pas envoyer d'en-tête
    if not t: raise HTTPException(401, "Non authentifié")
    u = db.get(User, decode_token(t))
    if not u: raise HTTPException(401, "Utilisateur introuvable")
    return u
