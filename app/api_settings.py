"""Platform settings, the Quiz Maker quota, and quota upgrade requests."""
import config
from app import db, uploads
from app.auth import HttpError, require, require_role, STAFF, MAKERS

EDITABLE = ("maker_quiz_limit", "slot_pack_size", "slot_pack_price",
            "quota_instructions", "support_email", "support_note",
            "max_attempts_per_quiz")


def platform_max_attempts():
    """Ceiling on attempts at any one quiz. 0 = no platform ceiling."""
    return db.setting_int("max_attempts_per_quiz", config.DEFAULT_MAX_ATTEMPTS_PER_QUIZ)


def effective_attempts(quiz):
    """How many times a student may actually take this quiz.

    0 means unlimited on either side, so the tighter of the two rules wins and a
    quiz maker can be stricter than the platform but never more permissive.
    """
    cap = platform_max_attempts()
    own = quiz["attempts_allowed"] or 0
    if cap == 0:
        return own
    if own == 0:
        return cap
    return min(own, cap)


def default_limit():
    return db.setting_int("maker_quiz_limit", config.DEFAULT_MAKER_QUIZ_LIMIT)


def effective_limit(user):
    """Per-user override wins; otherwise the platform default. 0 means unlimited.

    Only Quiz Makers are capped - admins and the superuser are not.
    """
    if user["role"] != "maker":
        return 0
    own = user["quiz_limit"] if "quiz_limit" in user.keys() else None
    return default_limit() if own is None else int(own)


def quiz_count(user_id):
    return db.q1("SELECT COUNT(*) c FROM quizzes WHERE owner_id=?", (user_id,))["c"]


def quota_state(user):
    limit = effective_limit(user)
    used = quiz_count(user["id"])
    # The most recent request whatever its state, so a maker can read the reason
    # their last attempt was rejected rather than seeing nothing at all.
    last = db.q1("SELECT * FROM quota_requests WHERE user_id=? ORDER BY id DESC LIMIT 1",
                 (user["id"],))
    return {
        "limit": limit,                       # 0 = unlimited
        "used": used,
        "remaining": None if limit == 0 else max(0, limit - used),
        "at_limit": limit > 0 and used >= limit,
        "pack_size": db.setting_int("slot_pack_size", config.DEFAULT_SLOT_PACK_SIZE),
        "pack_price": db.setting_int("slot_pack_price", config.DEFAULT_SLOT_PACK_PRICE),
        "currency": config.DEFAULT_CURRENCY,
        "instructions": db.setting("quota_instructions"),
        "qr_path": db.setting("quota_qr_path") or None,
        "last_request": dict(last) if last else None,
        "has_pending": bool(last and last["status"] == "pending"),
    }


def assert_can_create(user):
    """Raises 402 when a Quiz Maker has used up their allowance."""
    if user["role"] != "maker":
        return
    limit = effective_limit(user)
    if limit and quiz_count(user["id"]) >= limit:
        raise HttpError(402, f"You have used all {limit} of your quiz slots. "
                             f"Delete a quiz to free one, or request more slots.")


# ---------------- settings ----------------

def get_settings(ctx):
    require_role(ctx.user, STAFF)
    out = {k: db.setting(k) for k in EDITABLE}
    out["qr_path"] = db.setting("quota_qr_path") or None
    return {"settings": out}


def save_settings(ctx):
    actor = require_role(ctx.user, STAFF)
    b = ctx.body
    for key in EDITABLE:
        if key in b:
            value = b[key]
            if key in ("maker_quiz_limit", "slot_pack_size", "slot_pack_price",
                       "max_attempts_per_quiz"):
                try:
                    value = max(0, int(float(value or 0)))
                except (TypeError, ValueError):
                    raise HttpError(400, "Limits and prices must be numbers.")
                if key == "slot_pack_size" and value == 0:
                    raise HttpError(400, "A slot pack must contain at least one quiz.")
            if key == "support_email" and value and "@" not in str(value):
                raise HttpError(400, "That support email address does not look valid.")
            db.set_setting(key, value)
    if "qr_path" in b:
        old = db.setting("quota_qr_path")
        new = uploads.save_data_url(b["qr_path"]) if b["qr_path"] else ""
        if old and old != new:
            uploads.delete(old)
        db.set_setting("quota_qr_path", new or "")
    db.audit(actor["id"], "settings.update", ", ".join(k for k in b if k in EDITABLE))
    return get_settings(ctx)


# ---------------- a maker's own quota ----------------

def my_quota(ctx):
    user = require(ctx.user)
    if user["role"] not in MAKERS:
        raise HttpError(403, "Only quiz makers have a quiz allowance.")
    return quota_state(user)


def submit_quota_request(ctx):
    user = require(ctx.user)
    if user["role"] != "maker":
        raise HttpError(400, "Your account has no quiz limit.")
    if db.q1("SELECT 1 FROM quota_requests WHERE user_id=? AND status='pending'", (user["id"],)):
        raise HttpError(409, "You already have a request awaiting review.")
    ref = (ctx.body.get("reference_no") or "").strip()
    if len(ref) < 3:
        raise HttpError(400, "Please enter the reference number from your payment.")
    try:
        packs = max(1, min(20, int(ctx.body.get("packs") or 1)))
    except (TypeError, ValueError):
        packs = 1
    receipt = uploads.save_data_url(ctx.body.get("receipt_path"))
    price = db.setting_int("slot_pack_price", config.DEFAULT_SLOT_PACK_PRICE)
    db.ex("""INSERT INTO quota_requests(user_id,packs,reference_no,amount,receipt_path,note,
             created_at) VALUES(?,?,?,?,?,?,?)""",
          (user["id"], packs, ref, ctx.body.get("amount") or packs * price, receipt,
           ctx.body.get("note") or "", db.now()))
    for admin in db.q("SELECT id FROM users WHERE role IN ('superuser','admin') AND is_active=1"):
        db.notify(admin["id"], f"{user['display_name']} requested more quiz slots.", "#/quotas")
    return {"ok": True}


# ---------------- admin review ----------------

def list_quota_requests(ctx):
    require_role(ctx.user, STAFF)
    status = ctx.query.get("status") or "pending"
    rows = db.q("""SELECT r.*, u.display_name, u.name, u.email, u.quiz_limit,
                          (SELECT COUNT(*) FROM quizzes WHERE owner_id=u.id) AS quizzes_owned
                   FROM quota_requests r JOIN users u ON u.id = r.user_id
                   WHERE r.status=? ORDER BY r.id DESC LIMIT 200""", (status,))
    out = []
    for r in rows:
        d = dict(r)
        d["current_limit"] = default_limit() if r["quiz_limit"] is None else r["quiz_limit"]
        d["pack_size"] = db.setting_int("slot_pack_size", config.DEFAULT_SLOT_PACK_SIZE)
        out.append(d)
    return {"requests": out}


def review_quota_request(ctx, rid):
    actor = require_role(ctx.user, STAFF)
    req = db.q1("SELECT * FROM quota_requests WHERE id=?", (int(rid),))
    if not req:
        raise HttpError(404, "Request not found.")
    if req["status"] != "pending":
        raise HttpError(409, "That request has already been reviewed.")
    target = db.q1("SELECT * FROM users WHERE id=?", (req["user_id"],))
    action = ctx.body.get("action")

    if action == "approve":
        pack_size = db.setting_int("slot_pack_size", config.DEFAULT_SLOT_PACK_SIZE)
        slots = ctx.body.get("slots")
        slots = int(slots) if slots not in (None, "") else req["packs"] * pack_size
        current = default_limit() if target["quiz_limit"] is None else target["quiz_limit"]
        if current == 0:
            new_limit = 0                      # already unlimited, nothing to add
        else:
            new_limit = current + max(0, slots)
        db.ex("UPDATE users SET quiz_limit=? WHERE id=?", (new_limit, target["id"]))
        db.ex("""UPDATE quota_requests SET status='approved', slots_granted=?, reviewed_by=?,
                 reviewed_at=? WHERE id=?""", (slots, actor["id"], db.now(), req["id"]))
        db.notify(target["id"],
                  f"Your request was approved — you can now create up to {new_limit} quizzes.",
                  "#/manage")
    elif action == "reject":
        reason = (ctx.body.get("reason") or "").strip() or "No reason given."
        db.ex("""UPDATE quota_requests SET status='rejected', reject_reason=?, reviewed_by=?,
                 reviewed_at=? WHERE id=?""", (reason, actor["id"], db.now(), req["id"]))
        db.notify(target["id"], f"Your request for more quiz slots was not approved: {reason}",
                  "#/manage")
    else:
        raise HttpError(400, "Unknown action.")
    db.audit(actor["id"], "quota." + action, f"{target['email']} request {req['id']}")
    return {"ok": True}
