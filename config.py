"""Configuration for the Quiz App. Edit values here; no other file needs changing."""
import os

HOST = "0.0.0.0"
PORT = 8000

# Open the browser automatically when start.sh / start.bat runs.
OPEN_BROWSER = True

# Grade levels offered to students at sign-up, and the per-grade leaderboards.
# Edit freely - removing a level does not delete anyone, it just stops being offered.
GRADE_LEVELS = (
    ["K2"]
    + [f"Grade {n}" for n in range(1, 13)]
    + ["College 1st Year", "College 2nd Year", "College 3rd Year", "College 4th Year"]
    + ["Post Graduate"]
)

# Age is optional everywhere; these only bound what may be typed.
MIN_AGE = 3
MAX_AGE = 120

# Leaderboards
LEADERBOARD_MIN_QUIZZES = 3     # quizzes needed before a student is publicly ranked
LEADERBOARD_TOP_N = 50          # rows shown per page
LEADERBOARD_CACHE_SECONDS = 60  # in-memory cache TTL

# Speed-and-accuracy mode defaults. Quiz makers can change all of these per quiz.
SPEED_MAX_POINTS = 1000     # points for an instant correct answer
SPEED_FLOOR_PCT = 50        # share of those points still earned at the buzzer
SPEED_QUESTION_SECONDS = 20 # countdown per question

# Screen monitoring defaults for proctored quizzes. A browser can only see its own
# tab: focus, visibility and fullscreen. It cannot see a second monitor's contents,
# another device, or an app that never steals focus. Treat this as deterrence and
# evidence, not as supervision.
PROCTOR_MAX_WARNINGS = 3      # strikes allowed; the last one submits the exam
PROCTOR_GRACE_MS = 2000       # leaving for less than this is logged but not counted

# Platform ceiling on how many times a student may take any one quiz.
# 0 = no ceiling (each quiz keeps whatever its maker set). Editable in Settings.
DEFAULT_MAX_ATTEMPTS_PER_QUIZ = 3

# Accounts
REQUIRE_EMAIL_VERIFICATION = False   # no SMTP dependency; schema is ready if you turn this on
SESSION_DAYS = 30
MIN_PASSWORD_LENGTH = 8
# Sign-in throttling.
#
# A whole school usually shares one public IP, and behind a Cloudflare tunnel every
# request can arrive from the same address. So the real protection is per ACCOUNT -
# a locked account never stops anyone else signing in - and the per-IP ceiling is
# only there to slow a machine hammering the login form. Only FAILED sign-ins count.
LOGIN_MAX_FAILURES_PER_ACCOUNT = 8      # failures before one account is paused
LOGIN_ACCOUNT_WINDOW_SECONDS = 900      # 15 minutes
LOGIN_MAX_FAILURES_PER_IP = 200         # failures from one address before it is paused
LOGIN_IP_WINDOW_SECONDS = 300           # 5 minutes
SIGNUP_MAX_PER_IP = 60                  # new accounts from one address per window
SIGNUP_WINDOW_SECONDS = 3600            # 1 hour - a whole class registers at once

# Take the caller's address from CF-Connecting-IP / X-Forwarded-For when present.
# True is right behind a Cloudflare tunnel or any reverse proxy. Set False if the app
# is exposed directly to the internet, where a client could forge those headers.
TRUST_PROXY_HEADERS = True

# Uploads
MAX_UPLOAD_BYTES = 2 * 1024 * 1024      # 2 MB per image, after client-side resize
MAX_IMPORT_BYTES = 32 * 1024 * 1024     # a whole quiz bundle, images included
ALLOWED_IMAGE_TYPES = {"image/jpeg": ".jpg", "image/png": ".png",
                       "image/webp": ".webp", "image/gif": ".gif"}

# Quiz Maker quota - initial values, editable later in the app under Settings
DEFAULT_MAKER_QUIZ_LIMIT = 3     # quizzes a Quiz Maker may hold; 0 = unlimited
DEFAULT_SLOT_PACK_SIZE = 5       # extra quizzes granted per approved payment
DEFAULT_SLOT_PACK_PRICE = 299    # price of one pack

# Sign-in help - where users are told to write when they cannot get in.
# Set this from Settings once the app is running; blank hides the help panel.
DEFAULT_SUPPORT_EMAIL = ""

# Money
DEFAULT_CURRENCY = "PHP"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
UPLOAD_DIR = os.path.join(DATA_DIR, "uploads")
WEB_DIR = os.path.join(BASE_DIR, "web")
DB_PATH = os.path.join(DATA_DIR, "quiz.db")
SECRET_PATH = os.path.join(DATA_DIR, "secret.key")
