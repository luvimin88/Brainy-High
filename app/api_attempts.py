"""Taking quizzes, auto-grading, and the manual short-answer review queue."""
import json, random, re, time
from datetime import datetime
import config
from app import db
from app.api_quizzes import has_access
from app.api_settings import effective_attempts
from app.auth import HttpError, require, assert_edit_quiz, assert_view_quiz, MAKERS, STAFF

WS = re.compile(r"\s+")


def _norm(text, case_sensitive, ignore_ws):
    t = (text or "").strip()
    if ignore_ws:
        t = WS.sub(" ", t)
    if not case_sensitive:
        t = t.lower()
    return t


def _matches(given, question):
    accepted = json.loads(question["accepted_answers"] or "[]")
    cs, iw = bool(question["case_sensitive"]), bool(question["ignore_ws"])
    g = _norm(given, cs, iw)
    if not g:
        return False
    return any(g == _norm(a, cs, iw) for a in accepted)


def question_seconds(quiz, question):
    """Per-question countdown: the question's own value, else the quiz default."""
    own = question["seconds"] if "seconds" in question.keys() else None
    return int(own or quiz["question_seconds"] or config.SPEED_QUESTION_SECONDS)


def speed_award(quiz, question, answered_ms):
    """Points for a correct answer in speed mode.

    Linear from the full value at t=0 down to the floor at the buzzer, so a correct
    answer is never worth nothing. An unknown or missing time is treated as the full
    countdown, which awards the floor rather than the maximum.
    """
    limit_ms = max(1, question_seconds(quiz, question) * 1000)
    top = float(quiz["speed_max_points"] or config.SPEED_MAX_POINTS)
    floor = top * (quiz["speed_floor_pct"] if quiz["speed_floor_pct"] is not None
                   else config.SPEED_FLOOR_PCT) / 100.0
    if answered_ms is None:
        taken = limit_ms
    else:
        taken = max(0, min(int(answered_ms), limit_ms))
    return round(top - (top - floor) * (taken / limit_ms), 2)


def question_value(quiz, question):
    """What one question is worth at best, under the quiz's scoring mode."""
    if quiz["scoring_mode"] == "speed":
        return float(quiz["speed_max_points"] or config.SPEED_MAX_POINTS)
    return float(question["points"])


def _resolve_ms(existing, client_value, quiz, question):
    """How long an answer took, preferring the server's own clock.

    The runner calls /seen when it puts a question on screen, which stamps
    `shown_at` server-side; the elapsed time is then measured here and a forged
    client value cannot buy a better score. The client figure is only a fallback
    for a request that never announced the question, and anything missing or
    unparseable is treated as the full countdown - the least generous reading.
    """
    limit_ms = question_seconds(quiz, question) * 1000
    if existing is not None and existing["shown_at"]:
        server_ms = int((time.time() - existing["shown_at"]) * 1000)
        return max(0, min(server_ms, limit_ms))
    if client_value in (None, ""):
        return None
    try:
        ms = int(float(client_value))
    except (TypeError, ValueError):
        return None
    return max(0, min(ms, limit_ms))


# ---------------- screen monitoring ----------------
# Kinds that cost the student a strike. Everything else is recorded as context.
COUNTED_KINDS = {"away", "fullscreen_exit"}
KNOWN_KINDS = COUNTED_KINDS | {
    "left", "returned", "copy", "paste", "contextmenu", "second_screen",
    "fullscreen_enter", "consent", "started", "auto_submitted",
}
# One physical action can fire two listeners; ignore a second strike this close behind.
DEDUPE_MS = 1500

EVENT_LABEL = {
    "away": "Left the exam screen",
    "left": "Switched away",
    "returned": "Came back",
    "fullscreen_exit": "Left fullscreen",
    "fullscreen_enter": "Entered fullscreen",
    "copy": "Copied text",
    "paste": "Pasted into an answer",
    "contextmenu": "Opened the right-click menu",
    "second_screen": "Extended display detected",
    "consent": "Accepted the monitoring notice",
    "started": "Started the exam",
    "auto_submitted": "Submitted automatically at the limit",
}


def _log_event(attempt_id, kind, detail="", away_ms=None, counted=0):
    db.ex("""INSERT INTO attempt_events(attempt_id,kind,detail,away_ms,counted,created_at)
             VALUES(?,?,?,?,?,?)""",
          (attempt_id, kind, detail or "", away_ms, 1 if counted else 0, db.now()))


def _recent_counted(attempt_id):
    row = db.q1("""SELECT created_at FROM attempt_events
                   WHERE attempt_id=? AND counted=1 ORDER BY id DESC LIMIT 1""", (attempt_id,))
    if not row:
        return False
    return (time.time() - _iso_to_epoch(row["created_at"])) * 1000 < DEDUPE_MS


def log_event(ctx, aid):
    """Records a monitoring event and, at the limit, ends the attempt server-side."""
    user = require(ctx.user)
    attempt = db.q1("SELECT * FROM attempts WHERE id=?", (int(aid),))
    if not attempt or attempt["user_id"] != user["id"]:
        raise HttpError(404, "Attempt not found.")
    quiz = db.q1("SELECT * FROM quizzes WHERE id=?", (attempt["quiz_id"],))
    kind = (ctx.body.get("kind") or "").strip()
    if kind not in KNOWN_KINDS:
        raise HttpError(400, "Unknown event.")

    limit = int(quiz["proctor_max_warnings"] or 0)
    state = {"violations": attempt["violations"], "limit": limit,
             "counted": False, "terminated": attempt["status"] != "in_progress"}
    if attempt["status"] != "in_progress":
        return state                       # a closed attempt records nothing further

    away_ms = ctx.body.get("away_ms")
    try:
        away_ms = int(away_ms) if away_ms not in (None, "") else None
    except (TypeError, ValueError):
        away_ms = None

    counted = False
    if quiz["proctor_enabled"] and kind in COUNTED_KINDS:
        long_enough = kind != "away" or (away_ms is None or away_ms >= config.PROCTOR_GRACE_MS)
        if kind == "fullscreen_exit" and not quiz["proctor_require_fullscreen"]:
            long_enough = False            # logged, but not a strike when not required
        counted = bool(long_enough and not _recent_counted(attempt["id"]))

    _log_event(attempt["id"], kind, (ctx.body.get("detail") or "")[:200], away_ms, counted)

    if counted:
        violations = attempt["violations"] + 1
        db.ex("UPDATE attempts SET violations=? WHERE id=?", (violations, attempt["id"]))
        state["violations"] = violations
        state["counted"] = True
        if limit and violations >= limit:
            _finalise(attempt["id"], auto=True)
            _log_event(attempt["id"], "auto_submitted",
                       f"reached {violations} of {limit} permitted", None, 0)
            state["terminated"] = True
    return state


def _finalise(attempt_id, auto=False):
    """Grades and closes an attempt. Used by submit and by the monitoring limit."""
    attempt = db.q1("SELECT * FROM attempts WHERE id=?", (attempt_id,))
    if attempt["status"] != "in_progress":
        return
    _grade(attempt_id)
    duration = int(time.time() - _iso_to_epoch(attempt["started_at"]))
    db.ex("UPDATE attempts SET submitted_at=?, duration_sec=?, auto_submitted=? WHERE id=?",
          (db.now(), duration, 1 if auto else 0, attempt_id))


def mark_seen(ctx, aid):
    """The runner announces a question as it appears, so timing is measured here."""
    user = require(ctx.user)
    attempt = db.q1("SELECT * FROM attempts WHERE id=?", (int(aid),))
    if not attempt or attempt["user_id"] != user["id"]:
        raise HttpError(404, "Attempt not found.")
    if attempt["status"] != "in_progress":
        raise HttpError(400, "This attempt has already been submitted.")
    qid = int(ctx.body.get("question_id"))
    if not db.q1("SELECT 1 FROM questions WHERE id=? AND quiz_id=?", (qid, attempt["quiz_id"])):
        raise HttpError(400, "That question is not part of this quiz.")
    # first sighting wins, so re-opening a question cannot restart its clock
    db.ex("""INSERT INTO answers(attempt_id,question_id,shown_at) VALUES(?,?,?)
             ON CONFLICT(attempt_id,question_id)
             DO UPDATE SET shown_at=COALESCE(answers.shown_at, excluded.shown_at)""",
          (attempt["id"], qid, time.time()))
    return {"ok": True, "server_epoch": time.time()}


def _iso_to_epoch(s):
    try:
        return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S").timestamp()
    except Exception:
        return time.time()


def start_attempt(ctx, qid):
    user = require(ctx.user)
    quiz = db.q1("SELECT * FROM quizzes WHERE id=? AND status='published'", (int(qid),))
    if not quiz:
        raise HttpError(404, "Quiz not found or not published.")
    if not has_access(user, quiz):
        raise HttpError(402, "This quiz requires payment.")

    open_attempt = db.q1("""SELECT * FROM attempts WHERE quiz_id=? AND user_id=?
                            AND status='in_progress' ORDER BY id DESC LIMIT 1""",
                         (quiz["id"], user["id"]))
    if open_attempt:
        return _attempt_payload(open_attempt, quiz)

    allowed = effective_attempts(quiz)          # the tighter of quiz and platform limits
    if allowed:
        used = db.q1("""SELECT COUNT(*) c FROM attempts WHERE quiz_id=? AND user_id=?
                        AND status<>'in_progress'""", (quiz["id"], user["id"]))["c"]
        if used >= allowed:
            raise HttpError(403, f"You have used all {allowed} of your attempts at this quiz.")

    questions = db.q("SELECT * FROM questions WHERE quiz_id=?", (quiz["id"],))
    max_points = sum(question_value(quiz, q) for q in questions)
    cur = db.ex("""INSERT INTO attempts(quiz_id,user_id,started_at,max_points)
                   VALUES(?,?,?,?)""", (quiz["id"], user["id"], db.now(), max_points))
    attempt = db.q1("SELECT * FROM attempts WHERE id=?", (cur.lastrowid,))
    if quiz["proctor_enabled"]:
        _log_event(attempt["id"], "started")
    return _attempt_payload(attempt, quiz)


def _attempt_payload(attempt, quiz):
    questions = db.q("SELECT * FROM questions WHERE quiz_id=? ORDER BY position, id", (quiz["id"],))
    items = []
    for qq in questions:
        chs = [dict(id=c["id"], text=c["text"], image_path=c["image_path"])
               for c in db.q("SELECT * FROM choices WHERE question_id=? ORDER BY position, id",
                             (qq["id"],))]
        if quiz["shuffle_choices"]:
            random.Random(attempt["id"] * 1000 + qq["id"]).shuffle(chs)
        items.append({"id": qq["id"], "qtype": qq["qtype"], "prompt": qq["prompt"],
                      "image_path": qq["image_path"],
                      "points": question_value(quiz, qq),
                      "seconds": question_seconds(quiz, qq), "choices": chs})
    if quiz["shuffle_questions"]:
        random.Random(attempt["id"]).shuffle(items)

    saved = {a["question_id"]: {"choice_id": a["choice_id"], "text_answer": a["text_answer"]}
             for a in db.q("SELECT * FROM answers WHERE attempt_id=?", (attempt["id"],))}
    deadline = None
    if quiz["time_limit_min"]:
        deadline = _iso_to_epoch(attempt["started_at"]) + quiz["time_limit_min"] * 60
    return {"attempt": {"id": attempt["id"], "quiz_id": quiz["id"], "title": quiz["title"],
                        "proctor_enabled": bool(quiz["proctor_enabled"]),
                        "proctor_max_warnings": quiz["proctor_max_warnings"],
                        "proctor_require_fullscreen": bool(quiz["proctor_require_fullscreen"]),
                        "violations": attempt["violations"],
                        "one_per_page": bool(quiz["one_per_page"]),
                        "time_limit_min": quiz["time_limit_min"],
                        "scoring_mode": quiz["scoring_mode"],
                        "speed_max_points": quiz["speed_max_points"],
                        "speed_floor_pct": quiz["speed_floor_pct"],
                        "deadline_epoch": deadline, "server_epoch": time.time(),
                        "status": attempt["status"]},
            "questions": items, "saved": saved}


def get_attempt(ctx, aid):
    user = require(ctx.user)
    attempt = db.q1("SELECT * FROM attempts WHERE id=?", (int(aid),))
    if not attempt or attempt["user_id"] != user["id"]:
        raise HttpError(404, "Attempt not found.")
    quiz = db.q1("SELECT * FROM quizzes WHERE id=?", (attempt["quiz_id"],))
    if attempt["status"] != "in_progress":
        return result(ctx, aid)
    return _attempt_payload(attempt, quiz)


def save_answer(ctx, aid):
    user = require(ctx.user)
    attempt = db.q1("SELECT * FROM attempts WHERE id=?", (int(aid),))
    if not attempt or attempt["user_id"] != user["id"]:
        raise HttpError(404, "Attempt not found.")
    if attempt["status"] != "in_progress":
        raise HttpError(400, "This attempt has already been submitted.")
    b = ctx.body
    qid = int(b.get("question_id"))
    question = db.q1("SELECT * FROM questions WHERE id=? AND quiz_id=?", (qid, attempt["quiz_id"]))
    if not question:
        raise HttpError(400, "That question is not part of this quiz.")
    quiz = db.q1("SELECT * FROM quizzes WHERE id=?", (attempt["quiz_id"],))
    existing = db.q1("SELECT * FROM answers WHERE attempt_id=? AND question_id=?",
                     (attempt["id"], qid))
    ms = _resolve_ms(existing, b.get("answered_ms"), quiz, question)
    db.ex("""INSERT INTO answers(attempt_id,question_id,choice_id,text_answer,answered_ms)
             VALUES(?,?,?,?,?)
             ON CONFLICT(attempt_id,question_id)
             DO UPDATE SET choice_id=excluded.choice_id, text_answer=excluded.text_answer,
                           answered_ms=COALESCE(excluded.answered_ms, answers.answered_ms)""",
          (attempt["id"], qid, b.get("choice_id"), b.get("text_answer"), ms))
    return {"ok": True}


def submit(ctx, aid):
    user = require(ctx.user)
    attempt = db.q1("SELECT * FROM attempts WHERE id=?", (int(aid),))
    if not attempt or attempt["user_id"] != user["id"]:
        raise HttpError(404, "Attempt not found.")
    if attempt["status"] != "in_progress":
        return result(ctx, aid)

    quiz = db.q1("SELECT * FROM quizzes WHERE id=?", (attempt["quiz_id"],))
    for a in (ctx.body.get("answers") or []):
        try:
            question = db.q1("SELECT * FROM questions WHERE id=? AND quiz_id=?",
                             (int(a["question_id"]), attempt["quiz_id"]))
            if not question:
                continue
            existing = db.q1("SELECT * FROM answers WHERE attempt_id=? AND question_id=?",
                             (attempt["id"], question["id"]))
            ms = _resolve_ms(existing, a.get("answered_ms"), quiz, question)
            db.ex("""INSERT INTO answers(attempt_id,question_id,choice_id,text_answer,answered_ms)
                     VALUES(?,?,?,?,?)
                     ON CONFLICT(attempt_id,question_id)
                     DO UPDATE SET choice_id=excluded.choice_id,
                                   text_answer=excluded.text_answer,
                                   answered_ms=COALESCE(excluded.answered_ms, answers.answered_ms)""",
                  (attempt["id"], question["id"], a.get("choice_id"), a.get("text_answer"), ms))
        except Exception:
            pass

    _finalise(attempt["id"])
    return result(ctx, aid)


def award_for(quiz, question, answer):
    """Points a correct answer earns, under this quiz's scoring mode."""
    if quiz["scoring_mode"] == "speed":
        return speed_award(quiz, question, answer["answered_ms"] if answer else None)
    return float(question["points"])


def _grade(attempt_id):
    """Auto-grades MCQ/TF, matches short answers, and sets the attempt status."""
    attempt = db.q1("SELECT * FROM attempts WHERE id=?", (attempt_id,))
    quiz = db.q1("SELECT * FROM quizzes WHERE id=?", (attempt["quiz_id"],))
    questions = db.q("SELECT * FROM questions WHERE quiz_id=?", (attempt["quiz_id"],))
    total, pending = 0.0, False
    max_points = sum(question_value(quiz, q) for q in questions) or 0
    for qq in questions:
        ans = db.q1("SELECT * FROM answers WHERE attempt_id=? AND question_id=?",
                    (attempt_id, qq["id"]))
        if not ans:
            db.ex("""INSERT INTO answers(attempt_id,question_id,is_correct,awarded_points)
                     VALUES(?,?,0,0)""", (attempt_id, qq["id"]))
            continue
        if qq["qtype"] in ("mcq", "tf"):
            row = db.q1("SELECT is_correct FROM choices WHERE id=? AND question_id=?",
                        (ans["choice_id"], qq["id"])) if ans["choice_id"] else None
            ok = bool(row and row["is_correct"])
            pts = award_for(quiz, qq, ans) if ok else 0
            db.ex("UPDATE answers SET is_correct=?, awarded_points=? WHERE id=?",
                  (1 if ok else 0, pts, ans["id"]))
            total += pts
        else:
            if _matches(ans["text_answer"], qq):
                pts = award_for(quiz, qq, ans)
                db.ex("UPDATE answers SET is_correct=1, awarded_points=? WHERE id=?",
                      (pts, ans["id"]))
                total += pts
            elif not (ans["text_answer"] or "").strip():
                db.ex("UPDATE answers SET is_correct=0, awarded_points=0 WHERE id=?",
                      (ans["id"],))
            else:
                db.ex("UPDATE answers SET is_correct=NULL, awarded_points=0 WHERE id=?",
                      (ans["id"],))
                pending = True
    pct = round(100.0 * total / max_points, 2) if max_points else 0
    db.ex("""UPDATE attempts SET score_points=?, max_points=?, score_pct=?, status=?
             WHERE id=?""",
          (total, max_points, pct, "pending_review" if pending else "graded", attempt_id))


def result(ctx, aid):
    user = require(ctx.user)
    attempt = db.q1("SELECT * FROM attempts WHERE id=?", (int(aid),))
    if not attempt:
        raise HttpError(404, "Attempt not found.")
    quiz = db.q1("SELECT * FROM quizzes WHERE id=?", (attempt["quiz_id"],))
    is_owner = user["role"] in STAFF or quiz["owner_id"] == user["id"]
    if attempt["user_id"] != user["id"] and not is_owner:
        raise HttpError(403, "That result belongs to someone else.")
    show = bool(quiz["show_answers"]) or is_owner
    items = []
    for qq in db.q("SELECT * FROM questions WHERE quiz_id=? ORDER BY position, id", (quiz["id"],)):
        ans = db.q1("SELECT * FROM answers WHERE attempt_id=? AND question_id=?",
                    (attempt["id"], qq["id"]))
        entry = {"id": qq["id"], "qtype": qq["qtype"], "prompt": qq["prompt"],
                 "image_path": qq["image_path"], "points": question_value(quiz, qq),
                 "is_correct": None if not ans else ans["is_correct"],
                 "awarded": ans["awarded_points"] if ans else 0,
                 "answered_ms": ans["answered_ms"] if ans else None,
                 "seconds": question_seconds(quiz, qq),
                 "your_choice_id": ans["choice_id"] if ans else None,
                 "your_text": ans["text_answer"] if ans else None}
        if show:
            entry["explanation"] = qq["explanation"]
            entry["accepted_answers"] = json.loads(qq["accepted_answers"] or "[]")
            entry["choices"] = [dict(id=c["id"], text=c["text"], image_path=c["image_path"],
                                     is_correct=bool(c["is_correct"]))
                                for c in db.q("""SELECT * FROM choices WHERE question_id=?
                                                 ORDER BY position, id""", (qq["id"],))]
        items.append(entry)
    return {"result": {"attempt_id": attempt["id"], "quiz_id": quiz["id"], "title": quiz["title"],
                       "score_points": attempt["score_points"], "max_points": attempt["max_points"],
                       "score_pct": attempt["score_pct"], "status": attempt["status"],
                       "pass_mark": quiz["pass_mark"],
                       "scoring_mode": quiz["scoring_mode"],
                       "speed_max_points": quiz["speed_max_points"],
                       "speed_floor_pct": quiz["speed_floor_pct"],
                       "passed": attempt["score_pct"] >= quiz["pass_mark"],
                       "duration_sec": attempt["duration_sec"], "show_answers": show,
                       "submitted_at": attempt["submitted_at"],
                       "proctor_enabled": bool(quiz["proctor_enabled"]),
                       "proctor_max_warnings": quiz["proctor_max_warnings"],
                       "violations": attempt["violations"],
                       "auto_submitted": bool(attempt["auto_submitted"])},
            "questions": items,
            "events": screen_log(attempt["id"]) if (is_owner and quiz["proctor_enabled"]) else None}


def screen_log(attempt_id):
    rows = db.q("""SELECT * FROM attempt_events WHERE attempt_id=? ORDER BY id""", (attempt_id,))
    out = []
    for r in rows:
        d = dict(r)
        d["label"] = EVENT_LABEL.get(r["kind"], r["kind"])
        out.append(d)
    return out


def proctor_report(ctx, qid):
    """Every attempt at one quiz with its strike count, for the owner or an admin."""
    user = require(ctx.user)
    quiz = db.q1("SELECT * FROM quizzes WHERE id=?", (int(qid),))
    if not quiz:
        raise HttpError(404, "Quiz not found.")
    assert_view_quiz(user, quiz)
    rows = db.q("""SELECT a.id, a.user_id, a.violations, a.auto_submitted, a.status,
                          a.score_pct, a.score_points, a.submitted_at, a.duration_sec,
                          u.display_name, u.grade_level,
                          (SELECT COUNT(*) FROM attempt_events e WHERE e.attempt_id=a.id) AS events
                   FROM attempts a LEFT JOIN users u ON u.id=a.user_id
                   WHERE a.quiz_id=? AND a.status<>'in_progress'
                   ORDER BY a.violations DESC, a.id DESC LIMIT 300""", (quiz["id"],))
    return {"quiz": {"id": quiz["id"], "title": quiz["title"],
                     "proctor_enabled": bool(quiz["proctor_enabled"]),
                     "proctor_max_warnings": quiz["proctor_max_warnings"]},
            "attempts": [dict(r) for r in rows]}


def proctor_index(ctx):
    """Monitored quizzes the caller may inspect, with how many attempts were flagged."""
    user = require(ctx.user)
    if user["role"] not in MAKERS:
        raise HttpError(403, "Only quiz makers and admins can view screen logs.")
    scope, args = "", ()
    if user["role"] == "maker":
        scope, args = " AND q.owner_id = ?", (user["id"],)
    rows = db.q(f"""SELECT q.id, q.title, q.status, q.proctor_enabled, q.proctor_max_warnings,
                           u.display_name AS owner_name,
                           (SELECT COUNT(*) FROM attempts a
                             WHERE a.quiz_id=q.id AND a.status<>'in_progress') AS attempts,
                           (SELECT COUNT(*) FROM attempts a
                             WHERE a.quiz_id=q.id AND a.violations > 0) AS flagged,
                           (SELECT COUNT(*) FROM attempts a
                             WHERE a.quiz_id=q.id AND a.auto_submitted=1) AS auto_submitted
                    FROM quizzes q LEFT JOIN users u ON u.id = q.owner_id
                    WHERE q.proctor_enabled=1{scope}
                    ORDER BY flagged DESC, q.title""", args)
    return {"quizzes": [dict(r) for r in rows],
            "can_see_all": user["role"] in STAFF}


def attempt_log(ctx, aid):
    """The full event log for one attempt."""
    user = require(ctx.user)
    attempt = db.q1("SELECT * FROM attempts WHERE id=?", (int(aid),))
    if not attempt:
        raise HttpError(404, "Attempt not found.")
    quiz = db.q1("SELECT * FROM quizzes WHERE id=?", (attempt["quiz_id"],))
    assert_view_quiz(user, quiz)
    who = db.q1("SELECT display_name, grade_level FROM users WHERE id=?", (attempt["user_id"],))
    return {"events": screen_log(attempt["id"]),
            "attempt": {"id": attempt["id"], "violations": attempt["violations"],
                        "auto_submitted": bool(attempt["auto_submitted"]),
                        "limit": quiz["proctor_max_warnings"],
                        "student": who["display_name"] if who else "Deleted student",
                        "grade_level": who["grade_level"] if who else None,
                        "quiz_title": quiz["title"]}}


def my_results(ctx):
    user = require(ctx.user)
    rows = db.q("""SELECT a.*, q.title, q.pass_mark, q.scoring_mode, q.proctor_enabled
                   FROM attempts a JOIN quizzes q ON q.id=a.quiz_id
                   WHERE a.user_id=? AND a.status<>'in_progress'
                   ORDER BY a.id DESC""", (user["id"],))
    return {"results": [dict(r) for r in rows]}


def grading_queue(ctx):
    user = require(ctx.user)
    if user["role"] not in MAKERS:
        raise HttpError(403, "Only quiz makers can grade.")
    scope = "" if user["role"] == "superuser" else " AND q.owner_id = :uid"
    rows = db.q(f"""SELECT ans.id, ans.text_answer, ans.question_id, ans.attempt_id,
                           qq.prompt, qq.points, qq.accepted_answers,
                           q.title AS quiz_title, q.id AS quiz_id,
                           u.display_name, u.grade_level
                    FROM answers ans
                    JOIN questions qq ON qq.id = ans.question_id
                    JOIN quizzes q ON q.id = qq.quiz_id
                    JOIN attempts a ON a.id = ans.attempt_id
                    LEFT JOIN users u ON u.id = a.user_id
                    WHERE ans.is_correct IS NULL AND qq.qtype='short'{scope}
                    ORDER BY q.id, qq.position, ans.id""", {"uid": user["id"]})
    out = [dict(r) for r in rows]
    for r in out:
        r["accepted_answers"] = json.loads(r["accepted_answers"] or "[]")
    return {"queue": out, "count": len(out)}


def grade_answer(ctx, ansid):
    user = require(ctx.user)
    if user["role"] not in MAKERS:
        raise HttpError(403, "Only quiz makers can grade.")
    ans = db.q1("SELECT * FROM answers WHERE id=?", (int(ansid),))
    if not ans:
        raise HttpError(404, "Answer not found.")
    qq = db.q1("SELECT * FROM questions WHERE id=?", (ans["question_id"],))
    quiz = db.q1("SELECT * FROM quizzes WHERE id=?", (qq["quiz_id"],))
    assert_edit_quiz(user, quiz)

    correct = bool(ctx.body.get("is_correct"))
    # In speed mode the award still comes from how fast they answered at the time.
    pts = award_for(quiz, qq, ans) if correct else 0
    db.ex("UPDATE answers SET is_correct=?, awarded_points=? WHERE id=?",
          (1 if correct else 0, pts, ans["id"]))

    if correct and ctx.body.get("add_to_accepted") and (ans["text_answer"] or "").strip():
        accepted = json.loads(qq["accepted_answers"] or "[]")
        if ans["text_answer"].strip() not in accepted:
            accepted.append(ans["text_answer"].strip())
            db.ex("UPDATE questions SET accepted_answers=? WHERE id=?",
                  (json.dumps(accepted), qq["id"]))

    _recompute(ans["attempt_id"])
    return {"ok": True}


def _recompute(attempt_id):
    attempt = db.q1("SELECT * FROM attempts WHERE id=?", (attempt_id,))
    rows = db.q("SELECT * FROM answers WHERE attempt_id=?", (attempt_id,))
    total = sum(r["awarded_points"] or 0 for r in rows)
    pending = any(r["is_correct"] is None for r in rows)
    maxp = attempt["max_points"] or 0
    pct = round(100.0 * total / maxp, 2) if maxp else 0
    db.ex("UPDATE attempts SET score_points=?, score_pct=?, status=? WHERE id=?",
          (total, pct, "pending_review" if pending else "graded", attempt_id))
    if not pending and attempt["user_id"]:
        quiz = db.q1("SELECT title FROM quizzes WHERE id=?", (attempt["quiz_id"],))
        db.notify(attempt["user_id"],
                  f"Your answers for “{quiz['title']}” have been reviewed. Final score: {pct}%.",
                  f"#/result/{attempt_id}")
