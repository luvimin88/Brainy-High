#!/usr/bin/env python3
"""Quiz App server. Python standard library only - nothing to install.

    python3 server.py [--port 8000] [--no-browser]
"""
import json, mimetypes, os, re, sys, threading, time, webbrowser
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, unquote

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config
from app import db, auth, uploads
from app import api_users, api_quizzes, api_attempts, api_leaderboards, api_payments
from app import api_settings, api_transfer
from app.auth import HttpError, COOKIE, CSRF_COOKIE

MAX_BODY = config.MAX_UPLOAD_BYTES + (512 * 1024)
BIG_BODY_PATHS = ("/api/quizzes/import",)


class Ctx:
    def __init__(self, handler, body, query, sid, user, ip):
        self.h = handler
        self.body = body or {}
        self.query = query
        self.sid = sid
        self.user = user
        self.ip = ip
        self.cookies = []

    def login(self, sid, csrf):
        secure = "; Secure" if self.h.is_https() else ""
        self.cookies.append(f"{COOKIE}={sid}; Path=/; HttpOnly; SameSite=Lax; Max-Age="
                            f"{config.SESSION_DAYS * 86400}{secure}")
        self.cookies.append(f"{CSRF_COOKIE}={csrf}; Path=/; SameSite=Lax; Max-Age="
                            f"{config.SESSION_DAYS * 86400}{secure}")

    def logout(self):
        self.cookies.append(f"{COOKIE}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0")
        self.cookies.append(f"{CSRF_COOKIE}=; Path=/; SameSite=Lax; Max-Age=0")


# method, compiled path, handler, needs_csrf
ROUTES = [
    ("GET",    r"/api/bootstrap$",                 api_users.bootstrap),
    ("POST",   r"/api/setup$",                     api_users.setup),
    ("POST",   r"/api/signup$",                    api_users.signup),
    ("POST",   r"/api/login$",                     api_users.login),
    ("POST",   r"/api/logout$",                    api_users.logout),
    ("GET",    r"/api/me$",                        api_users.me),
    ("PATCH",  r"/api/me$",                        api_users.update_me),
    ("GET",    r"/api/notifications$",             api_users.notifications),
    ("POST",   r"/api/notifications/read$",        api_users.read_notifications),

    ("GET",    r"/api/users$",                     api_users.list_users),
    ("POST",   r"/api/users$",                     api_users.create_user),
    ("PATCH",  r"/api/users/(\d+)$",               api_users.update_user),
    ("DELETE", r"/api/users/(\d+)$",               api_users.delete_user),
    ("POST",   r"/api/users/(\d+)/reset-password$", api_users.reset_password),

    ("GET",    r"/api/quizzes$",                   api_quizzes.list_quizzes),
    ("POST",   r"/api/quizzes$",                   api_quizzes.create_quiz),
    ("GET",    r"/api/quizzes/(\d+)$",             api_quizzes.get_quiz),
    ("PUT",    r"/api/quizzes/(\d+)$",             api_quizzes.save_quiz),
    ("DELETE", r"/api/quizzes/(\d+)$",             api_quizzes.delete_quiz),
    ("GET",    r"/api/quizzes/(\d+)/analytics$",   api_quizzes.analytics),
    ("GET",    r"/api/quizzes/export$",            api_transfer.export_many),
    ("GET",    r"/api/quizzes/(\d+)/export$",      api_transfer.export_quiz),
    ("POST",   r"/api/quizzes/import$",            api_transfer.import_quizzes),

    ("POST",   r"/api/quizzes/(\d+)/attempts$",    api_attempts.start_attempt),
    ("GET",    r"/api/attempts/(\d+)$",            api_attempts.get_attempt),
    ("PUT",    r"/api/attempts/(\d+)/answers$",    api_attempts.save_answer),
    ("POST",   r"/api/attempts/(\d+)/seen$",       api_attempts.mark_seen),
    ("POST",   r"/api/attempts/(\d+)/event$",      api_attempts.log_event),
    ("GET",    r"/api/attempts/(\d+)/log$",        api_attempts.attempt_log),
    ("GET",    r"/api/quizzes/(\d+)/proctor$",     api_attempts.proctor_report),
    ("GET",    r"/api/proctor$",                   api_attempts.proctor_index),
    ("POST",   r"/api/attempts/(\d+)/submit$",     api_attempts.submit),
    ("GET",    r"/api/attempts/(\d+)/result$",     api_attempts.result),
    ("GET",    r"/api/my/results$",                api_attempts.my_results),
    ("GET",    r"/api/grading$",                   api_attempts.grading_queue),
    ("POST",   r"/api/answers/(\d+)/grade$",       api_attempts.grade_answer),

    ("GET",    r"/api/leaderboards/quiz/(\d+)$",   api_leaderboards.quiz_board),
    ("GET",    r"/api/leaderboards/grade$",        api_leaderboards.grade_board),
    ("GET",    r"/api/leaderboards/global$",       api_leaderboards.global_board),

    ("GET",    r"/api/settings$",                  api_settings.get_settings),
    ("PUT",    r"/api/settings$",                  api_settings.save_settings),
    ("GET",    r"/api/quota$",                     api_settings.my_quota),
    ("POST",   r"/api/quota/requests$",            api_settings.submit_quota_request),
    ("GET",    r"/api/quota/requests$",            api_settings.list_quota_requests),
    ("POST",   r"/api/quota/requests/(\d+)$",      api_settings.review_quota_request),

    ("GET",    r"/api/payments/settings$",         api_payments.get_settings),
    ("PUT",    r"/api/payments/settings$",         api_payments.save_settings),
    ("GET",    r"/api/payments/checkout/(\d+)$",   api_payments.checkout_info),
    ("POST",   r"/api/payments/checkout/(\d+)$",   api_payments.submit_request),
    ("GET",    r"/api/payments/requests$",         api_payments.list_requests),
    ("POST",   r"/api/payments/requests/(\d+)$",   api_payments.review_request),
    ("POST",   r"/api/payments/revoke$",           api_payments.revoke_access),
]
ROUTES = [(m, re.compile(p), fn) for m, p, fn in ROUTES]

NO_CSRF = ("/api/login", "/api/signup", "/api/setup")
# Any write that can change who appears on a board, or where: submissions, manual grading,
# user/role/grade edits, and a student toggling their own leaderboard visibility.
BOARD_DIRTY = re.compile(r"/api/(me|users|attempts/\d+/submit|answers/\d+/grade)")


class Handler(BaseHTTPRequestHandler):
    server_version = "QuizApp"
    protocol_version = "HTTP/1.1"

    # ------------- plumbing -------------
    def log_message(self, fmt, *args):
        if os.environ.get("QUIZ_VERBOSE"):
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def is_https(self):
        return self.headers.get("X-Forwarded-Proto", "").lower() == "https"

    def client_ip(self):
        """The caller's address, taken from the proxy headers when we trust them.

        Behind a Cloudflare tunnel every request arrives from cloudflared on this
        machine, so without these headers the whole site looks like one visitor.
        """
        if config.TRUST_PROXY_HEADERS:
            fwd = (self.headers.get("CF-Connecting-IP")
                   or self.headers.get("X-Forwarded-For", ""))
            first = fwd.split(",")[0].strip()
            if first:
                return first
        return self.client_address[0]

    def _send(self, status, body=b"", ctype="application/octet-stream", extra=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        for k, v in (extra or []):
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, obj, status=200, cookies=(), extra_headers=None):
        body = json.dumps(obj, default=str).encode()
        self._send(status, body, "application/json; charset=utf-8",
                   [("Set-Cookie", c) for c in cookies] + [("Cache-Control", "no-store")]
                   + list(extra_headers or []))

    # ------------- verbs -------------
    def do_GET(self):
        self._dispatch("GET")

    def do_HEAD(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def do_PUT(self):
        self._dispatch("PUT")

    def do_PATCH(self):
        self._dispatch("PATCH")

    def do_DELETE(self):
        self._dispatch("DELETE")

    def _dispatch(self, method):
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        try:
            if path.startswith("/api/"):
                return self._api(method, path, parsed)
            if path.startswith("/uploads/"):
                return self._upload(path)
            return self._static(path)
        except HttpError as e:
            extra = [("Retry-After", "60")] if e.status == 429 else None
            self._json({"error": e.message}, e.status, extra_headers=extra)
        except BrokenPipeError:
            pass
        except Exception as e:                                   # pragma: no cover
            sys.stderr.write("ERROR %s %s: %r\n" % (method, path, e))
            self._json({"error": "Something went wrong on the server."}, 500)

    # ------------- api -------------
    def _api(self, method, path, parsed):
        handler = None
        params = ()
        matched_path = False
        for m, rx, fn in ROUTES:
            hit = rx.fullmatch(path)
            if hit:
                matched_path = True
                if m == method:
                    handler, params = fn, hit.groups()
                    break
        if not handler:
            return self._json({"error": "Method not allowed." if matched_path
                               else "Not found."}, 405 if matched_path else 404)

        cookies = SimpleCookie(self.headers.get("Cookie", ""))
        sid = cookies[COOKIE].value if COOKIE in cookies else None
        user = auth.session_user(sid)

        body = None
        if method in ("POST", "PUT", "PATCH"):
            length = int(self.headers.get("Content-Length") or 0)
            cap = config.MAX_IMPORT_BYTES if path in BIG_BODY_PATHS else MAX_BODY
            if length > cap:
                mb = cap // (1024 * 1024)
                return self._json({"error": f"That upload is larger than {mb} MB."}, 413)
            raw = self.rfile.read(length) if length else b"{}"
            try:
                body = json.loads(raw.decode("utf-8") or "{}")
            except Exception:
                return self._json({"error": "Malformed request."}, 400)
            if path not in NO_CSRF:
                token = self.headers.get("X-CSRF-Token")
                if not user or not token or token != user["csrf"]:
                    return self._json({"error": "Your session expired. Please sign in again."}, 403)

        query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        ctx = Ctx(self, body, query, sid, user, self.client_ip())
        result = handler(ctx, *params)
        if BOARD_DIRTY.search(path) and method != "GET":
            api_leaderboards.invalidate()
        self._json(result if result is not None else {"ok": True}, 200, ctx.cookies)

    # ------------- files -------------
    def _upload(self, path):
        full = uploads.resolve(path[len("/uploads/"):])
        if not full:
            return self._send(404, b"not found", "text/plain")
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        with open(full, "rb") as fh:
            data = fh.read()
        self._send(200, data, ctype, [("Cache-Control", "public, max-age=31536000, immutable")])

    def _static(self, path):
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        full = os.path.realpath(os.path.join(config.WEB_DIR, rel))
        root = os.path.realpath(config.WEB_DIR)
        if not full.startswith(root) or not os.path.isfile(full):
            full = os.path.join(root, "index.html")          # SPA fallback
            if not os.path.isfile(full):
                return self._send(404, b"not found", "text/plain")
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript",):
            ctype += "; charset=utf-8"
        with open(full, "rb") as fh:
            data = fh.read()
        cache = "no-cache" if full.endswith(".html") else "public, max-age=300"
        self._send(200, data, ctype, [("Cache-Control", cache)])


def _housekeeping():
    while True:
        time.sleep(3600)
        try:
            auth.purge_expired()
        except Exception:
            pass


def main():
    port = config.PORT
    open_browser = config.OPEN_BROWSER
    args = sys.argv[1:]
    if "--port" in args:
        port = int(args[args.index("--port") + 1])
    if "--no-browser" in args:
        open_browser = False

    db.init()
    mimetypes.add_type("application/javascript", ".js")
    mimetypes.add_type("text/css", ".css")

    httpd = ThreadingHTTPServer((config.HOST, port), Handler)
    httpd.daemon_threads = True
    url = f"http://localhost:{port}/"

    print("=" * 62)
    print("  Quiz App is running")
    print(f"  Local:    {url}")
    print(f"  Database: {config.DB_PATH}")
    if not db.has_superuser():
        print("  First run - open the link and create your superuser account.")
    print("  Press Ctrl+C to stop.")
    print("=" * 62)

    threading.Thread(target=_housekeeping, daemon=True).start()
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
