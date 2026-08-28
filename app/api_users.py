"""Setup, sign-up, login, profile and user administration."""
import re, secrets
import config
from app import db, auth
from app import api_settings
from app.auth import HttpError, require, require_role, public_user, STAFF

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _check_email(email, exclude_id=None):
    email = (email or "").strip()
    if not EMAIL_RE.match(email):
        raise HttpError(400, "That email address does not look valid.")
    row = db.q1("SELECT id FROM users WHERE email=? COLLATE NOCASE", (email,))
    if row and row["id"] != exclude_id:
        raise HttpError(409, "An account with that email already exists.")
    return email


def _check_password(pw):
    if not pw or len(pw) < config.MIN_PASSWORD_LENGTH:
        raise HttpError(400, f"Password must be at least {config.MIN_PASSWORD_LENGTH} characters.")
    return pw


def _check_age(value):
    """Age is always optional. Blank clears it."""
    if value in (None, "", "null"):
        return None
    try:
        age = int(value)
    except (TypeError, ValueError):
        raise HttpError(400, "Age must be a whole number.")
    if not (config.MIN_AGE <= age <= config.MAX_AGE):
        raise HttpError(400, f"Age must be between {config.MIN_AGE} and {config.MAX_AGE}.")
    return age


def _check_grade(role, grade):
    if role != "student":
        return None
    if grade not in config.GRADE_LEVELS:
        raise HttpError(400, "Please choose a grade level.")
    return grade


def _create_user(name, email, password, role, grade, display_name=None, active=1, age=None):
    pw_hash, salt = auth.hash_password(password)
    cur = db.ex("""INSERT INTO users(name,display_name,email,pw_hash,pw_salt,role,grade_level,
                                     is_active,age,created_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (name, (display_name or name).strip(), email, pw_hash, salt, role, grade,
                 active, age, db.now()))
    return cur.lastrowid


# ---------------- public ----------------

def bootstrap(ctx):
    out = {
        "needs_setup": not db.has_superuser(),
        "grade_levels": config.GRADE_LEVELS,
        "currency": config.DEFAULT_CURRENCY,
        "min_quizzes": config.LEADERBOARD_MIN_QUIZZES,
        "age_range": [config.MIN_AGE, config.MAX_AGE],
        # Shown on the sign-in screen after repeated failures, so it must be readable
        # without a session. Nothing else here is sensitive.
        "support_email": db.setting("support_email"),
        "support_note": db.setting("support_note"),
        "user": public_user(ctx.user) if ctx.user else None,
        "csrf": ctx.user["csrf"] if ctx.user else None,
    }
    if ctx.user and ctx.user["role"] == "maker":
        out["quota"] = api_settings.quota_state(ctx.user)
    return out


def setup(ctx):
    if db.has_superuser():
        raise HttpError(403, "Setup has already been completed.")
    b = ctx.body
    name = (b.get("name") or "").strip()
    if not name:
        raise HttpError(400, "Please enter your name.")
    email = _check_email(b.get("email"))
    pw = _check_password(b.get("password"))
    uid = _create_user(name, email, pw, "superuser", None)
    db.audit(uid, "setup", "superuser created")
    sid, csrf = auth.create_session(uid)
    ctx.login(sid, csrf)
    return {"ok": True, "user": public_user(db.q1("SELECT * FROM users WHERE id=?", (uid,)))}


def signup(ctx):
    ip_key = "signup:" + ctx.ip
    if auth.over_limit(ip_key, config.SIGNUP_MAX_PER_IP, config.SIGNUP_WINDOW_SECONDS):
        wait = auth.minutes(auth.retry_after(ip_key))
        raise HttpError(429, f"A lot of accounts have been created from this network "
                             f"recently. Try again in about {wait} minute(s), or ask an "
                             f"administrator to create your account.")
    auth.record_failure(ip_key, config.SIGNUP_WINDOW_SECONDS)
    b = ctx.body
    role = b.get("role")
    if role not in ("student", "maker"):
        raise HttpError(400, "Choose Student or Quiz Maker.")
    name = (b.get("name") or "").strip()
    if len(name) < 2:
        raise HttpError(400, "Please enter your full name.")
    email = _check_email(b.get("email"))
    pw = _check_password(b.get("password"))
    if pw != b.get("confirm"):
        raise HttpError(400, "The two passwords do not match.")
    grade = _check_grade(role, b.get("grade_level"))
    uid = _create_user(name, email, pw, role, grade, b.get("display_name"),
                       age=_check_age(b.get("age")))
    db.audit(uid, "signup", role)
    sid, csrf = auth.create_session(uid)
    ctx.login(sid, csrf)
    return {"ok": True, "user": public_user(db.q1("SELECT * FROM users WHERE id=?", (uid,)))}


def login(ctx):
    email = (ctx.body.get("email") or "").strip()
    ip_key = "login-ip:" + ctx.ip
    account_key = "login-user:" + email.lower()

    # One account being locked must never stop anyone else signing in, so the
    # account check comes first and the address check is a loose backstop.
    if email and auth.over_limit(account_key, config.LOGIN_MAX_FAILURES_PER_ACCOUNT,
                                 config.LOGIN_ACCOUNT_WINDOW_SECONDS):
        wait = auth.minutes(auth.retry_after(account_key))
        raise HttpError(429, f"Too many failed sign-ins for this account. Try again in about "
                             f"{wait} minute(s), or ask your teacher or administrator to reset "
                             f"your password.")
    if auth.over_limit(ip_key, config.LOGIN_MAX_FAILURES_PER_IP, config.LOGIN_IP_WINDOW_SECONDS):
        wait = auth.minutes(auth.retry_after(ip_key))
        raise HttpError(429, f"Too many failed sign-ins from this network. Try again in about "
                             f"{wait} minute(s).")

    row = db.q1("SELECT * FROM users WHERE email=? COLLATE NOCASE", (email,))
    if not row or not auth.verify_password(ctx.body.get("password") or "",
                                           row["pw_hash"], row["pw_salt"]):
        # Only failures are counted, so a busy morning of successful sign-ins
        # never uses anybody's allowance.
        if email:
            auth.record_failure(account_key, config.LOGIN_ACCOUNT_WINDOW_SECONDS)
        auth.record_failure(ip_key, config.LOGIN_IP_WINDOW_SECONDS)
        raise HttpError(401, "Email or password is incorrect.")
    if not row["is_active"]:
        raise HttpError(403, "This account has been deactivated. Contact an administrator.")

    auth.clear_failures(account_key)      # only this account; others keep their protection
    sid, csrf = auth.create_session(row["id"])
    ctx.login(sid, csrf)
    return {"ok": True, "user": public_user(row)}


def logout(ctx):
    auth.destroy_session(ctx.sid)
    ctx.logout()
    return {"ok": True}


# ---------------- profile ----------------

def me(ctx):
    require(ctx.user)
    return {"user": public_user(ctx.user)}


def update_me(ctx):
    u = require(ctx.user)
    b = ctx.body
    fields, args = [], []
    if "display_name" in b:
        dn = (b["display_name"] or "").strip()
        if len(dn) < 2:
            raise HttpError(400, "Display name is too short.")
        fields.append("display_name=?"); args.append(dn)
    if "show_on_leaderboard" in b:
        fields.append("show_on_leaderboard=?"); args.append(1 if b["show_on_leaderboard"] else 0)
    if "grade_level" in b and u["role"] == "student":
        fields.append("grade_level=?"); args.append(_check_grade("student", b["grade_level"]))
    if "age" in b:
        fields.append("age=?"); args.append(_check_age(b["age"]))
    if b.get("new_password"):
        if not auth.verify_password(b.get("current_password") or "", u["pw_hash"], u["pw_salt"]):
            raise HttpError(403, "Your current password is incorrect.")
        h, s = auth.hash_password(_check_password(b["new_password"]))
        fields += ["pw_hash=?", "pw_salt=?", "must_change_pw=0"]; args += [h, s]
    if fields:
        args.append(u["id"])
        db.ex(f"UPDATE users SET {','.join(fields)} WHERE id=?", args)
    return {"user": public_user(db.q1("SELECT * FROM users WHERE id=?", (u["id"],)))}


# ---------------- administration ----------------

def list_users(ctx):
    require_role(ctx.user, STAFF)
    where, args = ["1=1"], []
    if ctx.query.get("q"):
        where.append("(name LIKE ? OR email LIKE ? OR display_name LIKE ?)")
        term = f"%{ctx.query['q']}%"; args += [term, term, term]
    if ctx.query.get("role"):
        where.append("role=?"); args.append(ctx.query["role"])
    if ctx.query.get("grade"):
        where.append("grade_level=?"); args.append(ctx.query["grade"])
    if ctx.query.get("status") in ("active", "inactive"):
        where.append("is_active=?"); args.append(1 if ctx.query["status"] == "active" else 0)
    page = max(1, int(ctx.query.get("page", 1)))
    per = 20
    total = db.q1(f"SELECT COUNT(*) c FROM users WHERE {' AND '.join(where)}", args)["c"]
    rows = db.q(f"""SELECT * FROM users WHERE {' AND '.join(where)}
                    ORDER BY role, name LIMIT ? OFFSET ?""", args + [per, (page - 1) * per])
    return {"users": [public_user(r) for r in rows], "total": total, "page": page, "per": per}


def create_user(ctx):
    actor = require_role(ctx.user, STAFF)
    b = ctx.body
    role = b.get("role")
    if role not in ("superuser", "admin", "maker", "student"):
        raise HttpError(400, "Unknown role.")
    if role in ("superuser", "admin") and actor["role"] != "superuser":
        raise HttpError(403, "Only the superuser can create admins.")
    name = (b.get("name") or "").strip()
    if len(name) < 2:
        raise HttpError(400, "Please enter a name.")
    email = _check_email(b.get("email"))
    pw = _check_password(b.get("password"))
    uid = _create_user(name, email, pw, role, _check_grade(role, b.get("grade_level")),
                       b.get("display_name"), age=_check_age(b.get("age")))
    db.audit(actor["id"], "user.create", f"{email} as {role}")
    return {"user": public_user(db.q1("SELECT * FROM users WHERE id=?", (uid,)))}


def update_user(ctx, uid):
    actor = require_role(ctx.user, STAFF)
    uid = int(uid)
    target = db.q1("SELECT * FROM users WHERE id=?", (uid,))
    if not target:
        raise HttpError(404, "User not found.")
    b = ctx.body
    fields, args = [], []
    if "name" in b:
        fields.append("name=?"); args.append((b["name"] or "").strip())
    if "display_name" in b:
        fields.append("display_name=?"); args.append((b["display_name"] or "").strip())
    if "email" in b:
        fields.append("email=?"); args.append(_check_email(b["email"], exclude_id=uid))
    if "grade_level" in b:
        role = b.get("role", target["role"])
        fields.append("grade_level=?"); args.append(_check_grade(role, b["grade_level"]))
    if "age" in b:
        fields.append("age=?"); args.append(_check_age(b["age"]))
    if "is_active" in b:
        if not b["is_active"] and target["id"] == actor["id"]:
            raise HttpError(400, "You cannot deactivate your own account.")
        fields.append("is_active=?"); args.append(1 if b["is_active"] else 0)
    if "quiz_limit" in b:
        v = b["quiz_limit"]
        if v in (None, ""):
            fields.append("quiz_limit=NULL")          # fall back to the platform default
        else:
            try:
                v = max(0, int(v))
            except (TypeError, ValueError):
                raise HttpError(400, "The quiz limit must be a whole number.")
            fields.append("quiz_limit=?"); args.append(v)
        db.audit(actor["id"], "user.quiz_limit", f"{target['email']} -> {b['quiz_limit']}")
    if "role" in b and b["role"] != target["role"]:
        if actor["role"] != "superuser":
            raise HttpError(403, "Only the superuser can change roles.")
        if b["role"] not in ("superuser", "admin", "maker", "student"):
            raise HttpError(400, "Unknown role.")
        if target["role"] == "superuser" and b["role"] != "superuser":
            others = db.q1("SELECT COUNT(*) c FROM users WHERE role='superuser' AND id<>?",
                           (uid,))["c"]
            if others == 0:
                raise HttpError(400, "You are the last superuser. Promote someone else first.")
        fields.append("role=?"); args.append(b["role"])
        if b["role"] != "student":
            fields.append("grade_level=NULL")
        db.audit(actor["id"], "user.role", f"{target['email']}: {target['role']} -> {b['role']}")
    if fields:
        args.append(uid)
        db.ex(f"UPDATE users SET {','.join(fields)} WHERE id=?", args)
    return {"user": public_user(db.q1("SELECT * FROM users WHERE id=?", (uid,)))}


def reset_password(ctx, uid):
    actor = require_role(ctx.user, STAFF)
    uid = int(uid)
    target = db.q1("SELECT * FROM users WHERE id=?", (uid,))
    if not target:
        raise HttpError(404, "User not found.")
    if target["role"] == "superuser" and actor["role"] != "superuser":
        raise HttpError(403, "Only the superuser can reset a superuser password.")
    temp = secrets.token_urlsafe(9)
    h, s = auth.hash_password(temp)
    db.ex("UPDATE users SET pw_hash=?,pw_salt=?,must_change_pw=1 WHERE id=?", (h, s, uid))
    db.ex("DELETE FROM sessions WHERE user_id=?", (uid,))
    auth.clear_failures("login-user:" + (target["email"] or "").lower())
    db.audit(actor["id"], "user.reset_pw", target["email"])
    return {"temp_password": temp}


def delete_user(ctx, uid):
    actor = require_role(ctx.user, STAFF)
    uid = int(uid)
    target = db.q1("SELECT * FROM users WHERE id=?", (uid,))
    if not target:
        raise HttpError(404, "User not found.")
    if target["id"] == actor["id"]:
        raise HttpError(400, "You cannot delete your own account.")
    if target["role"] == "superuser":
        others = db.q1("SELECT COUNT(*) c FROM users WHERE role='superuser' AND id<>?", (uid,))["c"]
        if others == 0:
            raise HttpError(400, "You cannot delete the last superuser.")
        if actor["role"] != "superuser":
            raise HttpError(403, "Only the superuser can delete a superuser.")
    # quizzes move to the deleting admin; attempts survive but are anonymised
    db.ex("UPDATE quizzes SET owner_id=? WHERE owner_id=?", (actor["id"], uid))
    db.ex("UPDATE attempts SET user_id=NULL WHERE user_id=?", (uid,))
    db.ex("DELETE FROM users WHERE id=?", (uid,))
    db.audit(actor["id"], "user.delete", target["email"])
    return {"ok": True}


def notifications(ctx):
    u = require(ctx.user)
    rows = db.q("""SELECT * FROM notifications WHERE user_id=?
                   ORDER BY id DESC LIMIT 30""", (u["id"],))
    return {"notifications": [dict(r) for r in rows],
            "unread": sum(0 if r["is_read"] else 1 for r in rows)}


def read_notifications(ctx):
    u = require(ctx.user)
    db.ex("UPDATE notifications SET is_read=1 WHERE user_id=?", (u["id"],))
    return {"ok": True}
