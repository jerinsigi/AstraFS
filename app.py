"""
Flask REST API for the Local Computer File Manager System.
Operates on real files and directories on the user's computer while
indexing and navigating them with custom Graph, Linked List, Stack, and A-Z Array structures.
"""

import os
from flask import Flask, jsonify, render_template, request
from data_structures import LocalFileSystem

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


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
