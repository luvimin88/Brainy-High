"""Image ingest. The browser resizes with <canvas> and posts a data: URL,
so no server-side image library is needed."""
import base64, os, re, uuid
import config
from app.auth import HttpError

DATA_URL = re.compile(r"^data:(image/[a-zA-Z+]+);base64,(.+)$", re.S)

MAGIC = {
    b"\xff\xd8\xff": "image/jpeg",
    b"\x89PNG\r\n\x1a\n": "image/png",
    b"GIF87a": "image/gif",
    b"GIF89a": "image/gif",
}


def _sniff(raw):
    for magic, mime in MAGIC.items():
        if raw.startswith(magic):
            return mime
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    return None


def save_data_url(data_url):
    """Returns a repo-relative path like 'uploads/ab12....jpg', or None."""
    if not data_url:
        return None
    if data_url.startswith("uploads/"):
        return data_url                      # already stored, unchanged
    m = DATA_URL.match(data_url.strip())
    if not m:
        raise HttpError(400, "That image could not be read.")
    try:
        raw = base64.b64decode(m.group(2), validate=True)
    except Exception:
        raise HttpError(400, "That image could not be decoded.")
    if len(raw) > config.MAX_UPLOAD_BYTES:
        mb = config.MAX_UPLOAD_BYTES // (1024 * 1024)
        raise HttpError(413, f"Image is larger than {mb} MB even after resizing.")
    mime = _sniff(raw)
    if mime not in config.ALLOWED_IMAGE_TYPES:
        raise HttpError(400, "Only JPEG, PNG, WebP or GIF images are allowed.")
    name = uuid.uuid4().hex + config.ALLOWED_IMAGE_TYPES[mime]
    os.makedirs(config.UPLOAD_DIR, exist_ok=True)
    with open(os.path.join(config.UPLOAD_DIR, name), "wb") as fh:
        fh.write(raw)
    return "uploads/" + name


def delete(path):
    """Remove a stored upload; never touches anything outside the upload dir."""
    if not path or not path.startswith("uploads/"):
        return
    name = os.path.basename(path)
    full = os.path.realpath(os.path.join(config.UPLOAD_DIR, name))
    if full.startswith(os.path.realpath(config.UPLOAD_DIR)) and os.path.isfile(full):
        try:
            os.remove(full)
        except OSError:
            pass


def resolve(path):
    """Safe filesystem path for serving, or None if it escapes the upload dir."""
    name = os.path.basename(path or "")
    if not name:
        return None
    full = os.path.realpath(os.path.join(config.UPLOAD_DIR, name))
    root = os.path.realpath(config.UPLOAD_DIR)
    if full.startswith(root + os.sep) and os.path.isfile(full):
        return full
    return None
