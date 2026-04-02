#!/usr/bin/env python3
"""
Task Dashboard Server — serves the UI and REST API on http://localhost:7777
"""
import json
import uuid
import subprocess
import logging
from datetime import datetime, timezone
from pathlib import Path
from flask import Flask, jsonify, request, send_from_directory, abort
from werkzeug.utils import secure_filename

BASE = Path(__file__).parent
TASKS_FILE  = BASE / "tasks.json"
LOG_FILE    = BASE / "tasks.log"
UPLOADS_DIR = BASE / "uploads"
PORT = 7777

ALLOWED_EXTENSIONS = {
    ".csv", ".xlsx", ".xls", ".pdf", ".docx", ".pptx",
    ".txt", ".md", ".json", ".png", ".jpg", ".jpeg", ".webp", ".gif",
}

app = Flask(__name__, static_folder=str(BASE), static_url_path="")
app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024  # 50 MB

# ── Logging ──────────────────────────────────────────────────────────────────

def log(message: str):
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    line = f"[{ts}] {message}\n"
    with open(LOG_FILE, "a") as f:
        f.write(line)
    print(line, end="")

# ── Data helpers ──────────────────────────────────────────────────────────────

PRIORITY_ORDER = {"high": 0, "medium": 1, "low": 2}

def read_tasks() -> dict:
    if not TASKS_FILE.exists():
        return {"tasks": []}
    with open(TASKS_FILE) as f:
        return json.load(f)

def write_tasks(data: dict):
    with open(TASKS_FILE, "w") as f:
        json.dump(data, f, indent=2)

def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()

# ── Routes ────────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return send_from_directory(str(BASE), "index.html")

@app.route("/api/tasks", methods=["GET"])
def list_tasks():
    data = read_tasks()
    tasks = sorted(
        data["tasks"],
        key=lambda t: (
            {"pending": 0, "in_progress": 1, "blocked": 2, "complete": 3}.get(t.get("status", "pending"), 9),
            PRIORITY_ORDER.get(t.get("priority", "low"), 9),
            t.get("created_at", ""),
        )
    )
    return jsonify(tasks)

@app.route("/api/tasks", methods=["POST"])
def create_task():
    body = request.json or {}
    task = {
        "id": str(uuid.uuid4()),
        "title": body.get("title", "Untitled").strip(),
        "description": body.get("description", "").strip(),
        "priority": body.get("priority", "medium"),
        "status": "pending",
        "involves_outreach": bool(body.get("involves_outreach", False)),
        "created_at": now_iso(),
        "completed_at": None,
        "notes": "",
        "output_file": None,
        "needs_review": False,
        "github_issue_number": None,
        "github_issue_url":    None,
        "github_node_id":      None,
        "attachments": [],
    }
    data = read_tasks()
    data["tasks"].append(task)
    write_tasks(data)
    log(f"CREATED  [{task['priority'].upper()}] {task['title']}")
    return jsonify(task), 201

@app.route("/api/tasks/<task_id>", methods=["PUT"])
def update_task(task_id):
    data = read_tasks()
    task = next((t for t in data["tasks"] if t["id"] == task_id), None)
    if not task:
        abort(404)
    body = request.json or {}
    changed = []
    for field in ("title", "description", "priority", "status", "involves_outreach", "notes",
                  "output_file", "needs_review", "attachments",
                  "github_issue_number", "github_issue_url", "github_node_id",
                  "github_project_item_id"):
        if field in body and body[field] != task.get(field):
            changed.append(f"{field}: {task.get(field)!r} → {body[field]!r}")
            task[field] = body[field]
    if body.get("status") == "complete" and not task.get("completed_at"):
        task["completed_at"] = now_iso()
    write_tasks(data)
    if changed:
        log(f"UPDATED  [{task['priority'].upper()}] {task['title']} — {'; '.join(changed)}")
    return jsonify(task)

@app.route("/api/tasks/<task_id>", methods=["DELETE"])
def delete_task(task_id):
    data = read_tasks()
    task = next((t for t in data["tasks"] if t["id"] == task_id), None)
    if not task:
        abort(404)
    data["tasks"] = [t for t in data["tasks"] if t["id"] != task_id]
    write_tasks(data)
    log(f"DELETED  [{task['priority'].upper()}] {task['title']}")
    return "", 204

@app.route("/api/log", methods=["GET"])
def get_log():
    if not LOG_FILE.exists():
        return jsonify({"log": ""})
    lines = LOG_FILE.read_text().splitlines()
    return jsonify({"log": "\n".join(lines[-200:])})  # last 200 lines

@app.route("/api/tasks/<task_id>/output", methods=["GET"])
def get_task_output(task_id):
    """Return the markdown output file for a completed task."""
    output_file = BASE / "outputs" / f"{task_id}.md"
    if not output_file.exists():
        return jsonify({"error": "No output file found for this task"}), 404
    return jsonify({"content": output_file.read_text()})

@app.route("/api/github-sync", methods=["POST"])
def trigger_github_sync():
    """Manually trigger a GitHub sync from the dashboard."""
    sync_script = BASE / "github_sync.py"
    if not sync_script.exists():
        return jsonify({"error": "github_sync.py not found"}), 404
    try:
        result = subprocess.run(
            ["python3", str(sync_script)],
            capture_output=True, text=True, timeout=60
        )
        log("GITHUB-SYNC triggered manually via dashboard")
        return jsonify({
            "status": "ok",
            "output": result.stdout[-2000:] if result.stdout else "",
            "error":  result.stderr[-500:]  if result.stderr else "",
        })
    except subprocess.TimeoutExpired:
        return jsonify({"error": "Sync timed out after 60s"}), 504
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/tasks/<task_id>/attachments", methods=["POST"])
def upload_attachment(task_id):
    """Upload a file and attach it to a task."""
    data = read_tasks()
    task = next((t for t in data["tasks"] if t["id"] == task_id), None)
    if not task:
        abort(404)

    if "file" not in request.files:
        return jsonify({"error": "No file in request"}), 400

    f = request.files["file"]
    if not f.filename:
        return jsonify({"error": "Empty filename"}), 400

    ext = Path(f.filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        return jsonify({"error": f"File type '{ext}' not allowed"}), 415

    safe_name = secure_filename(f.filename)
    task_uploads = UPLOADS_DIR / task_id
    task_uploads.mkdir(parents=True, exist_ok=True)

    dest = task_uploads / safe_name
    counter = 1
    while dest.exists():
        dest = task_uploads / f"{Path(safe_name).stem}_{counter}{ext}"
        counter += 1

    f.save(str(dest))

    attachment = {
        "filename":      dest.name,
        "original_name": f.filename,
        "uploaded_at":   now_iso(),
    }
    if "attachments" not in task:
        task["attachments"] = []
    task["attachments"].append(attachment)
    write_tasks(data)
    log(f"ATTACHMENT  [{task['priority'].upper()}] {task['title']} — uploaded {dest.name}")
    return jsonify(attachment), 201


@app.route("/api/tasks/<task_id>/attachments/<filename>", methods=["GET"])
def serve_attachment(task_id, filename):
    """Download an attachment file."""
    safe_name = secure_filename(filename)
    task_uploads = UPLOADS_DIR / task_id
    if not (task_uploads / safe_name).exists():
        abort(404)
    return send_from_directory(str(task_uploads), safe_name, as_attachment=True)


@app.route("/api/tasks/<task_id>/attachments/<filename>", methods=["DELETE"])
def delete_attachment(task_id, filename):
    """Remove an attachment from a task and delete the file."""
    data = read_tasks()
    task = next((t for t in data["tasks"] if t["id"] == task_id), None)
    if not task:
        abort(404)

    safe_name = secure_filename(filename)
    file_path = UPLOADS_DIR / task_id / safe_name
    if file_path.exists():
        file_path.unlink()

    task["attachments"] = [
        a for a in task.get("attachments", []) if a["filename"] != safe_name
    ]
    write_tasks(data)
    log(f"ATTACHMENT  [{task['priority'].upper()}] {task['title']} — removed {safe_name}")
    return "", 204


if __name__ == "__main__":
    UPLOADS_DIR.mkdir(exist_ok=True)
    log(f"Server starting on http://localhost:{PORT}")
    app.run(host="127.0.0.1", port=PORT, debug=False)
