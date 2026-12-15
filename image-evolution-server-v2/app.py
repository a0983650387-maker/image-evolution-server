import hmac
import os
import sqlite3
import uuid
from datetime import datetime, timezone

from flask import Flask, jsonify, render_template, request, send_from_directory
from PIL import Image, UnidentifiedImageError
from werkzeug.utils import secure_filename

app = Flask(__name__)

UPLOAD_FOLDER = os.environ.get("UPLOAD_DIR", "uploads")
DATABASE = os.environ.get("DB_PATH", "uploads.db")
MAX_UPLOAD_MB = int(os.environ.get("MAX_UPLOAD_MB", "12"))
MAX_PIXELS = int(os.environ.get("MAX_PIXELS", str(40_000_000)))
ALLOWED_ORIGINS = [o.strip() for o in os.environ.get("ALLOWED_ORIGINS", "").split(",") if o.strip()]
# Shared secret for the venue computer. If set, /api/pending, /image/<file>
# and /api/ack/<id> all require the X-API-Key header (the Processing sketch
# in this package sends it). Strongly recommended for a real exhibition so
# strangers cannot list, download, or ack away audience images.
API_KEY = os.environ.get("API_KEY", "")

app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 1024 * 1024
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(os.path.dirname(os.path.abspath(DATABASE)), exist_ok=True)

# Extension -> Pillow format names that may legitimately carry it.
ALLOWED_FORMATS = {
    "png": {"PNG"},
    "jpg": {"JPEG"},
    "jpeg": {"JPEG"},
    "gif": {"GIF"},
    "webp": {"WEBP"},
    "bmp": {"BMP"},
}
Image.MAX_IMAGE_PIXELS = MAX_PIXELS


def get_db():
    conn = sqlite3.connect(DATABASE, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS uploads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                filename TEXT NOT NULL UNIQUE,
                original_name TEXT,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL,
                acked_at TEXT
            )
            """
        )


init_db()


@app.after_request
def add_headers(response):
    origin = request.headers.get("Origin")
    # If ALLOWED_ORIGINS is empty, allow any origin (testing / Canva preview).
    # For the exhibition, set ALLOWED_ORIGINS to your Canva site URL.
    if origin and (not ALLOWED_ORIGINS or origin in ALLOWED_ORIGINS):
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type, X-API-Key"
        response.headers["Vary"] = "Origin"
    if request.path.startswith("/api/") or request.path.startswith("/image/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/health")
def health():
    return jsonify({"status": "online"})


@app.route("/")
def index():
    return render_template("index.html")


def error(code, message, status=400):
    return jsonify({"ok": False, "error": code, "message": message}), status


@app.route("/upload", methods=["POST", "OPTIONS"])
def upload():
    if request.method == "OPTIONS":
        return ("", 204)
    if "image" not in request.files:
        return error("missing_image", "沒有收到圖片，請再選一次。")
    file = request.files["image"]
    if not file.filename:
        return error("empty_filename", "沒有收到圖片，請再選一次。")

    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext in ("heic", "heif"):
        return error(
            "heic_not_supported",
            "這張是 HEIC 格式，伺服器無法直接處理。請改用 JPG，或用上傳頁面自動轉檔後再傳。",
            415,
        )
    if ext not in ALLOWED_FORMATS:
        return error("file_type_not_allowed", "只接受 JPG、PNG、GIF、WebP 或 BMP 圖片。", 415)

    # Validate the actual image content, not just the extension, so a corrupt
    # or disguised file cannot enter the queue and block Processing later.
    try:
        with Image.open(file.stream) as img:
            img.verify()
            fmt, (width, height) = img.format, img.size
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError):
        return error("invalid_image", "這張圖片讀取失敗，請換一張再試。", 415)
    if fmt not in ALLOWED_FORMATS[ext]:
        return error("invalid_image", "圖片格式與副檔名不一致，請換一張再試。", 415)
    if width * height > MAX_PIXELS:
        return error("image_too_large", "圖片尺寸太大了，請縮小後再上傳。", 413)
    file.stream.seek(0)

    filename = secure_filename(
        f"{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:12]}.{ext}"
    )
    path = os.path.join(UPLOAD_FOLDER, filename)
    file.save(path)
    try:
        with get_db() as conn:
            cur = conn.execute(
                "INSERT INTO uploads (filename, original_name, status, created_at) VALUES (?, ?, 'pending', ?)",
                (filename, file.filename, datetime.now(timezone.utc).isoformat()),
            )
            image_id = cur.lastrowid
    except sqlite3.Error:
        os.remove(path)
        return error("server_error", "伺服器暫時無法儲存，請稍後再試。", 500)

    return jsonify({"ok": True, "id": image_id, "filename": filename, "url": f"/image/{filename}"})


def check_api_key():
    if not API_KEY:
        return True
    return hmac.compare_digest(request.headers.get("X-API-Key", ""), API_KEY)


@app.route("/api/pending")
def pending():
    if not check_api_key():
        return error("unauthorized", "unauthorized", 401)
    with get_db() as conn:
        rows = conn.execute(
            "SELECT id, filename, original_name, created_at FROM uploads WHERE status='pending' ORDER BY id ASC"
        ).fetchall()
    return jsonify(
        {
            "ok": True,
            "images": [
                {
                    "id": r["id"],
                    "filename": r["filename"],
                    "original_name": r["original_name"],
                    "created_at": r["created_at"],
                    "url": f"/image/{r['filename']}",
                }
                for r in rows
            ],
        }
    )


@app.route("/image/<path:filename>")
def serve_image(filename):
    if not check_api_key():
        return error("unauthorized", "unauthorized", 401)
    filename = secure_filename(os.path.basename(filename))
    return send_from_directory(os.path.abspath(UPLOAD_FOLDER), filename)


@app.route("/api/ack/<int:image_id>", methods=["POST", "GET"])
def ack(image_id):
    if not check_api_key():
        return error("unauthorized", "unauthorized", 401)
    with get_db() as conn:
        cur = conn.execute(
            "UPDATE uploads SET status='done', acked_at=? WHERE id=?",
            (datetime.now(timezone.utc).isoformat(), image_id),
        )
        changed = cur.rowcount
    if changed == 0:
        return error("not_found", "not found", 404)
    return jsonify({"ok": True, "id": image_id, "status": "done"})


@app.errorhandler(413)
def too_large(e):
    return error("file_too_large", f"圖片太大了，上限 {MAX_UPLOAD_MB} MB，請縮小後再上傳。", 413)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="0.0.0.0", port=port)
