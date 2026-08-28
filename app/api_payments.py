"""Manual paywall: editable instructions, student submissions, maker approval."""
import config
from app import db, uploads
from app.auth import HttpError, require, assert_edit_quiz, MAKERS, STAFF
from app import api_leaderboards


def _settings_for(quiz):
    """Quiz-specific instructions, else the owner's account default, else a placeholder."""
    row = db.q1("SELECT * FROM payment_settings WHERE owner_id=? AND quiz_id=?",
                (quiz["owner_id"], quiz["id"]))
    if not row or not (row["instructions"] or "").strip():
        row = db.q1("SELECT * FROM payment_settings WHERE owner_id=? AND quiz_id IS NULL",
                    (quiz["owner_id"],)) or row
    if not row:
        return {"instructions": "", "qr_path": None, "scope": "none"}
    return {"instructions": row["instructions"], "qr_path": row["qr_path"],
            "scope": "quiz" if row["quiz_id"] else "account"}


def get_settings(ctx):
    """?quiz_id= for a quiz's own block, omitted for the account default."""
    user = require(ctx.user)
    qid = ctx.query.get("quiz_id")
    if qid:
        quiz = db.q1("SELECT * FROM quizzes WHERE id=?", (int(qid),))
        if not quiz:
            raise HttpError(404, "Quiz not found.")
        assert_edit_quiz(user, quiz)
        row = db.q1("SELECT * FROM payment_settings WHERE owner_id=? AND quiz_id=?",
                    (quiz["owner_id"], quiz["id"]))
    else:
        row = db.q1("SELECT * FROM payment_settings WHERE owner_id=? AND quiz_id IS NULL",
                    (user["id"],))
    return {"settings": {"instructions": row["instructions"] if row else "",
                         "qr_path": row["qr_path"] if row else None}}


def save_settings(ctx):
    user = require(ctx.user)
    if user["role"] not in MAKERS:
        raise HttpError(403, "Only quiz makers can set payment instructions.")
    b = ctx.body
    qid = b.get("quiz_id")
    owner_id = user["id"]
    if qid:
        quiz = db.q1("SELECT * FROM quizzes WHERE id=?", (int(qid),))
        if not quiz:
            raise HttpError(404, "Quiz not found.")
        assert_edit_quiz(user, quiz)
        owner_id = quiz["owner_id"]
    qr = uploads.save_data_url(b.get("qr_path"))
    prev = db.q1("""SELECT * FROM payment_settings WHERE owner_id=? AND
                    (quiz_id=? OR (quiz_id IS NULL AND ? IS NULL))""",
                 (owner_id, qid, qid))
    if prev and prev["qr_path"] and prev["qr_path"] != qr:
        uploads.delete(prev["qr_path"])
    db.ex("""INSERT INTO payment_settings(owner_id,quiz_id,instructions,qr_path,updated_at)
             VALUES(?,?,?,?,?)
             ON CONFLICT(owner_id,quiz_id)
             DO UPDATE SET instructions=excluded.instructions, qr_path=excluded.qr_path,
                           updated_at=excluded.updated_at""",
          (owner_id, int(qid) if qid else None, b.get("instructions") or "", qr, db.now()))
    return {"ok": True}


def checkout_info(ctx, qid):
    """What a student sees when they tap the lock."""
    user = require(ctx.user)
    quiz = db.q1("SELECT * FROM quizzes WHERE id=?", (int(qid),))
    if not quiz:
        raise HttpError(404, "Quiz not found.")
    last = db.q1("""SELECT * FROM payment_requests WHERE quiz_id=? AND user_id=?
                    ORDER BY id DESC LIMIT 1""", (quiz["id"], user["id"]))
    return {"quiz": {"id": quiz["id"], "title": quiz["title"], "price": quiz["price"],
                     "currency": quiz["currency"]},
            "settings": _settings_for(quiz),
            "request": dict(last) if last else None}


def submit_request(ctx, qid):
    user = require(ctx.user)
    quiz = db.q1("SELECT * FROM quizzes WHERE id=?", (int(qid),))
    if not quiz:
        raise HttpError(404, "Quiz not found.")
    if quiz["access"] != "paid":
        raise HttpError(400, "This quiz is free.")
    open_req = db.q1("""SELECT 1 FROM payment_requests WHERE quiz_id=? AND user_id=?
                        AND status='pending'""", (quiz["id"], user["id"]))
    if open_req:
        raise HttpError(409, "You already have a payment awaiting review for this quiz.")
    ref = (ctx.body.get("reference_no") or "").strip()
    if len(ref) < 3:
        raise HttpError(400, "Please enter the reference number from your payment.")
    receipt = uploads.save_data_url(ctx.body.get("receipt_path"))
    db.ex("""INSERT INTO payment_requests(quiz_id,user_id,reference_no,amount,receipt_path,
             note,created_at) VALUES(?,?,?,?,?,?,?)""",
          (quiz["id"], user["id"], ref, ctx.body.get("amount") or quiz["price"], receipt,
           ctx.body.get("note") or "", db.now()))
    if quiz["owner_id"]:
        db.notify(quiz["owner_id"],
                  f"{user['display_name']} submitted a payment for “{quiz['title']}”.",
                  "#/payments")
    return {"ok": True}


def list_requests(ctx):
    user = require(ctx.user)
    if user["role"] not in MAKERS:
        raise HttpError(403, "Only quiz makers review payments.")
    scope = "" if user["role"] in ("superuser",) else " AND q.owner_id = :uid"
    status = ctx.query.get("status") or "pending"
    rows = db.q(f"""SELECT p.*, q.title AS quiz_title, q.price, q.currency,
                           u.display_name, u.email, u.grade_level
                    FROM payment_requests p
                    JOIN quizzes q ON q.id = p.quiz_id
                    JOIN users u ON u.id = p.user_id
                    WHERE p.status = :status{scope}
                    ORDER BY p.id DESC LIMIT 200""",
                {"uid": user["id"], "status": status})
    return {"requests": [dict(r) for r in rows]}


def review_request(ctx, rid):
    user = require(ctx.user)
    if user["role"] not in MAKERS:
        raise HttpError(403, "Only quiz makers review payments.")
    req = db.q1("SELECT * FROM payment_requests WHERE id=?", (int(rid),))
    if not req:
        raise HttpError(404, "Request not found.")
    quiz = db.q1("SELECT * FROM quizzes WHERE id=?", (req["quiz_id"],))
    assert_edit_quiz(user, quiz)
    action = ctx.body.get("action")
    if action == "approve":
        db.ex("""INSERT INTO access_grants(quiz_id,user_id,granted_by,granted_at)
                 VALUES(?,?,?,?)
                 ON CONFLICT(quiz_id,user_id)
                 DO UPDATE SET revoked=0, granted_at=excluded.granted_at""",
              (req["quiz_id"], req["user_id"], user["id"], db.now()))
        db.ex("UPDATE payment_requests SET status='approved',reviewed_by=?,reviewed_at=? WHERE id=?",
              (user["id"], db.now(), req["id"]))
        db.notify(req["user_id"], f"Your payment for “{quiz['title']}” was approved. "
                                  f"You can take the quiz now.", f"#/quiz/{quiz['id']}")
    elif action == "reject":
        reason = (ctx.body.get("reason") or "").strip() or "No reason given."
        db.ex("""UPDATE payment_requests SET status='rejected',reject_reason=?,
                 reviewed_by=?,reviewed_at=? WHERE id=?""",
              (reason, user["id"], db.now(), req["id"]))
        db.notify(req["user_id"],
                  f"Your payment for “{quiz['title']}” was not accepted: {reason}", "#/quizzes")
    else:
        raise HttpError(400, "Unknown action.")
    db.audit(user["id"], "payment." + action, f"request {req['id']}")
    api_leaderboards.invalidate()
    return {"ok": True}


def revoke_access(ctx):
    user = require(ctx.user)
    quiz = db.q1("SELECT * FROM quizzes WHERE id=?", (int(ctx.body.get("quiz_id")),))
    if not quiz:
        raise HttpError(404, "Quiz not found.")
    assert_edit_quiz(user, quiz)
    db.ex("UPDATE access_grants SET revoked=1 WHERE quiz_id=? AND user_id=?",
          (quiz["id"], int(ctx.body.get("user_id"))))
    return {"ok": True}
