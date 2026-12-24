"""Database-backed authentication. Invalid sessions always fail closed."""
import os
from datetime import datetime, timedelta, timezone

import bcrypt
from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from sqlalchemy.orm import Session
from db.session import get_db
from db.models import User

from src.runtime_config import secret

SECRET_KEY = secret("JWT_SECRET", "")
if len(SECRET_KEY) < 32 or SECRET_KEY == "dev-secret-change-me" or SECRET_KEY.startswith("REPLACE_"):
    raise RuntimeError("Set JWT_SECRET to a private random value of at least 32 characters.")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login", auto_error=False)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
    except (ValueError, TypeError):
        return False


def authenticate_user(username: str, password: str, db=None) -> str | None:
    if db is None:
        return None
    account = db.query(User).filter(User.username == username).first()
    if account and account.club_id is not None and account.role in {"viewer", "admin"}:
        if verify_password(password, account.hashed_password):
            return account.role
    return None


def create_access_token(username: str, role: str) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode({"sub": username, "role": role, "iat": now,
                       "exp": now + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)},
                      SECRET_KEY, algorithm=ALGORITHM)


def get_current_user(token: str | None = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> dict:
    unauthorized = HTTPException(status_code=401, detail="Invalid or expired session",
                                 headers={"WWW-Authenticate": "Bearer"})
    if not token:
        raise unauthorized
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM],
                             options={"require_exp": True, "require_sub": True})
        username = payload.get("sub")
        if not isinstance(username, str) or not username:
            raise unauthorized
    except JWTError:
        raise unauthorized
    account = db.query(User).filter(User.username == username).first()
    if not account or account.club_id is None or account.role not in {"viewer", "admin"}:
        raise unauthorized
    # Membership and role are read from the database, never trusted from token claims.
    return {"username": account.username, "role": account.role,
            "user_id": account.user_id, "club_id": account.club_id}


def require_admin(user: dict = Depends(get_current_user)) -> dict:
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    return user
