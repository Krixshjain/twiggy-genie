"""Passwords, bearer tokens and user creation."""
import hashlib
import hmac
import secrets
import time

from sqlalchemy import select

from .db import Session, Token, User
from .rules import CITY_CENTRES, RuleError, clean_allergens, clean_city, clean_diet
from .schemas import Profile, Signup

TOKEN_TTL_SECONDS = 7 * 24 * 3600


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"{salt.hex()}:{key.hex()}"


def check_password(password: str, stored: str) -> bool:
    salt = bytes.fromhex(stored.split(":")[0])
    return hmac.compare_digest(hash_password(password, salt), stored)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue_token(s, user_id: str) -> str:
    token = "twg_" + secrets.token_urlsafe(32)
    s.add(Token(token_hash=token_hash(token), user_id=user_id, expires_at=time.time() + TOKEN_TTL_SECONDS))
    return token


def user_id_for(token: str) -> str | None:
    with Session() as s:
        row = s.get(Token, token_hash(token))
        return row.user_id if row and row.expires_at > time.time() else None


def apply_profile(user: User, p: Profile) -> None:
    user.name, user.budget = p.name, p.budget
    user.diet, user.allergens = clean_diet(p.diet), clean_allergens(p.allergens)
    user.city = clean_city(p.city)
    user.address = p.address or f"City centre, {user.city}"
    # Without exact coordinates we measure delivery from the city centre.
    exact = p.lat is not None and p.lng is not None
    user.lat, user.lng = (p.lat, p.lng) if exact else CITY_CENTRES[user.city]


def create_user(p: Profile) -> str:
    """Create a user and return a bearer token."""
    with Session.begin() as s:
        user = User(id="usr_" + secrets.token_hex(12))
        apply_profile(user, p)
        if isinstance(p, Signup):
            user.email = p.email.strip().lower()
            if s.scalar(select(User.id).where(User.email == user.email)):
                raise RuleError("EMAIL_TAKEN", "An account with this email already exists.")
            user.password_hash = hash_password(p.password)
        s.add(user)
        s.flush()
        return issue_token(s, user.id)


def login(email: str, password: str) -> str:
    with Session.begin() as s:
        user = s.scalar(select(User).where(User.email == email.strip().lower()))
        if not user or not check_password(password, user.password_hash):
            raise RuleError("BAD_LOGIN", "Wrong email or password.")
        return issue_token(s, user.id)
