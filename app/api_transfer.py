"""Import and export quizzes as a single self-contained JSON document.

Images travel inside the file as data URLs, so an exported quiz opens anywhere
with nothing missing. Nothing student-related is ever exported: no attempts, no
scores, no payment records, no owner identity beyond a display name in the header.
"""
import base64, json, mimetypes, os
import config
from app import db, uploads
from app.api_settings import assert_can_create
from app.api_quizzes import _save_questions
from app.auth import HttpError, require, require_role, assert_edit_quiz, MAKERS

FORMAT = "quizapp.quiz"
VERSION = 1
MAX_QUIZZES_PER_FILE = 50
MAX_QUESTIONS_PER_QUIZ = 300

QUIZ_SETTINGS = ("access", "price", "currency", "time_limit_min", "attempts_allowed",
                 "shuffle_questions", "shuffle_choices", "show_answers", "one_per_page",
                 "pass_mark", "scoring_mode", "speed_max_points", "speed_floor_pct",
                 "question_seconds", "proctor_enabled", "proctor_max_warnings",
                 "proctor_require_fullscreen")


# ---------------- export ----------------

def _image_to_data_url(path):
    full = uploads.resolve(path) if path else None
    if not full:
        return None
    mime = mimetypes.guess_type(full)[0] or "image/jpeg"
    try:
        with open(full, "rb") as fh:
            raw = fh.read()
    except OSError:
        return None
    return f"data:{mime};base64," + base64.b64encode(raw).decode()


def _export_quiz(quiz, with_images=True):
    out = {
        "title": quiz["title"],
        "description": quiz["description"] or "",
        "cover_image": _image_to_data_url(quiz["cover_path"]) if with_images else None,
        "settings": {k: quiz[k] for k in QUIZ_SETTINGS},
        "questions": [],
    }
    for qq in db.q("SELECT * FROM questions WHERE quiz_id=? ORDER BY position, id", (quiz["id"],)):
        item = {
            "qtype": qq["qtype"],
            "prompt": qq["prompt"] or "",
            "image": _image_to_data_url(qq["image_path"]) if with_images else None,
            "points": qq["points"],
            "explanation": qq["explanation"] or "",
            "case_sensitive": bool(qq["case_sensitive"]),
            "ignore_ws": bool(qq["ignore_ws"]),
            "accepted_answers": json.loads(qq["accepted_answers"] or "[]"),
            "seconds": qq["seconds"],
            "choices": [],
        }
        for c in db.q("SELECT * FROM choices WHERE question_id=? ORDER BY position, id",
                      (qq["id"],)):
            item["choices"].append({
                "text": c["text"] or "",
                "image": _image_to_data_url(c["image_path"]) if with_images else None,
                "is_correct": bool(c["is_correct"]),
            })
        out["questions"].append(item)
    return out


def _document(quizzes, user, with_images=True):
    return {
        "format": FORMAT,
        "version": VERSION,
        "exported_at": db.now(),
        "exported_by": user["display_name"],
        "app": "Quiz App",
        "quizzes": [_export_quiz(q, with_images) for q in quizzes],
    }


def export_quiz(ctx, qid):
    user = require(ctx.user)
    quiz = db.q1("SELECT * FROM quizzes WHERE id=?", (int(qid),))
    if not quiz:
        raise HttpError(404, "Quiz not found.")
    assert_edit_quiz(user, quiz)
    with_images = ctx.query.get("images", "1") != "0"
    return _document([quiz], user, with_images)


def export_many(ctx):
    """?ids=1,2,3 or ?all=1 for every quiz the caller may edit."""
    user = require_role(ctx.user, MAKERS)
    if ctx.query.get("all") == "1":
        rows = (db.q("SELECT * FROM quizzes ORDER BY id") if user["role"] == "superuser"
                else db.q("SELECT * FROM quizzes WHERE owner_id=? ORDER BY id", (user["id"],)))
    else:
        try:
            ids = [int(x) for x in (ctx.query.get("ids") or "").split(",") if x.strip()]
        except ValueError:
            raise HttpError(400, "Bad quiz id list.")
        if not ids:
            raise HttpError(400, "Choose at least one quiz to export.")
        rows = []
        for qid in ids[:MAX_QUIZZES_PER_FILE]:
            quiz = db.q1("SELECT * FROM quizzes WHERE id=?", (qid,))
            if quiz:
                assert_edit_quiz(user, quiz)
                rows.append(quiz)
    if not rows:
        raise HttpError(404, "Nothing to export.")
    return _document(rows, user, ctx.query.get("images", "1") != "0")


# ---------------- import ----------------

def _as_bool(v):
    return 1 if v in (True, 1, "1", "true", "True") else 0


def _clean_quiz(raw, index):
    where = f"Quiz {index + 1}"
    if not isinstance(raw, dict):
        raise HttpError(400, f"{where} is not in the expected format.")
    title = str(raw.get("title") or "").strip()[:200]
    if not title:
        raise HttpError(400, f"{where} has no title.")
    questions = raw.get("questions")
    if not isinstance(questions, list):
        raise HttpError(400, f"“{title}” has no questions list.")
    if len(questions) > MAX_QUESTIONS_PER_QUIZ:
        raise HttpError(400, f"“{title}” has more than {MAX_QUESTIONS_PER_QUIZ} questions.")

    settings = raw.get("settings") or {}
    cleaned_questions = []
    for i, q in enumerate(questions):
        if not isinstance(q, dict):
            raise HttpError(400, f"“{title}” question {i + 1} is not in the expected format.")
        qtype = q.get("qtype")
        if qtype not in ("mcq", "tf", "short"):
            raise HttpError(400, f"“{title}” question {i + 1} has an unknown type "
                                 f"({q.get('qtype')!r}). Expected mcq, tf or short.")
        choices = q.get("choices") or []
        if not isinstance(choices, list):
            raise HttpError(400, f"“{title}” question {i + 1} has a malformed choice list.")
        if qtype in ("mcq", "tf") and len(choices) < 2:
            raise HttpError(400, f"“{title}” question {i + 1} needs at least two choices.")
        try:
            points = float(q.get("points") or 1)
        except (TypeError, ValueError):
            points = 1
        cleaned_questions.append({
            "qtype": qtype,
            "prompt": str(q.get("prompt") or "")[:5000],
            # accept both the export key ("image") and the internal one, so a file
            # hand-edited from an API response still imports
            "image_path": q.get("image") or q.get("image_path"),
            "points": points,
            "explanation": str(q.get("explanation") or "")[:2000],
            "case_sensitive": bool(q.get("case_sensitive")),
            "ignore_ws": q.get("ignore_ws") is not False,
            "accepted_answers": [str(a) for a in (q.get("accepted_answers") or [])
                                 if str(a).strip()],
            "seconds": q.get("seconds"),
            "choices": [{
                "text": str(c.get("text") or "")[:1000],
                "image_path": c.get("image") or c.get("image_path"),
                "is_correct": bool(c.get("is_correct")),
            } for c in choices if isinstance(c, dict)],
        })

    return {
        "title": title,
        "description": str(raw.get("description") or "")[:5000],
        "cover_path": raw.get("cover_image") or raw.get("cover_path"),
        "settings": settings,
        "questions": cleaned_questions,
    }


def import_quizzes(ctx):
    user = require_role(ctx.user, MAKERS)
    doc = ctx.body.get("document", ctx.body)
    if isinstance(doc, str):
        try:
            doc = json.loads(doc)
        except ValueError:
            raise HttpError(400, "That file is not valid JSON.")
    if not isinstance(doc, dict):
        raise HttpError(400, "That file is not a quiz export.")

    if "quizzes" in doc:
        if doc.get("format") and doc.get("format") != FORMAT:
            raise HttpError(400, "That file was exported by a different app.")
        if doc.get("version") and int(doc["version"]) > VERSION:
            raise HttpError(400, "That file was made by a newer version of this app.")
        raw_quizzes = doc.get("quizzes")
    elif "questions" in doc:
        raw_quizzes = [doc]                      # a single bare quiz object
    else:
        raise HttpError(400, "That file does not contain any quizzes.")

    if not isinstance(raw_quizzes, list) or not raw_quizzes:
        raise HttpError(400, "That file does not contain any quizzes.")
    if len(raw_quizzes) > MAX_QUIZZES_PER_FILE:
        raise HttpError(400, f"That file holds more than {MAX_QUIZZES_PER_FILE} quizzes.")

    cleaned = [_clean_quiz(q, i) for i, q in enumerate(raw_quizzes)]

    created, skipped = [], []
    for item in cleaned:
        try:
            assert_can_create(user)              # imports count against the quota
        except HttpError:
            skipped.append(item["title"])
            continue
        created.append(_insert(item, user))

    if not created:
        raise HttpError(402, "You have no free quiz slots, so nothing was imported.")
    return {"imported": len(created), "quizzes": created, "skipped": skipped}


def _insert(item, user):
    s = item["settings"] or {}

    def num(key, default, cast=int):
        try:
            return cast(s.get(key, default))
        except (TypeError, ValueError):
            return default

    cover = uploads.save_data_url(item["cover_path"]) if item["cover_path"] else None
    access = s.get("access") if s.get("access") in ("free", "paid") else "free"
    time_limit = s.get("time_limit_min")
    try:
        time_limit = int(time_limit) if time_limit else None
    except (TypeError, ValueError):
        time_limit = None

    mode = "speed" if s.get("scoring_mode") == "speed" else "points"
    qid = db.ex("""INSERT INTO quizzes(owner_id,title,description,cover_path,status,access,price,
                   currency,time_limit_min,attempts_allowed,shuffle_questions,shuffle_choices,
                   show_answers,one_per_page,pass_mark,scoring_mode,speed_max_points,
                   speed_floor_pct,question_seconds,proctor_enabled,proctor_max_warnings,
                   proctor_require_fullscreen,created_at,updated_at)
                   VALUES(?,?,?,?,'draft',?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (user["id"], item["title"], item["description"], cover, access,
                 num("price", 0, float), str(s.get("currency") or config.DEFAULT_CURRENCY)[:8],
                 None if mode == "speed" else time_limit, num("attempts_allowed", 1),
                 _as_bool(s.get("shuffle_questions")), _as_bool(s.get("shuffle_choices")),
                 1 if s.get("show_answers", True) else 0,
                 1 if (mode == "speed" or s.get("one_per_page", True)) else 0,
                 max(0, min(100, num("pass_mark", 60))), mode,
                 max(1, min(100000, num("speed_max_points", config.SPEED_MAX_POINTS))),
                 max(0, min(100, num("speed_floor_pct", config.SPEED_FLOOR_PCT))),
                 max(3, min(600, num("question_seconds", config.SPEED_QUESTION_SECONDS))),
                 1 if s.get("proctor_enabled") else 0,
                 max(0, min(50, num("proctor_max_warnings", config.PROCTOR_MAX_WARNINGS))),
                 0 if s.get("proctor_require_fullscreen") is False else 1,
                 db.now(), db.now())).lastrowid

    _save_questions(qid, item["questions"])
    db.audit(user["id"], "quiz.import", f"{item['title']} ({len(item['questions'])} questions)")
    return {"id": qid, "title": item["title"], "questions": len(item["questions"])}
