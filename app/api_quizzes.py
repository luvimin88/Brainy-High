"""Quiz catalogue and the quiz editor's read/write endpoints."""
import json
import config
from app import db, uploads
from app.api_settings import assert_can_create, effective_attempts, platform_max_attempts
from app.auth import (HttpError, require, require_role, assert_edit_quiz,
                      assert_view_quiz, MAKERS, STAFF)


def _num(value, default, cast=int):
    """Blank means "use the default"; an explicit 0 means zero, not the default."""
    if value is None or value == "":
        return default
    try:
        return cast(value)
    except (TypeError, ValueError):
        return default


def has_access(user, quiz):
    """Free quizzes are open; paid ones need a live grant. Staff and the owner always pass."""
    if not user:
        return False
    if quiz["access"] == "free":
        return True
    if user["role"] == "superuser" or quiz["owner_id"] == user["id"]:
        return True
    g = db.q1("""SELECT 1 FROM access_grants WHERE quiz_id=? AND user_id=? AND revoked=0
                 AND (expires_at IS NULL OR expires_at > ?)""",
              (quiz["id"], user["id"], db.now()))
    return g is not None


def _clamp(value, low, high):
    return max(low, min(high, value))


def _quiz_card(row, user):
    d = dict(row)
    d["question_count"] = db.q1("SELECT COUNT(*) c FROM questions WHERE quiz_id=?",
                                (row["id"],))["c"]
    d["owner_name"] = (db.q1("SELECT display_name FROM users WHERE id=?", (row["owner_id"],)) or
                       {"display_name": "—"})["display_name"]
    d["has_access"] = has_access(user, row)
    # How many times this quiz may be taken, after the platform ceiling is applied.
    d["proctor_enabled"] = bool(row["proctor_enabled"])
    d["proctor_max_warnings"] = row["proctor_max_warnings"]
    d["proctor_require_fullscreen"] = bool(row["proctor_require_fullscreen"])
    d["attempts_effective"] = effective_attempts(row)
    d["platform_attempt_cap"] = platform_max_attempts()
    d["plays_total"] = db.q1("""SELECT COUNT(*) c FROM attempts
                                WHERE quiz_id=? AND status<>'in_progress'""", (row["id"],))["c"]
    if user:
        pend = db.q1("""SELECT status FROM payment_requests WHERE quiz_id=? AND user_id=?
                        ORDER BY id DESC LIMIT 1""", (row["id"], user["id"]))
        d["payment_status"] = pend["status"] if pend else None
        d["attempts_used"] = db.q1("""SELECT COUNT(*) c FROM attempts
                                      WHERE quiz_id=? AND user_id=? AND status<>'in_progress'""",
                                   (row["id"], user["id"]))["c"]
        d["attempts_left"] = (None if d["attempts_effective"] == 0
                              else max(0, d["attempts_effective"] - d["attempts_used"]))
        best = db.q1("SELECT best_pct FROM v_best_attempts WHERE quiz_id=? AND user_id=?",
                     (row["id"], user["id"]))
        d["best_pct"] = best["best_pct"] if best else None
    return d


def list_quizzes(ctx):
    user = require(ctx.user)
    mine = ctx.query.get("mine") == "1"
    if mine:
        require_role(user, MAKERS)
        if user["role"] == "superuser":
            rows = db.q("SELECT * FROM quizzes ORDER BY updated_at DESC")
        else:
            rows = db.q("SELECT * FROM quizzes WHERE owner_id=? ORDER BY updated_at DESC",
                        (user["id"],))
    else:
        rows = db.q("SELECT * FROM quizzes WHERE status='published' ORDER BY created_at DESC")
    return {"quizzes": [_quiz_card(r, user) for r in rows]}


def create_quiz(ctx):
    user = require_role(ctx.user, MAKERS)
    assert_can_create(user)
    title = (ctx.body.get("title") or "Untitled quiz").strip()
    cur = db.ex("""INSERT INTO quizzes(owner_id,title,currency,created_at,updated_at)
                   VALUES(?,?,?,?,?)""",
                (user["id"], title, config.DEFAULT_CURRENCY, db.now(), db.now()))
    db.audit(user["id"], "quiz.create", title)
    return {"id": cur.lastrowid}


def _questions_payload(quiz_id, include_answers):
    out = []
    for qq in db.q("SELECT * FROM questions WHERE quiz_id=? ORDER BY position, id", (quiz_id,)):
        item = {"id": qq["id"], "qtype": qq["qtype"], "prompt": qq["prompt"],
                "image_path": qq["image_path"], "points": qq["points"],
                "seconds": qq["seconds"], "position": qq["position"]}
        if include_answers:
            item["explanation"] = qq["explanation"]
            item["case_sensitive"] = bool(qq["case_sensitive"])
            item["ignore_ws"] = bool(qq["ignore_ws"])
            item["accepted_answers"] = json.loads(qq["accepted_answers"] or "[]")
        item["choices"] = []
        for c in db.q("SELECT * FROM choices WHERE question_id=? ORDER BY position, id",
                      (qq["id"],)):
            ch = {"id": c["id"], "text": c["text"], "image_path": c["image_path"],
                  "position": c["position"]}
            if include_answers:
                ch["is_correct"] = bool(c["is_correct"])
            item["choices"].append(ch)
        out.append(item)
    return out


def get_quiz(ctx, qid):
    user = require(ctx.user)
    quiz = db.q1("SELECT * FROM quizzes WHERE id=?", (int(qid),))
    if not quiz:
        raise HttpError(404, "Quiz not found.")
    editable = user["role"] == "superuser" or (quiz["owner_id"] == user["id"]
                                               and user["role"] in MAKERS)
    if not editable and quiz["status"] != "published" and user["role"] not in STAFF:
        raise HttpError(404, "Quiz not found.")
    data = _quiz_card(quiz, user)
    data["editable"] = editable
    data["questions"] = _questions_payload(quiz["id"], include_answers=editable)
    return {"quiz": data}


def _validate_for_publish(quiz_id):
    qs = db.q("SELECT * FROM questions WHERE quiz_id=?", (quiz_id,))
    if not qs:
        raise HttpError(400, "Add at least one question before publishing.")
    for i, qq in enumerate(qs, 1):
        if not (qq["prompt"] or "").strip() and not qq["image_path"]:
            raise HttpError(400, f"Question {i} has no text and no image.")
        if qq["qtype"] in ("mcq", "tf"):
            chs = db.q("SELECT * FROM choices WHERE question_id=?", (qq["id"],))
            if len(chs) < 2:
                raise HttpError(400, f"Question {i} needs at least two choices.")
            if not any(c["is_correct"] for c in chs):
                raise HttpError(400, f"Question {i} has no correct answer marked.")
            for c in chs:
                if not (c["text"] or "").strip() and not c["image_path"]:
                    raise HttpError(400, f"Question {i} has an empty choice.")
        else:
            if not json.loads(qq["accepted_answers"] or "[]"):
                raise HttpError(400, f"Question {i} needs at least one accepted answer.")


def save_quiz(ctx, qid):
    """Full save of metadata plus questions. Used by the editor and its autosave."""
    user = require(ctx.user)
    quiz = db.q1("SELECT * FROM quizzes WHERE id=?", (int(qid),))
    if not quiz:
        raise HttpError(404, "Quiz not found.")
    assert_edit_quiz(user, quiz)
    b = ctx.body
    meta = {
        "title": (b.get("title") or "Untitled quiz").strip()[:200],
        "description": b.get("description") or "",
        "cover_path": uploads.save_data_url(b.get("cover_path")),
        "access": b.get("access") if b.get("access") in ("free", "paid") else "free",
        "price": _num(b.get("price"), 0, float),
        "currency": (b.get("currency") or config.DEFAULT_CURRENCY)[:8],
        "time_limit_min": int(b["time_limit_min"]) if b.get("time_limit_min") else None,
        "attempts_allowed": _num(b.get("attempts_allowed"), 1),
        "shuffle_questions": 1 if b.get("shuffle_questions") else 0,
        "shuffle_choices": 1 if b.get("shuffle_choices") else 0,
        "show_answers": 1 if b.get("show_answers", True) else 0,
        "one_per_page": 1 if b.get("one_per_page", True) else 0,
        "pass_mark": _clamp(_num(b.get("pass_mark"), 60), 0, 100),
        "scoring_mode": "speed" if b.get("scoring_mode") == "speed" else "points",
        "speed_max_points": _clamp(_num(b.get("speed_max_points"), config.SPEED_MAX_POINTS),
                                   1, 100000),
        "speed_floor_pct": _clamp(_num(b.get("speed_floor_pct"), config.SPEED_FLOOR_PCT), 0, 100),
        "question_seconds": _clamp(_num(b.get("question_seconds"),
                                        config.SPEED_QUESTION_SECONDS), 3, 600),
        "proctor_enabled": 1 if b.get("proctor_enabled") else 0,
        "proctor_max_warnings": _clamp(_num(b.get("proctor_max_warnings"),
                                            config.PROCTOR_MAX_WARNINGS), 0, 50),
        "proctor_require_fullscreen": 0 if b.get("proctor_require_fullscreen") is False else 1,
    }
    if meta["scoring_mode"] == "speed":
        # A per-question countdown only makes sense one question at a time, and a
        # second overall clock on top of it just confuses people.
        meta["one_per_page"] = 1
        meta["time_limit_min"] = None
    if quiz["cover_path"] and meta["cover_path"] != quiz["cover_path"]:
        uploads.delete(quiz["cover_path"])
    db.ex(f"""UPDATE quizzes SET {','.join(k + '=?' for k in meta)}, updated_at=? WHERE id=?""",
          list(meta.values()) + [db.now(), quiz["id"]])

    if "questions" in b:
        _save_questions(quiz["id"], b["questions"])

    if b.get("status") in ("draft", "published"):
        if b["status"] == "published":
            _validate_for_publish(quiz["id"])
        db.ex("UPDATE quizzes SET status=? WHERE id=?", (b["status"], quiz["id"]))
    return get_quiz(ctx, qid)


def _save_questions(quiz_id, items):
    keep = []
    for pos, item in enumerate(items):
        qtype = item.get("qtype")
        if qtype not in ("mcq", "tf", "short"):
            raise HttpError(400, "Unknown question type.")
        image = uploads.save_data_url(item.get("image_path"))
        accepted = json.dumps([str(a).strip() for a in (item.get("accepted_answers") or [])
                               if str(a).strip()])
        seconds = item.get("seconds")
        try:
            seconds = _clamp(int(seconds), 3, 600) if seconds not in (None, "") else None
        except (TypeError, ValueError):
            seconds = None
        fields = (qtype, item.get("prompt") or "", image, float(item.get("points") or 1),
                  item.get("explanation") or "", pos,
                  1 if item.get("case_sensitive") else 0,
                  0 if item.get("ignore_ws") is False else 1, accepted, seconds)
        qid = item.get("id")
        existing = db.q1("SELECT * FROM questions WHERE id=? AND quiz_id=?",
                         (qid, quiz_id)) if qid else None
        if existing:
            if existing["image_path"] and existing["image_path"] != image:
                uploads.delete(existing["image_path"])
            db.ex("""UPDATE questions SET qtype=?,prompt=?,image_path=?,points=?,explanation=?,
                     position=?,case_sensitive=?,ignore_ws=?,accepted_answers=?,seconds=?
                     WHERE id=?""", fields + (existing["id"],))
            qid = existing["id"]
        else:
            cur = db.ex("""INSERT INTO questions(qtype,prompt,image_path,points,explanation,
                           position,case_sensitive,ignore_ws,accepted_answers,seconds,quiz_id)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?)""", fields + (quiz_id,))
            qid = cur.lastrowid
        keep.append(qid)
        _save_choices(qid, item.get("choices") or [], qtype)

    for old in db.q("SELECT * FROM questions WHERE quiz_id=?", (quiz_id,)):
        if old["id"] not in keep:
            uploads.delete(old["image_path"])
            for c in db.q("SELECT image_path FROM choices WHERE question_id=?", (old["id"],)):
                uploads.delete(c["image_path"])
            db.ex("DELETE FROM questions WHERE id=?", (old["id"],))


def _save_choices(question_id, items, qtype):
    if qtype == "short":
        for c in db.q("SELECT image_path FROM choices WHERE question_id=?", (question_id,)):
            uploads.delete(c["image_path"])
        db.ex("DELETE FROM choices WHERE question_id=?", (question_id,))
        return
    keep = []
    for pos, c in enumerate(items):
        image = uploads.save_data_url(c.get("image_path"))
        row = (c.get("text") or "", image, 1 if c.get("is_correct") else 0, pos)
        cid = c.get("id")
        existing = db.q1("SELECT * FROM choices WHERE id=? AND question_id=?",
                         (cid, question_id)) if cid else None
        if existing:
            if existing["image_path"] and existing["image_path"] != image:
                uploads.delete(existing["image_path"])
            db.ex("UPDATE choices SET text=?,image_path=?,is_correct=?,position=? WHERE id=?",
                  row + (existing["id"],))
            keep.append(existing["id"])
        else:
            cur = db.ex("""INSERT INTO choices(text,image_path,is_correct,position,question_id)
                           VALUES(?,?,?,?,?)""", row + (question_id,))
            keep.append(cur.lastrowid)
    for old in db.q("SELECT * FROM choices WHERE question_id=?", (question_id,)):
        if old["id"] not in keep:
            uploads.delete(old["image_path"])
            db.ex("DELETE FROM choices WHERE id=?", (old["id"],))


def delete_quiz(ctx, qid):
    user = require(ctx.user)
    quiz = db.q1("SELECT * FROM quizzes WHERE id=?", (int(qid),))
    if not quiz:
        raise HttpError(404, "Quiz not found.")
    assert_edit_quiz(user, quiz)
    uploads.delete(quiz["cover_path"])
    for qq in db.q("SELECT * FROM questions WHERE quiz_id=?", (quiz["id"],)):
        uploads.delete(qq["image_path"])
        for c in db.q("SELECT image_path FROM choices WHERE question_id=?", (qq["id"],)):
            uploads.delete(c["image_path"])
    db.ex("DELETE FROM quizzes WHERE id=?", (quiz["id"],))
    db.audit(user["id"], "quiz.delete", quiz["title"])
    return {"ok": True}


def analytics(ctx, qid):
    user = require(ctx.user)
    quiz = db.q1("SELECT * FROM quizzes WHERE id=?", (int(qid),))
    if not quiz:
        raise HttpError(404, "Quiz not found.")
    assert_view_quiz(user, quiz)
    stats = db.q1("""SELECT COUNT(*) attempts, AVG(score_pct) avg_pct,
                     SUM(CASE WHEN score_pct >= ? THEN 1 ELSE 0 END) passed
                     FROM attempts WHERE quiz_id=? AND status='graded'""",
                  (quiz["pass_mark"], quiz["id"]))
    per_q = []
    for qq in db.q("SELECT * FROM questions WHERE quiz_id=? ORDER BY position", (quiz["id"],)):
        r = db.q1("""SELECT COUNT(*) n, SUM(CASE WHEN is_correct=1 THEN 1 ELSE 0 END) ok
                     FROM answers WHERE question_id=? AND is_correct IS NOT NULL""", (qq["id"],))
        per_q.append({"id": qq["id"], "prompt": qq["prompt"][:80] or "(image question)",
                      "qtype": qq["qtype"], "answered": r["n"] or 0,
                      "correct_pct": round(100.0 * (r["ok"] or 0) / r["n"], 1) if r["n"] else None})
    return {"attempts": stats["attempts"] or 0,
            "avg_pct": round(stats["avg_pct"], 1) if stats["avg_pct"] is not None else None,
            "pass_rate": round(100.0 * (stats["passed"] or 0) / stats["attempts"], 1)
                         if stats["attempts"] else None,
            "questions": per_q}
