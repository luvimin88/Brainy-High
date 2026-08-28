"""Passwords, sessions, CSRF, rate limiting, permission helpers."""
import hashlib, hmac, os, secrets, time, threading
import config
from app import db

ITERATIONS = 200_000
COOKIE = "qsid"
CSRF_COOKIE = "qcsrf"


class HttpError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


# ---------------- passwords ----------------

def hash_password(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), ITERATIONS)
    return dk.hex(), salt


def verify_password(pw, pw_hash, salt):
    calc, _ = hash_password(pw, salt)
    return hmac.compare_digest(calc, pw_hash)


# ---------------- sessions ----------------

def create_session(user_id):
    sid = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(24)
    db.ex("INSERT INTO sessions(id,user_id,csrf,created_at,expires_at) VALUES(?,?,?,?,?)",
          (sid, user_id, csrf, db.now(), time.time() + config.SESSION_DAYS * 86400))
    db.ex("UPDATE users SET last_login_at=? WHERE id=?", (db.now(), user_id))
    return sid, csrf


def session_user(sid):
    if not sid:
        return None
    row = db.q1("""SELECT s.csrf, s.expires_at, u.* FROM sessions s
                   JOIN users u ON u.id = s.user_id WHERE s.id=?""", (sid,))
    if not row:
        return None
    if row["expires_at"] < time.time():
        db.ex("DELETE FROM sessions WHERE id=?", (sid,))
        return None
    if not row["is_active"]:
        return None
    # sliding expiry, refreshed at most once an hour
    if row["expires_at"] - time.time() < (config.SESSION_DAYS - 1) * 86400:
        db.ex("UPDATE sessions SET expires_at=? WHERE id=?",
              (time.time() + config.SESSION_DAYS * 86400, sid))
    return row


def destroy_session(sid):
    if sid:
        db.ex("DELETE FROM sessions WHERE id=?", (sid,))


def purge_expired():
    db.ex("DELETE FROM sessions WHERE expires_at < ?", (time.time(),))


# ---------------- throttling ----------------
#
# Two separate buckets. The per-account one is the real protection and never affects
# anybody else. The per-IP one is a backstop against a single machine hammering the
# form, deliberately loose because a school, a computer lab or a Cloudflare tunnel
# puts hundreds of legitimate people behind one address.

_hits = {}
_hits_lock = threading.Lock()


def _live(bucket, window, now):
    return [t for t in bucket if now - t < window]


def _prune(now):
    if len(_hits) <= 5000:
        return
    for k, (bucket, window) in list(_hits.items()):
        if not _live(bucket, window, now):
            _hits.pop(k, None)


def retry_after(key):
    """Seconds until this key's oldest recorded failure ages out, or 0."""
    now = time.time()
    with _hits_lock:
        entry = _hits.get(key)
        if not entry:
            return 0
        bucket, window = entry
        live = _live(bucket, window, now)
        return int(window - (now - live[0])) + 1 if live else 0


def over_limit(key, max_hits, window):
    now = time.time()
    with _hits_lock:
        bucket, _ = _hits.get(key, ([], window))
        return len(_live(bucket, window, now)) >= max_hits


def record_failure(key, window):
    now = time.time()
    with _hits_lock:
        bucket, _ = _hits.get(key, ([], window))
        bucket = _live(bucket, window, now)
        bucket.append(now)
        _hits[key] = (bucket, window)
        _prune(now)


def clear_failures(key):
    with _hits_lock:
        _hits.pop(key, None)


def minutes(seconds):
    return max(1, round(seconds / 60))


# ---------------- permissions ----------------

STAFF = ("superuser", "admin")
MAKERS = ("superuser", "admin", "maker")


def require(user):
    if not user:
        raise HttpError(401, "Please sign in.")
    return user


def require_role(user, roles):
    require(user)
    if user["role"] not in roles:
        raise HttpError(403, "You do not have permission to do that.")
    return user


def can_edit_quiz(user, quiz):
    require(user)
    if user["role"] == "superuser":
        return True
    if quiz["owner_id"] == user["id"] and user["role"] in MAKERS:
        return True
    if user["role"] == "admin" and quiz["owner_id"] == user["id"]:
        return True
    return False


def assert_edit_quiz(user, quiz):
    if not can_edit_quiz(user, quiz):
        raise HttpError(403, "This quiz belongs to someone else.")


def can_view_quiz(user, quiz):
    """Read-only oversight: staff may inspect any quiz's results and screen logs,
    even though only the owner (and the superuser) may change it."""
    require(user)
    return user["role"] in STAFF or can_edit_quiz(user, quiz)


def assert_view_quiz(user, quiz):
    if not can_view_quiz(user, quiz):
        raise HttpError(403, "You do not have access to that quiz.")


def public_user(row):
    return {
        "id": row["id"], "name": row["name"], "display_name": row["display_name"],
        "email": row["email"], "role": row["role"], "grade_level": row["grade_level"],
        "is_active": bool(row["is_active"]),
        "show_on_leaderboard": bool(row["show_on_leaderboard"]),
        "must_change_pw": bool(row["must_change_pw"]),
        "quiz_limit": row["quiz_limit"] if "quiz_limit" in row.keys() else None,
        # Only ever returned for the person themselves or to admin/superuser -
        # every caller of this helper is one of those two cases.
        "age": row["age"] if "age" in row.keys() else None,
        "created_at": row["created_at"], "last_login_at": row["last_login_at"],
    }
