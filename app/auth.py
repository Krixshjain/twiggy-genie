"""Passwords, bearer tokens and user creation."""
import hashlib
import hmac
import secrets
import time

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from .db import Session, Token, User
from .rules import CITY_CENTRES, RuleError, clean_allergens, clean_city, clean_diet
from .schemas import Profile, Signup

TOKEN_TTL_SECONDS = 7 * 24 * 3600
MAX_FAILED_LOGINS = 10  # per email, in 15 minutes
failed_logins: dict[str, list[float]] = {}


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


def update_profile(user: User, p: Profile) -> None:
    """Change only the fields that were sent, so editing the budget can never drop an allergy."""
    sent = {k: getattr(p, k) for k in p.model_fields_set}
    now = {k: getattr(user, k) for k in ("name", "budget", "diet", "allergens", "city", "address", "lat", "lng")}
    if "city" in sent and clean_city(sent["city"]) != user.city:
        for old in ("address", "lat", "lng"):  # these belong to the old city
            now.pop(old)
    apply_profile(user, Profile(**{**now, **sent}))


def create_user(p: Profile) -> str:
    """Create a user and return a bearer token."""
    try:
        return _create_user(p)
    except IntegrityError:  # two sign-ups with the same email at the same moment
        raise RuleError("EMAIL_TAKEN", "An account with this email already exists.") from None


def _create_user(p: Profile) -> str:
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


def logout(token: str) -> None:
    with Session.begin() as s:
        s.execute(delete(Token).where(Token.token_hash == token_hash(token)))


def login(email: str, password: str) -> str:
    email = email.strip().lower()
    recent = [t for t in failed_logins.get(email, []) if t > time.time() - 900]
    if len(recent) >= MAX_FAILED_LOGINS:
        raise RuleError("TOO_MANY_ATTEMPTS", "Too many failed logins. Try again in 15 minutes.")
    with Session.begin() as s:
        user = s.scalar(select(User).where(User.email == email))
        if not user or not check_password(password, user.password_hash):
            failed_logins[email] = recent + [time.time()]
            raise RuleError("BAD_LOGIN", "Wrong email or password.")
        failed_logins.pop(email, None)
        return issue_token(s, user.id)
