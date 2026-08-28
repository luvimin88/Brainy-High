"""SQLite connection, schema and views. Stdlib only."""
import os, sqlite3, threading, time
import config

_local = threading.local()

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  display_name TEXT NOT NULL,
  email TEXT NOT NULL UNIQUE COLLATE NOCASE,
  pw_hash TEXT NOT NULL,
  pw_salt TEXT NOT NULL,
  role TEXT NOT NULL CHECK(role IN ('superuser','admin','maker','student')),
  grade_level TEXT,
  is_active INTEGER NOT NULL DEFAULT 1,
  show_on_leaderboard INTEGER NOT NULL DEFAULT 1,
  email_verified INTEGER NOT NULL DEFAULT 0,
  must_change_pw INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  last_login_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_users_grade ON users(grade_level);

CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  csrf TEXT NOT NULL,
  created_at TEXT NOT NULL,
  expires_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS quizzes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  owner_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
  title TEXT NOT NULL,
  description TEXT DEFAULT '',
  cover_path TEXT,
  status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','published')),
  access TEXT NOT NULL DEFAULT 'free' CHECK(access IN ('free','paid')),
  price REAL DEFAULT 0,
  currency TEXT DEFAULT 'PHP',
  time_limit_min INTEGER,
  attempts_allowed INTEGER DEFAULT 1,
  shuffle_questions INTEGER DEFAULT 0,
  shuffle_choices INTEGER DEFAULT 0,
  show_answers INTEGER DEFAULT 1,
  one_per_page INTEGER DEFAULT 1,
  pass_mark INTEGER DEFAULT 60,
  scoring_mode TEXT NOT NULL DEFAULT 'points'
     CHECK(scoring_mode IN ('points','speed')),
  speed_max_points INTEGER NOT NULL DEFAULT 1000,
  speed_floor_pct INTEGER NOT NULL DEFAULT 50,
  question_seconds INTEGER NOT NULL DEFAULT 20,
  proctor_enabled INTEGER NOT NULL DEFAULT 0,
  proctor_max_warnings INTEGER NOT NULL DEFAULT 3,
  proctor_require_fullscreen INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_quizzes_owner ON quizzes(owner_id);

CREATE TABLE IF NOT EXISTS questions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  quiz_id INTEGER NOT NULL REFERENCES quizzes(id) ON DELETE CASCADE,
  qtype TEXT NOT NULL CHECK(qtype IN ('mcq','tf','short')),
  prompt TEXT NOT NULL DEFAULT '',
  image_path TEXT,
  points REAL NOT NULL DEFAULT 1,
  explanation TEXT DEFAULT '',
  position INTEGER NOT NULL DEFAULT 0,
  case_sensitive INTEGER DEFAULT 0,
  ignore_ws INTEGER DEFAULT 1,
  accepted_answers TEXT DEFAULT '[]',
  seconds INTEGER                       -- speed mode: overrides the quiz default
);
CREATE INDEX IF NOT EXISTS ix_questions_quiz ON questions(quiz_id);

CREATE TABLE IF NOT EXISTS choices (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  question_id INTEGER NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
  text TEXT DEFAULT '',
  image_path TEXT,
  is_correct INTEGER NOT NULL DEFAULT 0,
  position INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_choices_q ON choices(question_id);

CREATE TABLE IF NOT EXISTS attempts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  quiz_id INTEGER NOT NULL REFERENCES quizzes(id) ON DELETE CASCADE,
  user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
  started_at TEXT NOT NULL,
  submitted_at TEXT,
  duration_sec INTEGER,
  score_points REAL DEFAULT 0,
  max_points REAL DEFAULT 0,
  score_pct REAL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'in_progress'
     CHECK(status IN ('in_progress','pending_review','graded')),
  violations INTEGER NOT NULL DEFAULT 0,
  auto_submitted INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_attempts_user ON attempts(user_id);
CREATE INDEX IF NOT EXISTS ix_attempts_board ON attempts(quiz_id, user_id, score_pct);

CREATE TABLE IF NOT EXISTS answers (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  attempt_id INTEGER NOT NULL REFERENCES attempts(id) ON DELETE CASCADE,
  question_id INTEGER NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
  choice_id INTEGER,
  text_answer TEXT,
  is_correct INTEGER,
  awarded_points REAL DEFAULT 0,
  answered_ms INTEGER,                  -- speed mode: how long this answer took
  shown_at REAL,                        -- server clock when the question was served
  UNIQUE(attempt_id, question_id)
);

-- One row per monitoring event during an attempt. `counted` marks the ones that
-- cost the student a strike; the rest are context for whoever reads the log.
CREATE TABLE IF NOT EXISTS attempt_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  attempt_id INTEGER NOT NULL REFERENCES attempts(id) ON DELETE CASCADE,
  kind TEXT NOT NULL,
  detail TEXT DEFAULT '',
  away_ms INTEGER,
  counted INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_events_attempt ON attempt_events(attempt_id);

CREATE TABLE IF NOT EXISTS payment_settings (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  quiz_id INTEGER REFERENCES quizzes(id) ON DELETE CASCADE,
  instructions TEXT DEFAULT '',
  qr_path TEXT,
  updated_at TEXT NOT NULL,
  UNIQUE(owner_id, quiz_id)
);

CREATE TABLE IF NOT EXISTS payment_requests (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  quiz_id INTEGER NOT NULL REFERENCES quizzes(id) ON DELETE CASCADE,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  reference_no TEXT NOT NULL,
  amount REAL,
  receipt_path TEXT,
  note TEXT DEFAULT '',
  status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','approved','rejected')),
  reject_reason TEXT DEFAULT '',
  reviewed_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
  reviewed_at TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS access_grants (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  quiz_id INTEGER NOT NULL REFERENCES quizzes(id) ON DELETE CASCADE,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  granted_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
  granted_at TEXT NOT NULL,
  expires_at TEXT,
  revoked INTEGER NOT NULL DEFAULT 0,
  UNIQUE(quiz_id, user_id)
);

CREATE TABLE IF NOT EXISTS email_tokens (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  token TEXT NOT NULL,
  purpose TEXT NOT NULL,
  expires_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

-- A Quiz Maker asking to raise their quiz limit, with proof of payment.
CREATE TABLE IF NOT EXISTS quota_requests (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  packs INTEGER NOT NULL DEFAULT 1,
  reference_no TEXT NOT NULL,
  amount REAL,
  receipt_path TEXT,
  note TEXT DEFAULT '',
  status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','approved','rejected')),
  slots_granted INTEGER,
  reject_reason TEXT DEFAULT '',
  reviewed_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
  reviewed_at TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  actor_id INTEGER,
  action TEXT NOT NULL,
  detail TEXT DEFAULT '',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notifications (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  body TEXT NOT NULL,
  link TEXT DEFAULT '',
  is_read INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);

CREATE VIEW IF NOT EXISTS v_best_attempts AS
SELECT a.user_id, a.quiz_id,
       MAX(a.score_pct) AS best_pct,
       (SELECT b.duration_sec FROM attempts b
         WHERE b.user_id=a.user_id AND b.quiz_id=a.quiz_id AND b.status='graded'
         ORDER BY b.score_pct DESC, b.duration_sec ASC, b.submitted_at ASC LIMIT 1) AS duration_sec,
       (SELECT b.score_points FROM attempts b
         WHERE b.user_id=a.user_id AND b.quiz_id=a.quiz_id AND b.status='graded'
         ORDER BY b.score_pct DESC, b.duration_sec ASC, b.submitted_at ASC LIMIT 1) AS points,
       (SELECT b.submitted_at FROM attempts b
         WHERE b.user_id=a.user_id AND b.quiz_id=a.quiz_id AND b.status='graded'
         ORDER BY b.score_pct DESC, b.duration_sec ASC, b.submitted_at ASC LIMIT 1) AS submitted_at
FROM attempts a
WHERE a.status='graded' AND a.user_id IS NOT NULL
GROUP BY a.user_id, a.quiz_id;

CREATE VIEW IF NOT EXISTS v_student_standing AS
SELECT u.id AS user_id, u.display_name, u.grade_level, u.show_on_leaderboard,
       ROUND(AVG(v.best_pct), 2) AS avg_pct,
       COUNT(v.quiz_id) AS quizzes_completed,
       ROUND(SUM(v.points), 2) AS total_points
FROM users u JOIN v_best_attempts v ON v.user_id = u.id
WHERE u.role='student' AND u.is_active=1
GROUP BY u.id;
"""


def connect():
    con = getattr(_local, "con", None)
    if con is None:
        os.makedirs(config.DATA_DIR, exist_ok=True)
        os.makedirs(config.UPLOAD_DIR, exist_ok=True)
        con = sqlite3.connect(config.DB_PATH, timeout=15)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        _local.con = con
    return con


# Columns added after the first release. Existing databases are upgraded in place
# so an installation that already has data keeps it.
MIGRATIONS = [
    ("users", "quiz_limit", "INTEGER"),
    ("users", "age", "INTEGER"),
    ("quizzes", "scoring_mode", "TEXT NOT NULL DEFAULT 'points'"),
    ("quizzes", "speed_max_points", "INTEGER NOT NULL DEFAULT 1000"),
    ("quizzes", "speed_floor_pct", "INTEGER NOT NULL DEFAULT 50"),
    ("quizzes", "question_seconds", "INTEGER NOT NULL DEFAULT 20"),
    ("questions", "seconds", "INTEGER"),
    ("answers", "answered_ms", "INTEGER"),
    ("answers", "shown_at", "REAL"),
    ("quizzes", "proctor_enabled", "INTEGER NOT NULL DEFAULT 0"),
    ("quizzes", "proctor_max_warnings", "INTEGER NOT NULL DEFAULT 3"),
    ("quizzes", "proctor_require_fullscreen", "INTEGER NOT NULL DEFAULT 1"),
    ("attempts", "violations", "INTEGER NOT NULL DEFAULT 0"),
    ("attempts", "auto_submitted", "INTEGER NOT NULL DEFAULT 0"),
]


def _migrate(con):
    for table, column, decl in MIGRATIONS:
        cols = [r["name"] for r in con.execute(f"PRAGMA table_info({table})")]
        if column not in cols:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")


def init():
    con = connect()
    con.executescript(SCHEMA)
    _migrate(con)
    con.commit()
    seed_settings()


DEFAULT_SETTINGS = {
    "maker_quiz_limit": lambda: str(config.DEFAULT_MAKER_QUIZ_LIMIT),
    "slot_pack_size": lambda: str(config.DEFAULT_SLOT_PACK_SIZE),
    "slot_pack_price": lambda: str(config.DEFAULT_SLOT_PACK_PRICE),
    "quota_instructions": lambda: "",
    "quota_qr_path": lambda: "",
    "support_email": lambda: config.DEFAULT_SUPPORT_EMAIL,
    "support_note": lambda: "",
    "max_attempts_per_quiz": lambda: str(config.DEFAULT_MAX_ATTEMPTS_PER_QUIZ),
}


def seed_settings():
    for key, default in DEFAULT_SETTINGS.items():
        if q1("SELECT 1 FROM settings WHERE key=?", (key,)) is None:
            ex("INSERT INTO settings(key,value,updated_at) VALUES(?,?,?)",
               (key, default(), now()))


def setting(key, default=""):
    row = q1("SELECT value FROM settings WHERE key=?", (key,))
    return row["value"] if row else default


def setting_int(key, default=0):
    try:
        return int(float(setting(key, default)))
    except (TypeError, ValueError):
        return default


def set_setting(key, value):
    ex("""INSERT INTO settings(key,value,updated_at) VALUES(?,?,?)
          ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at""",
       (key, "" if value is None else str(value), now()))


def q(sql, args=()):
    return connect().execute(sql, args).fetchall()


def q1(sql, args=()):
    return connect().execute(sql, args).fetchone()


def ex(sql, args=()):
    con = connect()
    cur = con.execute(sql, args)
    con.commit()
    return cur


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def audit(actor_id, action, detail=""):
    ex("INSERT INTO audit_log(actor_id,action,detail,created_at) VALUES(?,?,?,?)",
       (actor_id, action, detail, now()))


def notify(user_id, body, link=""):
    ex("INSERT INTO notifications(user_id,body,link,created_at) VALUES(?,?,?,?)",
       (user_id, body, link, now()))


def has_superuser():
    return q1("SELECT 1 FROM users WHERE role='superuser' LIMIT 1") is not None
