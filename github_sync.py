#!/usr/bin/env python3
"""
GitHub Sync — two-way sync between tasks.json and a GitHub repository's Issues,
including project board Status field updates.

Usage:
  python3 github_sync.py            # run full sync
  python3 github_sync.py --setup    # interactive first-time setup
  python3 github_sync.py --comment <task-id>  # post output file as issue comment
"""

import json
import sys
import requests
from datetime import datetime, timezone
from pathlib import Path

BASE        = Path(__file__).parent
TASKS_FILE  = BASE / "tasks.json"
CONFIG_FILE = BASE / "github_config.json"
LOG_FILE    = BASE / "tasks.log"
OUTPUTS_DIR = BASE / "outputs"

GRAPHQL_URL = "https://api.github.com/graphql"
REST_BASE   = "https://api.github.com"

# ── Logging ───────────────────────────────────────────────────────────────────

def log(msg: str):
    ts   = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    line = f"[{ts}] [GH-SYNC] {msg}"
    print(line)
    with open(LOG_FILE, "a") as f:
        f.write(line + "\n")

# ── Config ────────────────────────────────────────────────────────────────────

def load_config() -> dict:
    if not CONFIG_FILE.exists():
        print("❌  github_config.json not found. Run: python3 github_sync.py --setup")
        sys.exit(1)
    with open(CONFIG_FILE) as f:
        cfg = json.load(f)
    if not cfg.get("github_token"):
        print("❌  No GitHub token set. Run: python3 github_sync.py --setup")
        sys.exit(1)
    return cfg

def save_config(cfg: dict):
    with open(CONFIG_FILE, "w") as f:
        json.dump(cfg, f, indent=2)

# ── Tasks I/O ─────────────────────────────────────────────────────────────────

def read_tasks() -> dict:
    if not TASKS_FILE.exists():
        return {"tasks": []}
    with open(TASKS_FILE) as f:
        return json.load(f)

def write_tasks(data: dict):
    with open(TASKS_FILE, "w") as f:
        json.dump(data, f, indent=2)

# ── GitHub REST helpers ───────────────────────────────────────────────────────

def gh_headers(token: str) -> dict:
    return {
        "Authorization": f"Bearer {token}",
        "Accept":        "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }

def gh_get(url: str, token: str) -> dict:
    r = requests.get(url, headers=gh_headers(token))
    r.raise_for_status()
    return r.json()

def gh_post(url: str, body: dict, token: str) -> dict:
    r = requests.post(url, json=body, headers=gh_headers(token))
    r.raise_for_status()
    return r.json()

def gh_patch(url: str, body: dict, token: str) -> dict:
    r = requests.patch(url, json=body, headers=gh_headers(token))
    r.raise_for_status()
    return r.json()

# ── GraphQL helper ────────────────────────────────────────────────────────────

def graphql(query: str, variables: dict, token: str) -> dict:
    r = requests.post(
        GRAPHQL_URL,
        json={"query": query, "variables": variables},
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type":  "application/json",
        },
    )
    r.raise_for_status()
    data = r.json()
    if "errors" in data:
        raise RuntimeError(f"GraphQL error: {data['errors']}")
    return data["data"]

# ── Labels ────────────────────────────────────────────────────────────────────

LABELS = [
    {"name": "priority: high",      "color": "ef4444", "description": "High priority task"},
    {"name": "priority: medium",    "color": "f59e0b", "description": "Medium priority task"},
    {"name": "priority: low",       "color": "22c55e", "description": "Low priority task"},
    {"name": "status: blocked",     "color": "dc2626", "description": "Task is blocked"},
    {"name": "status: in-progress", "color": "6366f1", "description": "Task in progress"},
    {"name": "needs-review",        "color": "f97316", "description": "Deliverable ready for review"},
    {"name": "outreach",            "color": "8b5cf6", "description": "Involves contact with external parties"},
]

def ensure_labels(org: str, repo: str, token: str):
    url           = f"{REST_BASE}/repos/{org}/{repo}/labels"
    existing_resp = requests.get(url, headers=gh_headers(token))
    existing      = {l["name"] for l in existing_resp.json()} if existing_resp.ok else set()
    for label in LABELS:
        if label["name"] not in existing:
            try:
                requests.post(url, json=label, headers=gh_headers(token))
                log(f"Created label: {label['name']}")
            except Exception as e:
                log(f"Warning — could not create label '{label['name']}': {e}")

def labels_for_task(task: dict) -> list:
    tags = [f"priority: {task.get('priority', 'medium')}"]
    if task.get("status") == "blocked":
        tags.append("status: blocked")
    if task.get("status") == "in_progress":
        tags.append("status: in-progress")
    if task.get("involves_outreach"):
        tags.append("outreach")
    if task.get("needs_review"):
        tags.append("needs-review")
    return tags

# ── Issue body template ───────────────────────────────────────────────────────

def issue_body(task: dict) -> str:
    desc     = task.get("description") or "_No description provided._"
    notes    = task.get("notes")       or "_None_"
    outreach = "⚠️ Yes — requires approval before action" if task.get("involves_outreach") else "No"
    status   = task.get("status", "pending").replace("_", " ").title()
    priority = task.get("priority", "medium").title()
    created  = task.get("created_at", "")[:10]

    return f"""## Overview

| Field | Value |
|---|---|
| **Priority** | {priority} |
| **Status** | {status} |
| **Outreach** | {outreach} |
| **Created** | {created} |

## Description

{desc}

## Notes / Context

{notes}

---
> 🤖 Synced from Task Dashboard
> Task ID: `{task['id']}`
"""

# ── Project board helpers (GraphQL) ──────────────────────────────────────────

def get_project_id(org: str, project_name: str, token: str) -> str:
    query = """
    query($org: String!) {
      organization(login: $org) {
        projectsV2(first: 30) {
          nodes { id title number }
        }
      }
    }
    """
    data     = graphql(query, {"org": org}, token)
    projects = data["organization"]["projectsV2"]["nodes"]
    for p in projects:
        if p["title"].strip().lower() == project_name.strip().lower():
            return p["id"]
    names = [p["title"] for p in projects]
    raise RuntimeError(f"Project '{project_name}' not found in {org}. Found: {names}")

def add_issue_to_project(project_id: str, issue_node_id: str, token: str) -> str:
    """Add an issue to the project board. Returns the project item ID."""
    mutation = """
    mutation($projectId: ID!, $contentId: ID!) {
      addProjectV2ItemById(input: {projectId: $projectId, contentId: $contentId}) {
        item { id }
      }
    }
    """
    data = graphql(mutation, {"projectId": project_id, "contentId": issue_node_id}, token)
    return data["addProjectV2ItemById"]["item"]["id"]

# ── Project board Status field ────────────────────────────────────────────────

def get_project_status_field(project_id: str, token: str) -> dict:
    """Fetch the Status field ID and option name→id mapping from the project board."""
    query = """
    query($projectId: ID!) {
      node(id: $projectId) {
        ... on ProjectV2 {
          fields(first: 20) {
            nodes {
              ... on ProjectV2SingleSelectField {
                id
                name
                options { id name }
              }
            }
          }
        }
      }
    }
    """
    data = graphql(query, {"projectId": project_id}, token)
    fields = data["node"]["fields"]["nodes"]
    for field in fields:
        if field.get("name", "").lower() == "status":
            options = {opt["name"]: opt["id"] for opt in field.get("options", [])}
            return {"field_id": field["id"], "options": options}
    raise RuntimeError(f"Status field not found in project. Fields: {[f.get('name') for f in fields]}")

def task_status_to_board(task: dict) -> str:
    """Map a task status to the project board Status option name."""
    if task.get("needs_review"):
        return "Needs Review"
    mapping = {
        "pending":     "Todo",
        "in_progress": "In Progress",
        "complete":    "Done",
        "blocked":     "Blocked",
    }
    return mapping.get(task.get("status", "pending"), "Todo")

def update_project_item_status(project_id: str, item_id: str, status_name: str,
                                field_info: dict, token: str):
    """Set the Status field on a project board item."""
    option_id = field_info["options"].get(status_name)
    if not option_id:
        fallback = list(field_info["options"].keys())
        log(f"Warning — Status option '{status_name}' not on board. Available: {fallback}")
        if status_name == "Needs Review" and "In Progress" in field_info["options"]:
            option_id = field_info["options"]["In Progress"]
        elif "Todo" in field_info["options"]:
            option_id = field_info["options"]["Todo"]
        else:
            return

    mutation = """
    mutation($projectId: ID!, $itemId: ID!, $fieldId: ID!, $optionId: String!) {
      updateProjectV2ItemFieldValue(input: {
        projectId: $projectId
        itemId: $itemId
        fieldId: $fieldId
        value: { singleSelectOptionId: $optionId }
      }) {
        projectV2Item { id }
      }
    }
    """
    graphql(mutation, {
        "projectId": project_id,
        "itemId":    item_id,
        "fieldId":   field_info["field_id"],
        "optionId":  option_id,
    }, token)
    log(f"Board status → '{status_name}' for item {item_id[:12]}…")

def find_project_item_id(project_id: str, issue_node_id: str, token: str) -> str:
    """Scan the project board to find the item ID for a given issue node ID."""
    query = """
    query($projectId: ID!, $cursor: String) {
      node(id: $projectId) {
        ... on ProjectV2 {
          items(first: 100, after: $cursor) {
            nodes {
              id
              content { ... on Issue { id } }
            }
            pageInfo { hasNextPage endCursor }
          }
        }
      }
    }
    """
    cursor = None
    while True:
        data  = graphql(query, {"projectId": project_id, "cursor": cursor}, token)
        items = data["node"]["items"]
        for item in items["nodes"]:
            content = item.get("content") or {}
            if content.get("id") == issue_node_id:
                return item["id"]
        if not items["pageInfo"]["hasNextPage"]:
            break
        cursor = items["pageInfo"]["endCursor"]
    return None

# ── Output & review helpers ───────────────────────────────────────────────────

def post_issue_comment(task: dict, cfg: dict):
    """Post the task output file as a comment on the linked GitHub issue,
    apply needs-review label, and update task fields in tasks.json."""
    org, repo, token = cfg["org"], cfg["repo"], cfg["github_token"]
    num = task.get("github_issue_number")
    if not num:
        log(f"No GitHub issue linked for '{task['title']}' — skipping comment post")
        return

    output_file = OUTPUTS_DIR / f"{task['id']}.md"
    if not output_file.exists():
        log(f"No output file found at {output_file} — skipping comment post")
        return

    content = output_file.read_text()
    gh_url  = task.get("github_issue_url", f"https://github.com/{org}/{repo}/issues/{num}")
    comment_body = f"""## ✅ Deliverable Ready for Review

{content}

---
> 🤖 Output saved to `outputs/{task['id']}.md`
> Review, edit if needed, then close this issue to mark complete.
"""
    comment_url = f"{REST_BASE}/repos/{org}/{repo}/issues/{num}/comments"
    try:
        gh_post(comment_url, {"body": comment_body}, token)
        log(f"Posted deliverable comment on issue #{num}")
    except Exception as e:
        log(f"Warning — could not post comment on issue #{num}: {e}")
        return

    labels_url = f"{REST_BASE}/repos/{org}/{repo}/issues/{num}/labels"
    try:
        gh_post(labels_url, {"labels": ["needs-review"]}, token)
        log(f"Applied 'needs-review' label to issue #{num}")
    except Exception as e:
        log(f"Warning — could not apply needs-review label to issue #{num}: {e}")

    task["output_file"]  = str(output_file)
    task["needs_review"] = True
    if task.get("notes"):
        task["notes"] += f" | Review: {gh_url}"
    else:
        task["notes"] = f"Review: {gh_url}"
    log(f"Task '{task['title']}' marked needs_review=True, output_file set")

# ── Core sync logic ───────────────────────────────────────────────────────────

def create_github_issue(task: dict, cfg: dict) -> dict:
    """Create a new GitHub issue from a task. Returns the issue data."""
    org, repo, token = cfg["org"], cfg["repo"], cfg["github_token"]
    assignee = cfg.get("default_assignee") or cfg.get("github_username")

    body_payload = {
        "title":     task["title"],
        "body":      issue_body(task),
        "labels":    labels_for_task(task),
        "assignees": [assignee] if assignee else [],
    }
    issue = gh_post(f"{REST_BASE}/repos/{org}/{repo}/issues", body_payload, token)
    log(f"Created issue #{issue['number']} — {task['title']}")
    return issue

def update_github_issue(task: dict, cfg: dict):
    """Update an existing GitHub issue to match task state."""
    org, repo, token = cfg["org"], cfg["repo"], cfg["github_token"]
    num = task.get("github_issue_number")
    if not num:
        return
    url = f"{REST_BASE}/repos/{org}/{repo}/issues/{num}"

    gh_state = "closed" if task.get("status") == "complete" else "open"

    gh_patch(url, {
        "title":  task["title"],
        "body":   issue_body(task),
        "labels": labels_for_task(task),
        "state":  gh_state,
    }, token)
    log(f"Updated issue #{num} — {task['title']} [{gh_state}]")

def sync_from_github(task: dict, cfg: dict) -> bool:
    """Pull GitHub issue state back into task. Returns True if task was updated."""
    org, repo, token = cfg["org"], cfg["repo"], cfg["github_token"]
    num = task.get("github_issue_number")
    if not num:
        return False

    issue = gh_get(f"{REST_BASE}/repos/{org}/{repo}/issues/{num}", token)

    changed = False
    if issue.get("state") == "closed" and task.get("status") != "complete":
        task["status"]       = "complete"
        task["completed_at"] = datetime.now(timezone.utc).isoformat()
        task["notes"]        = (task.get("notes") or "") + " [Closed via GitHub]"
        log(f"Task '{task['title']}' marked complete — GitHub issue #{num} was closed")
        changed = True
    elif issue.get("state") == "open" and task.get("status") == "complete":
        task["status"]       = "pending"
        task["completed_at"] = None
        log(f"Task '{task['title']}' reopened — GitHub issue #{num} was reopened")
        changed = True

    return changed

# ── Full sync run ─────────────────────────────────────────────────────────────

def run_sync():
    cfg   = load_config()
    data  = read_tasks()
    tasks = data["tasks"]

    org   = cfg["org"]
    repo  = cfg["repo"]
    token = cfg["github_token"]

    log(f"Starting sync — {len(tasks)} tasks in dashboard")

    ensure_labels(org, repo, token)

    project_id = cfg.get("project_id") or ""
    if not project_id and cfg.get("project_name"):
        try:
            project_id = get_project_id(org, cfg["project_name"], token)
            cfg["project_id"] = project_id
            save_config(cfg)
            log(f"Found project '{cfg['project_name']}' — ID: {project_id}")
        except Exception as e:
            log(f"Warning — could not find project board: {e}. Issues will be created without board.")

    status_field = None
    if project_id:
        try:
            cached = cfg.get("project_status_field")
            if cached and cached.get("field_id") and cached.get("options"):
                status_field = cached
            else:
                status_field = get_project_status_field(project_id, token)
                cfg["project_status_field"] = status_field
                save_config(cfg)
                log(f"Loaded Status field — options: {list(status_field['options'].keys())}")
        except Exception as e:
            log(f"Warning — could not load Status field: {e}. Board statuses won't be updated.")

    created_count = 0
    updated_count = 0
    synced_count  = 0

    for task in tasks:
        try:
            if not task.get("github_issue_number"):
                if task.get("status") in ("pending", "in_progress", "blocked"):
                    issue = create_github_issue(task, cfg)
                    task["github_issue_number"] = issue["number"]
                    task["github_issue_url"]    = issue["html_url"]
                    task["github_node_id"]      = issue.get("node_id", "")

                    if project_id and task.get("github_node_id"):
                        try:
                            item_id = add_issue_to_project(project_id, task["github_node_id"], token)
                            task["github_project_item_id"] = item_id
                            log(f"Added issue #{issue['number']} to project '{cfg.get('project_name', '')}'")

                            if status_field and item_id:
                                board_status = task_status_to_board(task)
                                update_project_item_status(project_id, item_id, board_status, status_field, token)
                        except Exception as e:
                            log(f"Warning — could not add to project: {e}")

                    created_count += 1

            else:
                changed = sync_from_github(task, cfg)
                if changed:
                    synced_count += 1

                update_github_issue(task, cfg)
                updated_count += 1

                if project_id and status_field:
                    item_id = task.get("github_project_item_id")

                    if not item_id and task.get("github_node_id"):
                        try:
                            item_id = find_project_item_id(project_id, task["github_node_id"], token)
                            if item_id:
                                task["github_project_item_id"] = item_id
                                log(f"Found project item ID for issue #{task['github_issue_number']}: {item_id[:12]}…")
                        except Exception as e:
                            log(f"Warning — could not find project item ID for issue #{task['github_issue_number']}: {e}")

                    if item_id:
                        try:
                            board_status = task_status_to_board(task)
                            update_project_item_status(project_id, item_id, board_status, status_field, token)
                        except Exception as e:
                            log(f"Warning — could not update board status for issue #{task['github_issue_number']}: {e}")

                output_file = OUTPUTS_DIR / f"{task['id']}.md"
                if output_file.exists() and not task.get("needs_review"):
                    post_issue_comment(task, cfg)

        except Exception as e:
            log(f"Error processing task '{task.get('title')}': {e}")

    write_tasks(data)
    log(f"Sync complete — {created_count} created, {updated_count} updated, {synced_count} pulled from GitHub")

# ── Setup wizard ──────────────────────────────────────────────────────────────

def run_setup():
    print("\n🔧  GitHub Sync Setup\n")

    cfg = {}
    if CONFIG_FILE.exists():
        with open(CONFIG_FILE) as f:
            cfg = json.load(f)

    token = input(f"GitHub Personal Access Token (classic, repo+project scopes)\n  [{cfg.get('github_token','not set')}]: ").strip()
    if token:
        cfg["github_token"] = token

    username = input(f"Your GitHub username (for default issue assignment)\n  [{cfg.get('github_username','')}]: ").strip()
    if username:
        cfg["github_username"]  = username
        cfg["default_assignee"] = username

    org = input(f"GitHub org or username that owns the repo\n  [{cfg.get('org','')}]: ").strip()
    if org:
        cfg["org"] = org

    repo = input(f"Repository name to sync issues into\n  [{cfg.get('repo','')}]: ").strip()
    if repo:
        cfg["repo"] = repo

    project_name = input(f"GitHub Projects v2 board name (leave blank to skip)\n  [{cfg.get('project_name','')}]: ").strip()
    if project_name:
        cfg["project_name"] = project_name
    elif "project_name" not in cfg:
        cfg["project_name"] = ""

    save_config(cfg)
    print("\n✅  Config saved to github_config.json")

    print("\n🔍  Validating token…")
    try:
        me = gh_get(f"{REST_BASE}/user", cfg["github_token"])
        print(f"✅  Authenticated as: {me['login']}")
    except Exception as e:
        print(f"❌  Token validation failed: {e}")
        return

    if cfg.get("project_name"):
        try:
            project_id = get_project_id(cfg["org"], cfg["project_name"], cfg["github_token"])
            cfg["project_id"] = project_id
            save_config(cfg)
            print(f"✅  Found project '{cfg['project_name']}' (ID: {project_id})")
        except Exception as e:
            print(f"⚠️   Could not find project: {e}")
            print("    Make sure the project exists and your token has 'project' scope.")

        if cfg.get("project_id"):
            try:
                status_field = get_project_status_field(cfg["project_id"], cfg["github_token"])
                cfg["project_status_field"] = status_field
                save_config(cfg)
                print(f"✅  Found Status field — options: {list(status_field['options'].keys())}")
            except Exception as e:
                print(f"⚠️   Could not load Status field: {e}")

    print(f"\n🏷️   Setting up labels in {cfg['org']}/{cfg['repo']}…")
    ensure_labels(cfg["org"], cfg["repo"], cfg["github_token"])
    print("✅  Labels ready.")

    print("\n🎉  Setup complete! Run `python3 github_sync.py` to start syncing.\n")

# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    if "--setup" in sys.argv:
        run_setup()
    elif "--comment" in sys.argv:
        idx = sys.argv.index("--comment")
        if idx + 1 >= len(sys.argv):
            print("Usage: python3 github_sync.py --comment <task-id>")
            sys.exit(1)
        task_id = sys.argv[idx + 1]
        cfg  = load_config()
        data = read_tasks()
        task = next((t for t in data["tasks"] if t["id"] == task_id), None)
        if not task:
            print(f"❌ Task {task_id} not found")
            sys.exit(1)
        post_issue_comment(task, cfg)
        write_tasks(data)

        project_id   = cfg.get("project_id")
        status_field = cfg.get("project_status_field")
        token        = cfg["github_token"]
        if project_id and status_field:
            item_id = task.get("github_project_item_id")
            if not item_id and task.get("github_node_id"):
                try:
                    item_id = find_project_item_id(project_id, task["github_node_id"], token)
                    if item_id:
                        task["github_project_item_id"] = item_id
                        write_tasks(data)
                except Exception:
                    pass
            if item_id:
                try:
                    update_project_item_status(project_id, item_id, "Needs Review", status_field, token)
                except Exception as e:
                    log(f"Warning — could not set board status to Needs Review: {e}")
    else:
        run_sync()
