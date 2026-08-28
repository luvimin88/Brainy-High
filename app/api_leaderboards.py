"""Per-quiz, per-grade and global leaderboards.

Ranks are computed over every eligible student — including those who have hidden
themselves — so a hidden student never shifts anyone else's position. Hidden rows are
stripped on the way out, except the viewer's own.
"""
import threading, time
import config
from app import db
from app.auth import HttpError, require

_cache = {}
_lock = threading.Lock()


def _cached(key, builder):
    now = time.time()
    with _lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < config.LEADERBOARD_CACHE_SECONDS:
            return hit[1]
    rows = builder()
    with _lock:
        _cache[key] = (now, rows)
        if len(_cache) > 200:
            for k, v in list(_cache.items()):
                if now - v[0] > config.LEADERBOARD_CACHE_SECONDS:
                    _cache.pop(k, None)
    return rows


def invalidate():
    with _lock:
        _cache.clear()


def _rank(rows, sort_key):
    """Assigns 1..n after sorting; ties share nothing, order is deterministic."""
    ordered = sorted(rows, key=sort_key)
    for i, r in enumerate(ordered, 1):
        r["rank"] = i
    return ordered


def _quiz_rows(quiz_id):
    rows = db.q("""SELECT v.user_id, v.best_pct, v.duration_sec, v.points, v.submitted_at,
                          u.display_name, u.grade_level, u.show_on_leaderboard
                   FROM v_best_attempts v JOIN users u ON u.id = v.user_id
                   WHERE v.quiz_id=? AND u.role='student' AND u.is_active=1""", (quiz_id,))
    out = [dict(r) for r in rows]
    return _rank(out, lambda r: (-r["best_pct"], r["duration_sec"] or 10 ** 9,
                                 r["submitted_at"] or ""))


def _standing_rows(grade=None):
    sql = "SELECT * FROM v_student_standing"
    args = ()
    if grade:
        sql += " WHERE grade_level=?"
        args = (grade,)
    out = [dict(r) for r in db.q(sql, args)]
    return _rank(out, lambda r: (-r["avg_pct"], -r["quizzes_completed"], r["display_name"] or ""))


def _shape(rows, viewer_id, ranked_only=False):
    """Split into the public list plus the viewer's own row.

    A student below the minimum-quizzes threshold is not ranked publicly, but still
    gets their own provisional row back so the board is never a dead end for them.
    """
    minq = config.LEADERBOARD_MIN_QUIZZES
    eligible = [r for r in rows
                if not ranked_only or r.get("quizzes_completed", 0) >= minq]
    eligible = _rank(eligible, lambda r: r["rank"])          # renumber after the cut
    me = next((dict(r) for r in eligible if r["user_id"] == viewer_id), None)
    if me:
        me["hidden"] = not me["show_on_leaderboard"]
        me["provisional"] = False
    else:
        raw = next((dict(r) for r in rows if r["user_id"] == viewer_id), None)
        if raw:
            raw["hidden"] = not raw["show_on_leaderboard"]
            raw["provisional"] = True
            raw["rank"] = None
            raw["needed"] = max(0, minq - raw.get("quizzes_completed", 0))
            me = raw
    public = [r for r in eligible if r["show_on_leaderboard"]][:config.LEADERBOARD_TOP_N]
    return {"rows": public, "total": len(eligible),
            "hidden_count": sum(1 for r in eligible if not r["show_on_leaderboard"]),
            "me": me, "min_quizzes": minq}


def quiz_board(ctx, qid):
    user = require(ctx.user)
    quiz = db.q1("""SELECT id,title,pass_mark,scoring_mode,speed_max_points
                    FROM quizzes WHERE id=?""", (int(qid),))
    if not quiz:
        raise HttpError(404, "Quiz not found.")
    rows = _cached(f"quiz:{qid}", lambda: _quiz_rows(int(qid)))
    data = _shape(rows, user["id"])
    data["quiz"] = dict(quiz)
    data["pending"] = db.q1("""SELECT COUNT(*) c FROM attempts
                               WHERE quiz_id=? AND user_id=? AND status='pending_review'""",
                            (int(qid), user["id"]))["c"]
    return data


def grade_board(ctx):
    user = require(ctx.user)
    grade = ctx.query.get("grade") or user["grade_level"] or (
        config.GRADE_LEVELS[0] if config.GRADE_LEVELS else None)
    if grade not in config.GRADE_LEVELS:
        raise HttpError(400, "Unknown grade level.")
    rows = _cached(f"grade:{grade}", lambda: _standing_rows(grade))
    data = _shape(rows, user["id"], ranked_only=True)
    data["grade"] = grade
    data["grade_levels"] = config.GRADE_LEVELS
    return data


def global_board(ctx):
    user = require(ctx.user)
    rows = _cached("global", lambda: _standing_rows(None))
    data = _shape(rows, user["id"], ranked_only=True)
    data["grade_levels"] = config.GRADE_LEVELS
    return data
