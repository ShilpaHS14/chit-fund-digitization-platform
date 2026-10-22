import hashlib, hmac, os
from datetime import datetime, timedelta
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from .config import SECRET_KEY
from .database import get_db
from . import models

oauth2 = OAuth2PasswordBearer(tokenUrl="/api/auth/login")

def hash_pw(pw):
    salt = os.urandom(16)
    return salt.hex() + "$" + hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 120000).hex()

def check_pw(pw, stored):
    salt, digest = stored.split("$")
    new = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 120000).hex()
    return hmac.compare_digest(new, digest)

def make_token(uid):
    return jwt.encode({"sub": str(uid), "exp": datetime.utcnow() + timedelta(hours=12)},
                      SECRET_KEY, algorithm="HS256")

def current_user(token=Depends(oauth2), db=Depends(get_db)):
    try:
        uid = int(jwt.decode(token, SECRET_KEY, algorithms=["HS256"])["sub"])
    except Exception:
        raise HTTPException(401, "Session expired. Please log in again.")
    user = db.get(models.User, uid)
    if not user:
        raise HTTPException(401, "User not found")
    return user

def need(*roles):
    def dep(user=Depends(current_user)):
        if user.role not in roles:
            raise HTTPException(403, "Your role cannot do this")
        return user
    return dep