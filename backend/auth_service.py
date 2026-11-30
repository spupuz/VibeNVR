from datetime import datetime, timedelta, timezone
from typing import Optional
import jwt
from passlib.context import CryptContext
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
import crud
import database
import models

import os
import pyotp
import secrets

# Secret key for JWT (Should be in env var in production)
SECRET_KEY = os.getenv("SECRET_KEY", secrets.token_urlsafe(32))
IS_WEAK_KEY = False
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24 * 2  # 48 hours (Reduced from 7 days for security)

# --- Cookie security policy -------------------------------------------------
# COOKIE_SECURE governs the `Secure` flag of the HttpOnly auth cookies. This
# helper is the single source of truth for that flag so that password login,
# session bootstrap and SSO/OAuth login can never drift apart.
_COOKIE_SECURE_TRUTHY = ("true", "1", "yes", "on")
_COOKIE_SECURE_FALSY = ("false", "0", "no", "off")


def resolve_cookie_secure(request: Request) -> bool:
    """Return True when auth cookies must carry the `Secure` flag.

    `COOKIE_SECURE` may be an explicit override (`true`/`false`) or `auto`
    (default). In `auto` mode the flag is enabled whenever the request reached
    us over HTTPS, either terminated by a reverse proxy (`X-Forwarded-Proto`,
    set by the bundled Nginx frontend) or served directly over TLS.
    """
    mode = os.getenv("COOKIE_SECURE", "auto").strip().lower()
    if mode in _COOKIE_SECURE_TRUTHY:
        return True
    if mode in _COOKIE_SECURE_FALSY:
        return False

    # Multiple proxies append to the header; the left-most value is the client's.
    forwarded_proto = request.headers.get("x-forwarded-proto", "")
    if forwarded_proto.split(",")[0].strip().lower() == "https":
        return True
    return request.url.scheme == "https"

pwd_context = CryptContext(schemes=["argon2"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/login")

def verify_password(plain_password, hashed_password):
    return pwd_context.verify(plain_password, hashed_password)

def get_password_hash(password):
    return pwd_context.hash(password)

def generate_totp_secret():
    return pyotp.random_base32()

def verify_totp(secret: str, code: str):
    if not secret:
        return False
    totp = pyotp.TOTP(secret)
    return totp.verify(code, valid_window=1)

def get_totp_uri(secret: str, username: str):
    return pyotp.TOTP(secret).provisioning_uri(name=username, issuer_name="VibeNVR")

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(minutes=15)
    to_encode.update({"exp": expire})
    # PyJWT: encode() returns str directly (unlike python-jose which returned bytes in older versions)
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

from fastapi import Header

async def get_current_user(
    token: str = Depends(OAuth2PasswordBearer(tokenUrl="auth/login", auto_error=False)), 
    x_api_key: Optional[str] = Header(None),
    db: Session = Depends(database.get_db)
):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    
    if x_api_key:
        token_hash = hash_api_token(x_api_key)
        db_token = crud.get_api_token_by_hash(db, token_hash)
        if db_token and db_token.is_active and not _is_api_token_expired(db_token):
            return db_token.created_by
            
    if not token:
        raise credentials_exception
        
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise credentials_exception
    except jwt.PyJWTError:
        raise credentials_exception
    
    user = db.query(models.User).filter(models.User.username == username).first()
    if user is None:
        raise credentials_exception
    return user



async def get_current_active_admin(current_user: models.User = Depends(get_current_user)):
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, 
            detail="Admin privileges required"
        )
    return current_user

def is_admin(user: models.User) -> bool:
    """
    Centralized helper for inline role checks within mixed-access endpoints
    (i.e., endpoints accessible by both admin and regular users, where admin
    gets extra permissions). Always prefer Depends(get_current_active_admin)
    for admin-only endpoints instead.
    """
    return user.role == "admin"

async def get_current_user_from_query(token: str, db: Session = Depends(database.get_db)):
    """
    Alternative auth dependency extracting token from query param ?token=...
    Used for static media files where Headers cannot be easily set (img/video tags).
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise credentials_exception
        user = db.query(models.User).filter(models.User.username == username).first()
    except jwt.PyJWTError:
        # Fallback to check if it's an API token
        token_hash = hash_api_token(token)
        import crud
        db_token = crud.get_api_token_by_hash(db, token_hash)
        if db_token and db_token.is_active and not _is_api_token_expired(db_token):
            user = db_token.created_by
        else:
            raise credentials_exception
    
    if user is None:
        raise credentials_exception
    return user

oauth2_scheme_optional = OAuth2PasswordBearer(tokenUrl="auth/login", auto_error=False)

async def get_current_user_mixed(
    token: Optional[str] = None, 
    token_header: Optional[str] = Depends(oauth2_scheme_optional),
    db: Session = Depends(database.get_db)
):
    """
    Accepts auth token from either ?token=... query param OR Authorization: Bearer header.
    Query param takes precedence.
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    
    # Resolve token
    effective_token = token or token_header
    if not effective_token:
        raise credentials_exception

    try:
        payload = jwt.decode(effective_token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise credentials_exception
    except jwt.PyJWTError:
        raise credentials_exception
    
    user = db.query(models.User).filter(models.User.username == username).first()
    if user is None:
        raise credentials_exception
    return user

# Backward compatibility function
async def get_user_from_token(token: str, db: Session):
    return await get_current_user_from_query(token, db)

# API Token Auth
import hashlib
from fastapi import Header

def hash_api_token(token: str) -> str:
    """Create SHA256 hash of the token"""
    return hashlib.sha256(token.encode()).hexdigest()

def _is_api_token_expired(token: models.ApiToken) -> bool:
    """Return True when an API token is past its expiry.

    ``expires_at`` is declared ``DateTime(timezone=True)`` but SQLite round-trips
    it as an offset-naive datetime, so normalise naive values to UTC before
    comparing against ``datetime.now(timezone.utc)``. This avoids a TypeError
    (and a 500) on SQLite deployments while staying correct on Postgres.
    """
    expires_at = token.expires_at
    if not expires_at:
        return False
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    return expires_at <= datetime.now(timezone.utc)


async def verify_api_token(
    x_api_key: Optional[str] = Header(None),
    db: Session = Depends(database.get_db)
) -> models.ApiToken:
    """Verify API token from X-API-Key header"""
    if not x_api_key:
        raise HTTPException(
            status_code=401,
            detail="API Key required"
        )
    
    token_hash = hash_api_token(x_api_key)
    token = crud.get_api_token_by_hash(db, token_hash)
    
    if not token or not token.is_active:
        raise HTTPException(
            status_code=401,
            detail="Invalid or inactive API Key"
        )
    
    # Check expiration
    if _is_api_token_expired(token):
        raise HTTPException(
            status_code=401,
            detail="API Key has expired"
        )
    
    # Update last_used_at
    crud.update_token_last_used(db, token.id)
    
    return token

async def verify_api_token_optional(
    x_api_key: Optional[str] = Header(None),
    db: Session = Depends(database.get_db)
) -> Optional[models.ApiToken]:
    """Verify API token if present, return None if not"""
    if not x_api_key:
        return None
    
    token_hash = hash_api_token(x_api_key)
    token = crud.get_api_token_by_hash(db, token_hash)
    
    if not token or not token.is_active:
        return None
        
    # Check expiration
    if _is_api_token_expired(token):
        return None

    # Update last_used_at
    crud.update_token_last_used(db, token.id)
    return token

async def get_current_user_optional(token: str = Depends(oauth2_scheme_optional), db: Session = Depends(database.get_db)) -> Optional[models.User]:
    if not token:
        return None
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            return None
    except jwt.PyJWTError:
        return None
    
    user = db.query(models.User).filter(models.User.username == username).first()
    return user

async def get_current_user_or_token(
    api_token: Optional[models.ApiToken] = Depends(verify_api_token_optional),
    jwt_user: Optional[models.User] = Depends(get_current_user_optional)
) -> tuple[models.User, bool]:
    """
    Authenticate using either API Token (X-API-Key) or JWT (Bearer).
    Returns (User, is_token) tuple.
    """
    if api_token:
        # Return the user who created the token and True flag
        return api_token.created_by, True
        
    if jwt_user:
        return jwt_user, False
        
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )

class CheckCameraAccess:
    def __init__(self, required_permission: str):
        self.required_permission = required_permission
        
    async def __call__(
        self,
        camera_id: int,
        current_user: models.User = Depends(get_current_user_mixed),
        db: Session = Depends(database.get_db)
    ) -> models.User:
        if current_user.role == "admin" or not current_user.restrict_camera_access:
            return current_user
            
        has_permission = False
        
        # 1. Direct camera access
        for acc in current_user.camera_accesses:
            if acc.camera_id == camera_id:
                if getattr(acc, f"can_{self.required_permission}", False):
                    has_permission = True
                    break
        
        # 2. Group camera access
        if not has_permission:
            from sqlalchemy import select

            # Efficiently query database instead of lazy-loading all group cameras into memory
            stmt = (
                select(1)
                .select_from(models.UserGroupAccess)
                .join(
                    models.CameraGroupAssociation,
                    models.UserGroupAccess.group_id == models.CameraGroupAssociation.group_id
                )
                .where(
                    models.UserGroupAccess.user_id == current_user.id,
                    getattr(models.UserGroupAccess, f"can_{self.required_permission}").is_(True),
                    models.CameraGroupAssociation.camera_id == camera_id
                )
                .limit(1)
            )

            if db.execute(stmt).scalar() is not None:
                has_permission = True
                        
        if not has_permission:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, 
                detail=f"Permission denied. Requires '{self.required_permission}' access to this camera."
            )
            
        return current_user

check_camera_view = CheckCameraAccess("view")
check_camera_replay = CheckCameraAccess("replay")
check_camera_control = CheckCameraAccess("control")
