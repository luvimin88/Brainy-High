#!/usr/bin/env python3
"""Creates demo accounts, quizzes and results so the app is explorable immediately.

    python3 seed_demo.py            # add demo data
    python3 seed_demo.py --reset    # wipe the database first

Every demo account uses the password:  demo1234
"""
import os, random, struct, sys, uuid, zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config
from app import db, auth
from app.api_attempts import _grade

PW = "demo1234"


def png(w, h, rgb, stripe=None):
    """A tiny solid-colour PNG (with an optional stripe) - no image library needed."""
    rows = b""
    for y in range(h):
        row = b""
        for x in range(w):
            c = stripe if stripe and ((x // 40) + (y // 40)) % 2 == 0 else rgb
            row += bytes(c)
        rows += b"\x00" + row

    def chunk(tag, data):
        c = tag + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 6))
            + chunk(b"IEND", b""))


def save_png(w, h, rgb, stripe=None):
    os.makedirs(config.UPLOAD_DIR, exist_ok=True)
    name = uuid.uuid4().hex + ".png"
    with open(os.path.join(config.UPLOAD_DIR, name), "wb") as fh:
        fh.write(png(w, h, rgb, stripe))
    return "uploads/" + name


def user(name, email, role, grade=None, age=None):
    row = db.q1("SELECT * FROM users WHERE email=?", (email,))
    if row:
        return row["id"]
    h, s = auth.hash_password(PW)
    return db.ex("""INSERT INTO users(name,display_name,email,pw_hash,pw_salt,role,grade_level,
                    age,created_at) VALUES(?,?,?,?,?,?,?,?,?)""",
                 (name, name.split()[0] + " " + name.split()[-1][0] + ".", email, h, s, role,
                  grade, age, db.now())).lastrowid


def question(quiz_id, pos, qtype, prompt, points=1, image=None, choices=None,
             accepted=None, explanation=""):
    import json
    qid = db.ex("""INSERT INTO questions(quiz_id,qtype,prompt,image_path,points,explanation,
                   position,accepted_answers) VALUES(?,?,?,?,?,?,?,?)""",
                (quiz_id, qtype, prompt, image, points, explanation, pos,
                 json.dumps(accepted or []))).lastrowid
    for i, (text, correct, img) in enumerate(choices or []):
        db.ex("""INSERT INTO choices(question_id,text,image_path,is_correct,position)
                 VALUES(?,?,?,?,?)""", (qid, text, img, 1 if correct else 0, i))
    return qid


def main():
    if "--reset" in sys.argv:
        for path in (config.DB_PATH, config.DB_PATH + "-wal", config.DB_PATH + "-shm"):
            if os.path.exists(path):
                os.remove(path)
        if os.path.isdir(config.UPLOAD_DIR):
            for f in os.listdir(config.UPLOAD_DIR):
                os.remove(os.path.join(config.UPLOAD_DIR, f))
        print("Database reset.")

    db.init()

    su = user("Ada Superuser", "super@demo.local", "superuser")
    user("Ben Admin", "admin@demo.local", "admin")
    maker = user("Carla Reyes", "teacher@demo.local", "maker")
    maker2 = user("Diego Flores", "teacher2@demo.local", "maker")

    # Platform settings, so the quota and sign-in help are visible in the demo
    db.set_setting("maker_quiz_limit", 3)
    db.set_setting("slot_pack_size", 5)
    db.set_setting("slot_pack_price", 299)
    db.set_setting("max_attempts_per_quiz", 3)
    db.set_setting("support_email", "admin@demo.local")
    db.set_setting("support_note",
                   "Office hours 8am-4pm, Monday to Friday. Include your full name and section.")
    db.set_setting("quota_instructions",
                   "GCash: 0917 000 1111 (School Admin)\n"
                   "BPI: 9876-5432-10 - Demo School Inc.\n\n"
                   "1. Send PHP 299 per pack of 5 quiz slots\n"
                   "2. Copy the reference number from your receipt\n"
                   "3. Submit it below - an admin approves within a day.")
    # Carla owns four quizzes, so give her room; Diego is left on the default of 3
    # with three quizzes of his own, which puts him exactly at the paywall.
    db.ex("UPDATE users SET quiz_limit=6 WHERE id=?", (maker,))

    # a realistic spread rather than the first four levels in the list
    preferred = ["Grade 7", "Grade 8", "Grade 9", "Grade 10"]
    grades = [g for g in preferred if g in config.GRADE_LEVELS] or config.GRADE_LEVELS[:4]
    students = []
    names = ["Mia Santos", "Noah Cruz", "Ella Ramos", "Liam Torres", "Sofia Garcia",
             "Jacob Dela Cruz", "Ivy Mendoza", "Kai Villanueva", "Luna Bautista",
             "Oscar Lim", "Pia Navarro", "Rafa Domingo"]
    for i, n in enumerate(names):
        grade = grades[i % len(grades)]
        # roughly age-appropriate, and a couple left blank to show the field is optional
        age = None if i % 5 == 0 else 12 + (config.GRADE_LEVELS.index(grade)
                                            - config.GRADE_LEVELS.index(grades[0]))
        students.append(user(n, f"student{i + 1}@demo.local", "student", grade, age))

    if db.q1("SELECT COUNT(*) c FROM quizzes")["c"]:
        print("Quizzes already exist - skipping quiz creation.")
        return

    # ---- images that deliberately stress the layout ----
    wide = save_png(640, 160, (217, 115, 19), (233, 146, 63))     # very wide banner
    tall = save_png(160, 560, (15, 111, 78), (30, 150, 108))      # very tall
    sq_a = save_png(300, 300, (200, 70, 60))
    sq_b = save_png(300, 300, (230, 170, 40))
    sq_c = save_png(300, 300, (60, 130, 200))
    sq_d = save_png(300, 300, (120, 90, 190))
    cover = save_png(800, 450, (15, 111, 78), (24, 138, 98))

    # ---- free quiz: all three question types, images on question AND choices ----
    q1 = db.ex("""INSERT INTO quizzes(owner_id,title,description,cover_path,status,access,
                  time_limit_min,attempts_allowed,show_answers,pass_mark,created_at,updated_at)
                  VALUES(?,?,?,?,'published','free',10,0,1,60,?,?)""",
               (maker, "General Science Warm-Up",
                "A short mixed-format quiz. Includes images in both questions and answer choices.",
                cover, db.now(), db.now())).lastrowid
    question(q1, 0, "mcq", "Which colour swatch below is closest to pure red?", 1,
             choices=[("Swatch A", True, sq_a), ("Swatch B", False, sq_b),
                      ("Swatch C", False, sq_c), ("Swatch D", False, sq_d)],
             explanation="Swatch A is the red one.")
    question(q1, 1, "mcq", "This banner image is extremely wide. Which shape is it?", 1,
             image=wide,
             choices=[("A wide landscape banner", True, None), ("A tall portrait strip", False, None),
                      ("A perfect square", False, None)])
    question(q1, 2, "mcq", "And this one is extremely tall. What is its orientation?", 1,
             image=tall,
             choices=[("Portrait", True, None), ("Landscape", False, None)])
    question(q1, 3, "tf", "Water boils at 100 °C at sea level.", 1,
             choices=[("True", True, None), ("False", False, None)],
             explanation="At standard atmospheric pressure, yes.")
    question(q1, 4, "short", "What gas do plants absorb from the air for photosynthesis?", 2,
             accepted=["carbon dioxide", "CO2"],
             explanation="Carbon dioxide, written CO₂.")

    # ---- two more free quizzes, so the grade/global boards have enough data ----
    q3 = db.ex("""INSERT INTO quizzes(owner_id,title,description,status,access,
                  attempts_allowed,pass_mark,created_at,updated_at)
                  VALUES(?,?,?,'published','free',0,60,?,?)""",
               (maker, "Math Basics",
                "Arithmetic and fractions - quick five.", db.now(), db.now())).lastrowid
    question(q3, 0, "mcq", "What is 7 x 8?", 1,
             choices=[("54", False, None), ("56", True, None), ("64", False, None)])
    question(q3, 1, "mcq", "Which fraction is largest?", 1,
             choices=[("1/2", False, None), ("2/3", True, None), ("3/8", False, None)])
    question(q3, 2, "tf", "Every prime number is odd.", 1,
             choices=[("True", False, None), ("False", True, None)],
             explanation="2 is prime and even.")
    question(q3, 3, "mcq", "What is 15% of 200?", 1,
             choices=[("30", True, None), ("15", False, None), ("35", False, None)])

    q4 = db.ex("""INSERT INTO quizzes(owner_id,title,description,status,access,
                  attempts_allowed,pass_mark,proctor_enabled,proctor_max_warnings,
                  proctor_require_fullscreen,created_at,updated_at)
                  VALUES(?,?,?,'published','free',0,60,1,3,1,?,?)""",
               (maker, "World Geography",
                "Capitals, continents and oceans. This one is screen-monitored.",
                db.now(), db.now())).lastrowid
    question(q4, 0, "mcq", "Which continent is Egypt mostly in?", 1,
             choices=[("Africa", True, None), ("Asia", False, None), ("Europe", False, None)])
    question(q4, 1, "tf", "The Pacific is the largest ocean.", 1,
             choices=[("True", True, None), ("False", False, None)])
    question(q4, 2, "mcq", "Capital of Australia?", 1,
             choices=[("Sydney", False, None), ("Canberra", True, None), ("Melbourne", False, None)])
    question(q4, 3, "mcq", "Which country has the most islands?", 1,
             choices=[("Sweden", True, None), ("Indonesia", False, None), ("Philippines", False, None)])

    # ---- speed-and-accuracy quiz ----
    q5 = db.ex("""INSERT INTO quizzes(owner_id,title,description,status,access,attempts_allowed,
                  pass_mark,scoring_mode,speed_max_points,speed_floor_pct,question_seconds,
                  one_per_page,created_at,updated_at)
                  VALUES(?,?,?,'published','free',0,50,'speed',1000,50,15,1,?,?)""",
               (maker, "Lightning Round",
                "Speed and accuracy: 1000 points a question, falling to 500 by the buzzer.",
                db.now(), db.now())).lastrowid
    question(q5, 0, "mcq", "What is the capital of Japan?", 1,
             choices=[("Tokyo", True, None), ("Osaka", False, None), ("Kyoto", False, None)])
    question(q5, 1, "tf", "Lightning is hotter than the surface of the sun.", 1,
             choices=[("True", True, None), ("False", False, None)],
             explanation="A lightning channel reaches roughly 30,000 K.")
    question(q5, 2, "mcq", "How many sides does a hexagon have?", 1,
             choices=[("5", False, None), ("6", True, None), ("8", False, None)])
    question(q5, 3, "mcq", "Which planet is closest to the Sun?", 1,
             choices=[("Mercury", True, None), ("Venus", False, None), ("Mars", False, None)])
    question(q5, 4, "tf", "Sound travels faster in water than in air.", 1,
             choices=[("True", True, None), ("False", False, None)])

    # ---- paid quiz ----
    q2 = db.ex("""INSERT INTO quizzes(owner_id,title,description,status,access,price,currency,
                  attempts_allowed,pass_mark,created_at,updated_at)
                  VALUES(?,?,?,'published','paid',149,?,1,70,?,?)""",
               (maker, "Advanced Algebra — Paid Module",
                "Unlock this module to practise quadratic equations.",
                config.DEFAULT_CURRENCY, db.now(), db.now())).lastrowid
    question(q2, 0, "mcq", "What are the roots of x² − 5x + 6 = 0?", 1,
             choices=[("x = 2 and x = 3", True, None), ("x = −2 and x = −3", False, None),
                      ("x = 1 and x = 6", False, None)])
    question(q2, 1, "short", "Factorise x² − 9.", 2, accepted=["(x-3)(x+3)", "(x+3)(x-3)"])

    db.ex("""INSERT INTO payment_settings(owner_id,quiz_id,instructions,updated_at)
             VALUES(?,?,?,?)""",
          (maker, q2,
           "GCash: 0917 123 4567 (Carla R.)\n"
           "BPI: 1234-5678-90 — Carla Reyes\n\n"
           "1. Send exactly PHP 149.00\n"
           "2. Copy the reference number from your receipt\n"
           "3. Paste it below and submit — access is usually approved within a day.",
           db.now()))

    # ---- attempts, so the leaderboards have something to show ----
    rng = random.Random(7)

    # speed-mode attempts, with plausible answer times so the board shows real points
    speed_qs = db.q("SELECT * FROM questions WHERE quiz_id=?", (q5,))
    for sid in students:
        if rng.random() < 0.25:
            continue
        aid = db.ex("""INSERT INTO attempts(quiz_id,user_id,started_at,submitted_at,
                       duration_sec,max_points) VALUES(?,?,?,?,?,?)""",
                    (q5, sid, db.now(), db.now(), rng.randint(30, 75),
                     len(speed_qs) * 1000)).lastrowid
        for qq in speed_qs:
            chs = db.q("SELECT * FROM choices WHERE question_id=?", (qq["id"],))
            right = [c for c in chs if c["is_correct"]][0]
            pick = right if rng.random() < 0.75 else rng.choice(chs)
            db.ex("""INSERT INTO answers(attempt_id,question_id,choice_id,answered_ms)
                     VALUES(?,?,?,?)""",
                  (aid, qq["id"], pick["id"], rng.randint(1200, 14000)))
        _grade(aid)

    for quiz_id in (q1, q3, q4):
        questions = db.q("SELECT * FROM questions WHERE quiz_id=?", (quiz_id,))
        skill = {}
        for sid in students:
            # each student has a consistent ability, so the boards look like a real class
            skill.setdefault(sid, 0.45 + 0.5 * rng.random())
            if rng.random() < 0.12:
                continue                      # a few students skip a quiz
            for _ in range(rng.choice([1, 1, 2])):
                aid = db.ex("""INSERT INTO attempts(quiz_id,user_id,started_at,submitted_at,
                               duration_sec,max_points) VALUES(?,?,?,?,?,?)""",
                            (quiz_id, sid, db.now(), db.now(), rng.randint(75, 400),
                             sum(q["points"] for q in questions))).lastrowid
                for qq in questions:
                    if qq["qtype"] == "short":
                        text = rng.choice(["carbon dioxide", "CO2", "carbon dioxde", "oxygen"])
                        db.ex("""INSERT INTO answers(attempt_id,question_id,text_answer)
                                 VALUES(?,?,?)""", (aid, qq["id"], text))
                    else:
                        chs = db.q("SELECT * FROM choices WHERE question_id=?", (qq["id"],))
                        right = [c for c in chs if c["is_correct"]][0]
                        pick = right if rng.random() < skill[sid] else rng.choice(chs)
                        db.ex("""INSERT INTO answers(attempt_id,question_id,choice_id)
                                 VALUES(?,?,?)""", (aid, qq["id"], pick["id"]))
                _grade(aid)

    # Diego sits exactly at the default limit, so his "New quiz" button hits the paywall
    for n in range(1, 4):
        did = db.ex("""INSERT INTO quizzes(owner_id,title,description,status,access,
                       attempts_allowed,pass_mark,created_at,updated_at)
                       VALUES(?,?,?,'draft','free',0,60,?,?)""",
                    (maker2, f"Diego's Draft {n}", "A draft that occupies a quiz slot.",
                     db.now(), db.now())).lastrowid
        question(did, 0, "tf", "Placeholder question.", 1,
                 choices=[("True", True, None), ("False", False, None)])

    # a couple of monitored attempts with plausible screen logs
    monitored = db.q("""SELECT id, user_id FROM attempts WHERE quiz_id=?
                        ORDER BY id LIMIT 6""", (q4,))
    scripts = [
        [("started", "", None, 0)],
        [("started", "", None, 0), ("left", "tab hidden", None, 0),
         ("away", "tab hidden", 8400, 1), ("copy", "", None, 0)],
        [("started", "", None, 0), ("second_screen", "1920x1080", None, 0),
         ("left", "window lost focus", None, 0), ("away", "window lost focus", 1100, 0),
         ("left", "tab hidden", None, 0), ("away", "tab hidden", 21000, 1),
         ("fullscreen_exit", "fullscreen", None, 1), ("paste", "", None, 0)],
    ]
    for i, at in enumerate(monitored):
        for kind, detail, away, counted in scripts[i % len(scripts)]:
            db.ex("""INSERT INTO attempt_events(attempt_id,kind,detail,away_ms,counted,created_at)
                     VALUES(?,?,?,?,?,?)""", (at["id"], kind, detail, away, counted, db.now()))
        strikes = sum(1 for x in scripts[i % len(scripts)] if x[3])
        db.ex("UPDATE attempts SET violations=? WHERE id=?", (strikes, at["id"]))

    print("""
Demo data ready. Password for every account:  demo1234

  super@demo.local     Superuser  - can assign roles
  admin@demo.local     Admin      - user management
  teacher@demo.local   Quiz Maker - owns the demo quizzes (limit raised to 6)
  teacher2@demo.local  Quiz Maker - sitting exactly at the 3-quiz limit, so
                                    "New quiz" shows the slot paywall
  student1@demo.local  Student    - ... through student12@demo.local

Quizzes: "General Science Warm-Up"  free - all three question types, images
         "Math Basics"               free
         "World Geography"           free - screen-monitored, 3 warnings
         "Lightning Round"           free - speed and accuracy mode
         "Advanced Algebra"          paid - PHP 149, manual approval

Some short answers were deliberately misspelled so the Grading queue has work in it.
""")


if __name__ == "__main__":
    main()
