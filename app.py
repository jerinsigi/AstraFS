"""
Flask REST API for the Local Computer File Manager System.
Operates on real files and directories on the user's computer while
indexing and navigating them with custom Graph, Linked List, Stack, and A-Z Array structures.
"""

import io
import mimetypes
import os
import subprocess
import sys
import zipfile
from flask import Flask, jsonify, render_template, request, send_file
from werkzeug.utils import secure_filename
from data_structures import LocalFileSystem
from file_preview import parse_docx, parse_pptx, parse_xlsx, parse_zip, read_office_media

app = Flask(__name__)

DEFAULT_ROOT = os.environ.get(
    "FS_ROOT",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "local_files"),
)
fs = LocalFileSystem(root_dir=DEFAULT_ROOT)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/state", methods=["GET"])
def get_state():
    return jsonify({"ok": True, **fs.get_state()})


@app.route("/api/mount", methods=["POST"])
def api_mount():
    data = request.get_json(silent=True) or {}
    path = (data.get("path") or "").strip()
    if not path:
        return jsonify({"ok": False, "error": "Please provide a directory path."}), 400
    try:
        fs.mount(path)
        return jsonify({"ok": True, **fs.get_state()})
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.route("/api/sync", methods=["POST"])
def api_sync():
    fs.sync_from_disk()
    return jsonify({"ok": True, **fs.get_state()})


@app.route("/api/mkdir", methods=["POST"])
def api_mkdir():
    data = request.get_json(silent=True) or {}
    name = data.get("name", "")
    try:
        node = fs.mkdir(name)
        return jsonify({"ok": True, "created": node.to_dict(), **fs.get_state()}), 201
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.route("/api/touch", methods=["POST"])
def api_touch():
    data = request.get_json(silent=True) or {}
    name = data.get("name", "")
    content = data.get("content", "")
    try:
        node = fs.touch(name, content=content)
        return jsonify({"ok": True, "created": node.to_dict(), **fs.get_state()}), 201
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.route("/api/file", methods=["GET"])
def api_read_file():
    name = request.args.get("name", "")
    try:
        file_info = fs.read_file_content(name)
        return jsonify({"ok": True, **file_info})
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404


MIME_OVERRIDES = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
    ".bmp": "image/bmp",
    ".ico": "image/x-icon",
    ".avif": "image/avif",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".ogv": "video/ogg",
    ".mov": "video/quicktime",
    ".m4v": "video/mp4",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".ogg": "audio/ogg",
    ".m4a": "audio/mp4",
    ".flac": "audio/flac",
    ".aac": "audio/aac",
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
    ".csv": "text/csv; charset=utf-8",
    ".log": "text/plain; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".xml": "application/xml; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
}


def _guess_mimetype(file_path: str) -> str:
    """Return a reliable MIME type for inline browser preview."""
    ext = os.path.splitext(file_path)[1].lower()
    if ext in MIME_OVERRIDES:
        return MIME_OVERRIDES[ext]
    guessed, _ = mimetypes.guess_type(file_path)
    return guessed or "application/octet-stream"


@app.route("/api/file/raw", methods=["GET"])
def api_raw_file():
    name = request.args.get("name", "")
    try:
        node = fs.get_item(name)
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404

    if node.node_type != "file":
        return jsonify({"ok": False, "error": "Only files can be opened inline."}), 400
    if not os.path.isfile(node.fs_path):
        return jsonify({"ok": False, "error": f"File '{node.name}' does not exist on disk."}), 404

    return send_file(
        node.fs_path,
        mimetype=_guess_mimetype(node.fs_path),
        as_attachment=False,
        download_name=node.name,
        conditional=True,
    )


@app.route("/api/file/preview", methods=["GET"])
def api_preview_file():
    name = request.args.get("name", "")
    try:
        node = fs.get_item(name)
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404

    if node.node_type != "file":
        return jsonify({"ok": False, "error": "Only files can be previewed."}), 400
    if not os.path.isfile(node.fs_path):
        return jsonify({"ok": False, "error": f"File '{node.name}' does not exist on disk."}), 404

    ext = os.path.splitext(node.name)[1].lower()
    parsers = {
        ".pptx": parse_pptx,
        ".docx": parse_docx,
        ".xlsx": parse_xlsx,
        ".zip": parse_zip,
    }
    parser = parsers.get(ext)
    if parser is None:
        return jsonify({"ok": False, "error": f"No structured preview parser for '{ext}'."}), 400

    try:
        parsed = parser(node.fs_path)
        return jsonify({"ok": True, "name": node.name, "size": node.size, **parsed})
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.route("/api/file/office-media", methods=["GET"])
def api_office_media():
    name = request.args.get("name", "")
    part = request.args.get("part", "")
    try:
        node = fs.get_item(name)
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404

    if node.node_type != "file" or not os.path.isfile(node.fs_path):
        return jsonify({"ok": False, "error": "File not found."}), 404

    try:
        data, mimetype = read_office_media(node.fs_path, part)
        return send_file(io.BytesIO(data), mimetype=mimetype, as_attachment=False)
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.route("/api/open", methods=["POST"])
def api_open_external():
    data = request.get_json(silent=True) or {}
    name = data.get("name", "")
    try:
        node = fs.get_item(name)
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404

    if not os.path.exists(node.fs_path):
        return jsonify({"ok": False, "error": f"'{node.name}' does not exist on disk."}), 404

    try:
        if sys.platform == "win32":
            os.startfile(node.fs_path)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", node.fs_path])
        else:
            subprocess.Popen(["xdg-open", node.fs_path])
        return jsonify({"ok": True, "opened": node.name})
    except OSError as exc:
        return jsonify({"ok": False, "error": f"Unable to open with default app: {exc}"}), 400


@app.route("/api/file", methods=["PUT"])
def api_update_file():
    data = request.get_json(silent=True) or {}
    name = data.get("name", "")
    content = data.get("content", "")
    try:
        node = fs.update_file(name, content)
        return jsonify({"ok": True, "updated": node.to_dict(), **fs.get_state()})
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.route("/api/ln", methods=["POST"])
def api_ln():
    data = request.get_json(silent=True) or {}
    name = data.get("name", "")
    target = data.get("target") or data.get("target_id") or data.get("target_path")
    if target is None:
        return jsonify({"ok": False, "error": "Missing target folder."}), 400
    try:
        node = fs.ln(name, target)
        return jsonify({"ok": True, "created": node.to_dict(), **fs.get_state()}), 201
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.route("/api/cd", methods=["POST"])
def api_cd():
    data = request.get_json(silent=True) or {}
    target = data.get("target", "")
    try:
        fs.cd(target)
        return jsonify({"ok": True, **fs.get_state()})
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.route("/api/find", methods=["GET"])
def api_find():
    query = request.args.get("q", "")
    result = fs.find(query)
    return jsonify({"ok": True, **result})


@app.route("/api/rm", methods=["DELETE"])
def api_rm():
    data = request.get_json(silent=True) or {}
    name = data.get("name") or request.args.get("name", "")
    try:
        removed = fs.rm(name)
        return jsonify({"ok": True, "removed": removed, **fs.get_state()})
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.route("/api/rm-bulk", methods=["POST"])
def api_rm_bulk():
    data = request.get_json(silent=True) or {}
    names = data.get("names") or []
    if not isinstance(names, list) or not names:
        return jsonify({"ok": False, "error": "Provide a non-empty list of names."}), 400
    try:
        removed = fs.bulk_rm(names)
        return jsonify({"ok": True, "removed": removed, **fs.get_state()})
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.route("/api/rename", methods=["POST"])
def api_rename():
    data = request.get_json(silent=True) or {}
    old_name = data.get("old_name", "")
    new_name = data.get("new_name", "")
    try:
        info = fs.rename(old_name, new_name)
        return jsonify({"ok": True, "renamed": info, **fs.get_state()})
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.route("/api/copy", methods=["POST"])
def api_copy():
    data = request.get_json(silent=True) or {}
    name = data.get("name", "")
    target = data.get("target") or data.get("target_id") or data.get("target_path")
    if target is None:
        return jsonify({"ok": False, "error": "Missing destination folder."}), 400
    try:
        info = fs.copy(name, target)
        return jsonify({"ok": True, **info, **fs.get_state()})
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.route("/api/move", methods=["POST"])
def api_move():
    data = request.get_json(silent=True) or {}
    name = data.get("name", "")
    target = data.get("target") or data.get("target_id") or data.get("target_path")
    if target is None:
        return jsonify({"ok": False, "error": "Missing destination folder."}), 400
    try:
        info = fs.move(name, target)
        return jsonify({"ok": True, **info, **fs.get_state()})
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.route("/api/zip", methods=["POST"])
def api_zip():
    data = request.get_json(silent=True) or {}
    names = data.get("names")
    if names is None and data.get("name"):
        names = [data.get("name")]
    archive_name = data.get("archive_name", "")
    try:
        created = fs.zip_items(names or [], archive_name)
        return jsonify({"ok": True, "created": created.to_dict(), **fs.get_state()}), 201
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.route("/api/unzip", methods=["POST"])
def api_unzip():
    data = request.get_json(silent=True) or {}
    name = data.get("name", "")
    dest_folder = data.get("dest_folder", "")
    try:
        info = fs.unzip_file(name, dest_folder)
        return jsonify({"ok": True, **info, **fs.get_state()})
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.route("/api/upload", methods=["POST"])
def api_upload():
    files = request.files.getlist("files")
    if not files:
        return jsonify({"ok": False, "error": "No files uploaded."}), 400

    cwd = fs.stack.peek()
    saved = []
    for f in files:
        filename = secure_filename(f.filename or "")
        if not filename:
            continue
        dest_path = os.path.join(cwd.fs_path, filename)
        f.save(dest_path)
        saved.append(filename)

    fs.sync_from_disk()
    return jsonify({"ok": True, "uploaded": saved, **fs.get_state()}), 201


@app.route("/api/download", methods=["GET"])
def api_download():
    name = request.args.get("name", "")
    try:
        node = fs.get_item(name)
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404

    if node.node_type == "file":
        return send_file(node.fs_path, as_attachment=True, download_name=node.name)

    if node.node_type == "folder":
        buf = io.BytesIO()
        base_dir = os.path.dirname(node.fs_path)
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for dirpath, _, filenames in os.walk(node.fs_path, followlinks=False):
                for fname in filenames:
                    full_path = os.path.join(dirpath, fname)
                    if not os.path.islink(full_path):
                        zf.write(full_path, arcname=os.path.relpath(full_path, base_dir))
        buf.seek(0)
        return send_file(buf, as_attachment=True, download_name=f"{node.name}.zip", mimetype="application/zip")

    return jsonify({"ok": False, "error": "Cannot download a shortcut directly."}), 400


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
