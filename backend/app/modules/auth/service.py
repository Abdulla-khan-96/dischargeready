import base64
from dataclasses import dataclass
import hashlib
import hmac
import json
import secrets
import time

from app.models.entities import User

ALL_ROLES: tuple[str, ...] = ("desk_executive", "supervisor", "staff", "admin")


@dataclass(frozen=True)
class TokenPayload:
    sub: str
    hospital_id: str
    role: str
    email: str
    exp: int


def hash_password(password: str) -> str:
    """Hash a password with stdlib scrypt and a random 16-byte salt."""
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=2**14,
        r=8,
        p=1,
        dklen=32,
    )
    return f"scrypt${salt.hex()}${derived.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Constant-time verification against a scrypt-encoded password hash."""
    parts = stored_hash.split("$")
    if len(parts) != 3 or parts[0] != "scrypt":
        return False
    try:
        salt = bytes.fromhex(parts[1])
        expected = bytes.fromhex(parts[2])
    except ValueError:
        return False
    actual = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=2**14,
        r=8,
        p=1,
        dklen=len(expected),
    )
    return hmac.compare_digest(actual, expected)


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode((encoded + padding).encode("ascii"))


def create_access_token(user: User, *, secret: str, ttl_seconds: int) -> str:
    """Issue an HMAC-SHA256 signed bearer token scoped to the user's hospital and role."""
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": user.id,
        "hospital_id": user.hospital_id,
        "role": user.role,
        "email": user.email,
        "exp": int(time.time()) + ttl_seconds,
    }
    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64url_encode(sig)}"


def decode_access_token(token: str, *, secret: str) -> TokenPayload:
    """Verify signature and expiration of a signed bearer token."""
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("Invalid token format")
    header_b64, payload_b64, sig_b64 = parts
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    try:
        actual_sig = _b64url_decode(sig_b64)
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception as exc:
        raise ValueError("Malformed token payload") from exc

    if not hmac.compare_digest(actual_sig, expected_sig):
        raise ValueError("Invalid token signature")

    exp = int(payload.get("exp", 0))
    if exp <= int(time.time()):
        raise ValueError("Token has expired")

    return TokenPayload(
        sub=str(payload["sub"]),
        hospital_id=str(payload["hospital_id"]),
        role=str(payload["role"]),
        email=str(payload["email"]),
        exp=exp,
    )
