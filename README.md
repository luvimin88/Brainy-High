# Quiz App

A complete browser-based quiz platform that runs from this one folder.
**No `npm install`, no `pip install`, no database server** — just Python 3 and a single SQLite file.

---

## Start it

**macOS / Linux**

```
./start.sh
```

**Windows**

```
start.bat
```

Your browser opens at <http://localhost:8000>. That's the whole setup.

The only requirement is **Python 3.8 or newer**. macOS and most Linux distributions already have it.
On Windows, install it from [python.org](https://www.python.org/downloads/) and tick
*"Add Python to PATH"* during setup.

Options: `./start.sh --port 9000` to use a different port, `--no-browser` to skip opening the browser.

---

## First run

The first time you open the app you get a **setup wizard**. The account you create there is the
**superuser** — the only role that can assign roles to anyone else. Once it exists, `/#/setup`
closes permanently.

Write that password down. There is no email server, so there is no "forgot password" link — only
another admin can reset an account.

### Try it with demo data instead

```
python3 seed_demo.py --reset
```

This wipes the database and fills it with four quizzes, twelve students, a teacher, an admin and a
superuser, plus enough completed attempts that the leaderboards have something to show.
**Every demo account uses the password `demo1234`:**

| Account | Role |
|---|---|
| `super@demo.local` | Superuser — assigns roles |
| `admin@demo.local` | Admin — manages users |
| `teacher@demo.local` | Quiz Maker — owns the demo quizzes |
| `student1@demo.local` … `student12@demo.local` | Students |

Delete `data/quiz.db` any time to start over from an empty install.

---

## The four roles

| | Superuser | Admin | Quiz Maker | Student |
|---|:--:|:--:|:--:|:--:|
| Assign or change anyone's role | ✅ | — | — | — |
| Create, edit, deactivate, delete users | ✅ | ✅ | — | — |
| Reset another user's password | ✅ | ✅ | — | — |
| Create and edit own quizzes | ✅ | ✅ | ✅ | — |
| Edit **any** quiz | ✅ | — | — | — |
| Set a quiz paid, edit payment instructions | ✅ | ✅ | own | — |
| Approve or reject payments | ✅ | ✅ | own quizzes | — |
| Grade short answers | ✅ | ✅ | own quizzes | — |
| Set the quiz allowance and slot price | ✅ | ✅ | — | — |
| Approve requests for more quiz slots | ✅ | ✅ | — | — |
| Set the support email for sign-in help | ✅ | ✅ | — | — |
| Cap how many times a quiz may be taken | ✅ | ✅ | — | — |
| Monitor an exam and read its screen log | ✅ | own | own | — |
| Import and export quizzes as JSON | ✅ | ✅ | ✅ | — |
| Take quizzes, see own results | ✅ | ✅ | ✅ | ✅ |
| View all three leaderboards | ✅ | ✅ | ✅ | ✅ |
| Sign up without an invitation | — | — | ✅ | ✅ |

**Students and Quiz Makers sign themselves up** with an email address. Admins are created by the
superuser, or by promoting an existing account. The superuser cannot demote or delete themselves if
they are the last one left.

---

## Grade levels and age

The grade list runs **K2 → Grade 1–12 → College 1st–4th Year → Post Graduate** (18 levels). Students
pick one at sign-up; it drives the per-grade leaderboards and the admin filters. Edit
`GRADE_LEVELS` in `config.py` to match your school — removing a level does not delete anyone, it
just stops being offered.

**Age is optional everywhere.** Anyone can add it on sign-up or later in their profile, and leave
it blank forever without being nagged. It is visible only to the person themselves and to
admins/superusers — never to other students, never to quiz makers, and never on a leaderboard.

---

## Building quizzes

Three question types, mixable in one quiz:

- **Multiple choice** — 2 to 8 choices, one correct. **Each choice can carry its own image.**
- **True / False**
- **Short answer** — with a list of accepted answers

Every question can have an image, and images never break the layout: question images are contained
in a fixed-height box (click to zoom), and choice images render as uniform 120×120 thumbnails so
rows keep the same height whether or not an image is present. Upload anything — a 4000px-wide banner
or a narrow portrait strip — the browser resizes it to a sane size *before* it is uploaded.

Per-quiz settings: scoring mode (see below), time limit, attempts allowed, pass mark, shuffle
questions, shuffle choices, show or hide correct answers afterwards, one-question-per-page or
all-on-one-page.

The editor autosaves every 20 seconds and 1.5 seconds after you stop typing. Publishing runs a
validation pass first: no empty questions, no missing correct answers, no empty choices.

---

## Importing and exporting quizzes

Any quiz maker can move quizzes between installations — or just keep a backup — as JSON.

- **Export one quiz** from the editor's ⬇ Export button; **export everything you own** from
  *My quizzes → Export all*.
- **Images travel inside the file** as base64, so an exported quiz opens anywhere with nothing
  missing. A quiz with several photos may reach a few MB. Add `?images=0` to the export URL for a
  small text-only file instead.
- **Import** from *My quizzes → Import*. You get a preview of what is in the file before anything is
  created.

What comes across: title, description, cover, all questions and choices with their images, correct
answers, accepted short answers, explanations, points, and the quiz settings.

What does not, deliberately: **student attempts, scores, payment records and access grants.** An
export is a copy of the quiz, not of your class's history — so a file is safe to email to another
teacher.

Imported quizzes always arrive as **drafts owned by whoever imported them**, so nothing goes live
until it has been looked at. Each one uses a quiz slot; if the file holds more quizzes than the
importer has slots, the ones that fit are created and the rest are named in the message rather than
silently dropped.

The file format is plain, documented JSON — `{"format": "quizapp.quiz", "version": 1, "quizzes":
[…]}` — so it can be generated by a script if you have a question bank elsewhere. A bare single-quiz
object (just `title` and `questions`) imports too.

---

## Grading

MCQ and True/False score instantly. Short answers are matched against the accepted answers you
listed (whitespace-tolerant, and case-insensitive unless you say otherwise).

**Anything that doesn't match is not marked wrong — it goes to your Grading queue.** The student
sees a provisional score labelled *Pending review*, and that attempt stays off the leaderboards
until you rule on it. When you mark an answer correct you can tick *"add this wording to the
accepted answers"* so the same spelling grades itself next time.

---

## Leaderboards

Three boards, **visible to every signed-in user** — students, quiz makers and admins all see the
same rankings.

- **Per quiz** — ranked on each student's best attempt, ties broken by fastest time.
- **Per grade level** — ranked on the average of their best attempt across every quiz completed.
- **Global** — the same calculation, across all grade levels.

Rules that apply to all three:

- **Only students are ranked.** A teacher who takes their own quiz never appears on a board.
- **Attempts awaiting manual grading are excluded** until they are final.
- A student must complete **3 quizzes** before being publicly ranked (`LEADERBOARD_MIN_QUIZZES`).
  Below that they still see their own provisional standing.
- Every user has a **privacy toggle** in their profile. Turning it off removes them from the public
  boards while they keep seeing their own true rank — and their position never shifts anyone else's.
- Rankings are cached for 60 seconds, so a busy class does not hammer the database.

---

## Quiz allowances for teachers

Each Quiz Maker can hold a limited number of quizzes. When they hit the ceiling, the **New quiz**
button opens a paywall instead of creating one.

**Admins set the rules** under *Settings → Platform settings*:

- **Quizzes included by default** — applies to every teacher with no personal limit. Default 3.
  Set it to `0` to switch the whole quota system off.
- **Quizzes per paid pack** and **price per pack** — what one payment buys. Default 5 for PHP 299.
- **Payment instructions** — the text and optional QR code a teacher sees when they run out.

**How the count works:** it is how many quizzes a teacher *currently holds*, drafts included.
Deleting a quiz frees the slot again, so the limit behaves like a storage cap rather than a
lifetime quota.

**The flow when a teacher runs out:**

1. Their *My quizzes* page shows a progress strip — "3 of 3 quiz slots used" — and the New quiz
   button opens the slot paywall.
2. They pick how many packs they want, pay you outside the app, and submit the **reference number**
   with an optional receipt.
3. You review it under *Settings → Slot requests* and Approve or Reject. Approving raises that
   teacher's limit by the pack size (you can override the number on approval); rejecting sends them
   the reason so they can resubmit.

**Per-teacher overrides:** in *Users → Edit*, any admin can set an individual limit on a Quiz Maker.
Leave it blank to follow the platform default, or set `0` to give that one teacher no limit at all.
Admins and the superuser are never capped — the allowance applies to Quiz Makers only.

---

## Sign-in throttling

Schools sit behind one public IP, and a Cloudflare tunnel makes every request arrive from the same
address. So the throttle is built around **accounts, not addresses**:

- **Per account:** 8 failed sign-ins in 15 minutes pauses that one account. Nobody else is affected.
  An admin resetting the password lifts the pause immediately.
- **Per address:** 200 failed sign-ins in 5 minutes pauses that address. It exists only to slow a
  machine hammering the form; it is deliberately loose so a whole school on one IP never trips it.
- **Only failures count.** A morning of successful sign-ins uses nobody's allowance.
- **Sign-ups:** 60 new accounts per address per hour, so a class can register together.

When a limit is hit the message says which one and roughly how long to wait, and the response
carries a `Retry-After` header.

`TRUST_PROXY_HEADERS` (default `True`) makes the app read the caller's real address from
`CF-Connecting-IP` or `X-Forwarded-For`. Leave it on behind a tunnel or any reverse proxy. **Set it
to `False` if you expose the app directly to the internet**, where a client could forge those
headers to dodge the per-address limit.

---

## When someone cannot sign in

There is no mail server, so there is no automated password reset. Instead, after **three failed
sign-in attempts** the login screen shows a help panel with your support address and a button that
opens the person's own email app with the message already written — they add their name and send.

Set the address under *Settings → Sign-in help*, along with an optional note (office hours, what to
include). **Leave the address blank and the panel is hidden entirely**, falling back to a plain
"ask your teacher or administrator" message.

Requests arrive in your inbox from the person's own email account, which is what lets you confirm
it is really them before issuing a temporary password from *Users → Reset*.

---

## Scoring modes

Every quiz runs in one of two modes, chosen by its maker under *Quiz settings → Scoring mode*.

### Actual points
The original behaviour. Each question is worth the points its maker gave it — a hard question can
be worth 5 and an easy one 1 — and how long a student takes makes no difference to the score.
Use this for tests, homework and anything where accuracy is all that matters.

### Speed and accuracy
Every question is worth the same maximum (default **1000 points**), and that value falls in a
straight line the longer the student takes, down to a floor at the buzzer (default **50%**, so 500).
A wrong answer scores nothing however fast it was. Three numbers are configurable per quiz:

| Setting | Default | What it does |
|---|---|---|
| Points for an instant answer | 1000 | The maximum a question can be worth |
| Points still earned at the buzzer | 50% | The floor, so a slow correct answer is never worthless |
| Seconds per question | 20 | The countdown — **any question can override this individually** |

Answer instantly and get 1000; answer at the halfway mark and get 750; answer as the clock runs out
and get 500. Set the floor to 0 if you want a late answer to be worth nothing at all.

Speed mode changes how a quiz is taken: **one question at a time, each with its own countdown, and
no going back.** The overall quiz time limit does not apply and is hidden — two competing clocks
help nobody. A live badge shows what the current question is worth as the seconds tick away, and
the question auto-advances when the clock runs out.

Per-quiz leaderboards for a speed quiz rank on **points** and show them as such ("3,352 pts"); the
percentage is still stored underneath, so the grade and global leaderboards keep working across
both kinds of quiz. Short answers that need manual review are awarded on the speed they were
originally answered at, not on when the teacher got round to marking them.

**On trusting the clock:** the browser announces each question to the server as it appears, and the
server times the answer against its own clock — so a student editing the page cannot claim they
answered in zero seconds. The browser's own figure is only a fallback for a request that never
announced the question, and anything missing or unreadable is treated as the full countdown, which
awards the floor rather than the maximum. Network lag counts against the student by a few hundred
milliseconds; that is the trade for not trusting the client.

---

## Screen monitoring

Any quiz can be marked **monitored** by its maker. While the exam is open, the app records when the
student leaves the exam view, warns them each time, and submits the exam automatically once they
reach the limit.

### Read this before you rely on it

A web page can only see **its own tab**. It knows when that tab loses focus, is hidden, or leaves
fullscreen. It does **not** know:

- what is on a second monitor, or even reliably that one exists
- that a phone, tablet or another computer is sitting beside the keyboard
- that an app is open next to the browser if it never takes focus
- anything at all about the room, the camera or the microphone

So this is **deterrence and an evidence trail, not supervision.** A student who reads notes on their
phone leaves no trace whatsoever. Treat a clean log as "nothing was detected", never as "no cheating
happened", and treat warnings as a prompt to ask a question rather than proof of anything.

### What is recorded

| Event | Counts as a warning? |
|---|---|
| Switched tab, window or app | ✅ if away for 2 seconds or more |
| Minimised the window or locked the screen | ✅ same |
| Left fullscreen | ✅ when fullscreen is required |
| Copied, pasted, or opened the right-click menu | logged only |
| Extended display detected at start | logged only (Chrome and Edge only) |
| Accepted the notice, started, auto-submitted | logged only |

Brief flicks under two seconds are logged but never counted — an OS notification should not cost a
student their exam. Two listeners firing for one action (a tab switch fires both *blur* and
*hidden*) only ever costs one warning.

### The student's experience

Before starting, they must accept a notice that says plainly what is recorded and what happens at
the limit. A live badge sits above the exam — *"Monitored · 1 of 3 warnings used"* — and each strike
raises a full-screen warning telling them how many they have left. On the last one the exam is
submitted and graded as it stands.

### Settings (per quiz, in the editor)

- **Monitor this exam** — off by default; every existing quiz stays unmonitored after an upgrade.
- **Times they may leave the screen** — default 3. With 3, they get two warnings and the exam ends
  on the third. **Set 0 to log everything without ever ending an exam** — useful if you want the
  evidence without the punishment.
- **Require fullscreen** — the exam asks for fullscreen at the start, and leaving it counts.

### Where to read the log

**Screen logs** in the top navigation — visible to quiz makers, admins and the superuser. It lists
every monitored quiz with how many attempts drew a warning, and opens into a per-quiz report:
each attempt with its warning count, whether it was auto-submitted, and a **View log** button
showing the event-by-event detail with timestamps and how long the student was away each time.

Two other routes to the same thing: *Analytics → 👁 Screen log*, and the quiz page's
**👁 Screen log** button. A student's individual result also carries a collapsible screen log when
a teacher or admin opens it.

Who can read what:

| | Own quizzes | Anyone's quizzes |
|---|---|---|
| Quiz Maker | full log | — |
| Admin | full log | full log (read-only — they still cannot edit the quiz) |
| Superuser | full log | full log |
| Student | their own warning count only, never the event list | — |

---

## How many times a quiz may be taken

Admins set a platform ceiling under *Settings → Attempts per quiz* (default **3**). Quiz makers set
their own **attempts allowed** on each quiz, and **the tighter of the two always wins** — a maker can
be stricter than the platform, never looser. Set the ceiling to `0` to remove it and let each quiz
decide for itself.

Every quiz card shows the student where they stand — *"Attempts: 2 of 3 used"* — and the quiz page
repeats it as a badge. Makers see the effective number on their own cards, marked *(admin cap)* when
the platform ceiling is what is actually binding.

---

## Paid quizzes

There is no payment gateway and no card data — money moves outside the app.

1. A Quiz Maker marks a quiz **paid**, sets a price, and writes the **payment instructions**
   (GCash number, bank details, whatever you use) in a modal. A QR code or screenshot can be
   attached. Instructions can be set per quiz, or once as an account-wide default.
2. A student taps the lock, reads the instructions, pays, and submits their **reference number**
   (plus an optional receipt screenshot).
3. The Quiz Maker sees it under **Payments** and clicks Approve or Reject. Approving unlocks that
   quiz for that student; rejecting sends them the reason so they can try again.

---

## Publishing it on a domain

The app is built to run identically on localhost and behind a tunnel — no code changes.

```
./start.sh          # terminal 1
./tunnel.sh         # terminal 2  -> gives you a public https URL
```

`tunnel.sh` uses **cloudflared**, a single downloaded binary (not a package install) from
[Cloudflare's downloads page](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/).
Running it with no arguments gives you an instant `*.trycloudflare.com` address. To use your own
domain, the commented block at the bottom of `tunnel.sh` has the four commands for a named tunnel.

**Before you expose it publicly, know what you are turning on.** The app already enforces
CSRF tokens on every write, rate-limits sign-in, marks cookies `Secure` over HTTPS, hashes passwords
with PBKDF2 (200,000 iterations) and checks every permission on the server rather than trusting the
UI. But a public URL means anyone can reach your sign-up page. Two things worth deciding
deliberately:

- **Sign-up is open.** Anyone with the link can register as a Student or Quiz Maker. There is no
  email verification, because there is no mail server — a fake address works.
- **Leaderboards show student display names** to every signed-in user. Not to anonymous visitors,
  but "signed in" is a low bar on a public URL. The privacy toggle exists for exactly this.

---

## Backup, restore, move

Everything lives in `data/`:

```
data/quiz.db      accounts, quizzes, attempts, payments
data/uploads/     every image
data/secret.key   session signing key
```

**Copy the whole app folder and you have copied the entire system** — users, quizzes, images,
results and all. Stop the server first so SQLite finishes writing. To restore, copy it back.

---

## Configuration

Most of this is editable in the app under **Settings** once it is running — `config.py` only
supplies the values a brand-new database starts with. Anything you change in Settings is stored in
the database and survives restarts.

| Setting | Default | What it does |
|---|---|---|
| `PORT` | `8000` | Port to serve on |
| `GRADE_LEVELS` | Grade 7–12 | The grade dropdown and the per-grade leaderboards |
| `LEADERBOARD_MIN_QUIZZES` | `3` | Quizzes needed before a student is publicly ranked |
| `LEADERBOARD_CACHE_SECONDS` | `60` | How long rankings are cached |
| `SESSION_DAYS` | `30` | How long a sign-in lasts |
| `MIN_PASSWORD_LENGTH` | `8` | |
| `LOGIN_MAX_FAILURES_PER_ACCOUNT` | `8` per 15 min | Failed sign-ins before one account pauses |
| `LOGIN_MAX_FAILURES_PER_IP` | `200` per 5 min | Failed sign-ins from one address before it pauses |
| `SIGNUP_MAX_PER_IP` | `60` per hour | New accounts from one address |
| `TRUST_PROXY_HEADERS` | `True` | Read the caller's address from `CF-Connecting-IP` / `X-Forwarded-For` |
| `MAX_UPLOAD_BYTES` | 2 MB | Size cap after the browser resizes |
| `DEFAULT_CURRENCY` | `PHP` | Editable per quiz |
| `DEFAULT_MAKER_QUIZ_LIMIT` | `3` | Starting quiz allowance for teachers — after first run, change it in Settings instead |
| `DEFAULT_SLOT_PACK_SIZE` | `5` | Quizzes granted per approved payment |
| `DEFAULT_SLOT_PACK_PRICE` | `299` | Price of one pack |
| `DEFAULT_SUPPORT_EMAIL` | blank | Sign-in help address — normally set in Settings |
| `DEFAULT_MAX_ATTEMPTS_PER_QUIZ` | `3` | Platform ceiling on attempts — after first run, change it in Settings |
| `SPEED_MAX_POINTS` | `1000` | Speed mode: points for an instant answer, per quiz thereafter |
| `SPEED_FLOOR_PCT` | `50` | Speed mode: share still earned at the buzzer |
| `SPEED_QUESTION_SECONDS` | `20` | Speed mode: default countdown per question |
| `PROCTOR_MAX_WARNINGS` | `3` | Monitoring: default limit for a newly monitored quiz |
| `PROCTOR_GRACE_MS` | `2000` | Monitoring: leaving for less than this is logged, not counted |
| `MIN_AGE` / `MAX_AGE` | `3` / `120` | Bounds on the optional age field |
| `MAX_IMPORT_BYTES` | 32 MB | Largest quiz file that may be imported |
| `REQUIRE_EMAIL_VERIFICATION` | `False` | The schema supports it; turning it on needs an SMTP sender you would have to write |

---

## How it is built

```
server.py            HTTP routing, static files, CSRF, sessions   (stdlib only)
config.py            everything tunable
app/
  db.py              schema, the two leaderboard views, helpers
  auth.py            PBKDF2 passwords, sessions, rate limiting, permissions
  api_users.py       setup, sign-up, login, profile, user admin
  api_quizzes.py     quiz + question CRUD, publish validation, analytics
  api_attempts.py    taking quizzes, auto-grading, the review queue
  api_leaderboards.py all three boards, with the 60s cache
  api_payments.py    instructions, submissions, approvals, access grants
  api_settings.py    platform settings, quiz allowances, slot requests, attempt cap
  api_transfer.py    quiz import and export
  uploads.py         image ingest and safe serving
web/
  index.html         the whole shell
  css/app.css        design tokens, light + dark, responsive to 360px
  js/                vanilla ES modules — no framework, no build step
data/                created on first run
```

Some notes on the choices, in case you want to change them:

- **Images are resized in the browser** with a `<canvas>` before upload and posted as a data URL.
  That is why there is no Pillow dependency, and why a 12-megapixel phone photo becomes a 200 KB
  upload instead of failing.
- **Leaderboards are SQL views, not a scores table.** Nothing can drift out of sync with the
  attempts it is derived from.
- **Every permission is checked server-side.** Hiding a nav link is a convenience, never the control.
- One SQLite connection per thread, WAL mode on, foreign keys on with cascading deletes.
- **Settings live in a `settings` table, not in `config.py`,** so an admin can change the allowance
  or support address without touching a file or restarting anything.
- **Schema changes migrate in place.** Upgrading an installation that already has data adds the new
  columns and tables on the next start; nothing is lost and nothing needs re-seeding.
- **Admins get read-only oversight.** They can open analytics, results and screen logs for any
  quiz, but editing, deleting and exporting stay with the owner and the superuser. Before this,
  an admin who owned no quizzes could not see a single log.
- **Exports carry no student data.** The export builder walks quizzes, questions and choices only —
  there is no code path that could put an attempt or an email address in the file.
- **Speed timings are measured server-side.** `/api/attempts/:id/seen` stamps when a question was
  served; the award is computed from that stamp, not from a number the browser sends.
- **The monitoring limit is enforced by the server, not the page.** The strike count lives on the
  attempt row; when it reaches the limit the server grades and closes the attempt itself, so a
  student who blocks the JavaScript or ignores the overlay still cannot keep answering.

---

## Troubleshooting

**"Python was not found" on Windows** — reinstall Python and tick *Add Python to PATH*, or run
`py -3 server.py` directly.

**Port already in use** — `./start.sh --port 8080`.

**The browser did not open** — go to <http://localhost:8000> yourself; the server is running.

**"Too many failed sign-ins for this account"** — that account has had 8 failed attempts in 15
minutes. Wait it out, or have an admin reset the password from *Users → Reset*, which clears the
pause at once. Other people are unaffected.

**"Too many failed sign-ins from this network"** — 200 failures from one address in 5 minutes. That
is either a genuine attack or a script; check who is on that connection. Raise
`LOGIN_MAX_FAILURES_PER_IP` in `config.py` if a very large site legitimately exceeds it.

**Forgot the superuser password** — any admin can reset it from the Users screen. If no one can sign
in at all, delete `data/quiz.db` and start over (this erases everything).

**The "Open email draft" button does nothing** — that person's browser has no email app associated
with `mailto:` links. The address is shown above the button and the *Copy address* button still
works, so they can paste it into webmail.

**A teacher says they cannot create quizzes** — check *Users → Edit* for their personal limit, or
raise the default under *Settings*. Deleting one of their old quizzes also frees a slot immediately.

**A quiz says fewer attempts than the maker set** — the platform ceiling under *Settings* is lower
than the quiz's own setting, and the tighter one wins. The maker's card shows *(admin cap)* when
that is what is happening.

**A student was auto-submitted unfairly** — open their screen log; it shows how long they were away
each time. Raise the limit, or set it to 0 to log without ending exams. There is no way to reopen a
closed attempt, but you can let them take it again if the quiz allows more attempts.

**Nothing appears in the screen log** — monitoring is off for that quiz, or the attempts predate you
turning it on. Existing attempts are never back-filled. If the whole **Screen logs** page is empty,
no quiz has monitoring switched on yet.

**I am an admin and I see no quizzes under My quizzes** — that page only shows quizzes you own, and
admins normally own none. Use **Screen logs** for monitoring and open any quiz from **Quizzes** for
its analytics; both work across every teacher's quizzes.

**A speed-mode score looks lower than expected** — the clock starts when the question appears, and
network round trips count. On a slow connection students lose a few hundred milliseconds per
question; raise the seconds-per-question or the floor percentage to soften it.

**An import fails with "larger than 32 MB"** — the file's images are too big in total. Re-export it
with `?images=0` and re-upload the pictures by hand, or split the file into fewer quizzes.

**Images do not appear** — check that `data/uploads/` came along with `data/quiz.db`; the database
stores paths, not the image bytes.
