# Task Agent

A personal productivity system that runs on your Mac, combining a local task dashboard with GitHub Issues sync and Claude Code AI integration.

**What it does:**
- Local web dashboard at `http://localhost:7777` to create and manage tasks
- Two-way sync with a GitHub repository and project board
- File attachments on tasks (CSV, PDF, images, etc.)
- Claude Code integration that lets an AI agent autonomously work through your task queue and deliver outputs

---

## How It Works

```
You (browser) → Dashboard → tasks.json → GitHub Issues → Project Board
                                 ↕
                          Claude Code agent
                          (reads tasks, does work, saves output)
```

Three components:

| Component | Purpose |
|---|---|
| `server.py` + `index.html` | Local Flask server + web UI on port 7777 |
| `github_sync.py` | Two-way sync to GitHub Issues + project board |
| `CLAUDE.md` | Instructions that turn Claude Code into your task agent |

---

## Prerequisites

- macOS (or any Unix system)
- Python 3.9+
- [Claude Code](https://claude.ai/code) installed
- A GitHub account with a Personal Access Token

---

## Installation

### 1. Clone the repo into your Claude config directory

```bash
git clone https://github.com/your-username/task-agent ~/.claude/tasks
```

### 2. Install dependencies

```bash
pip3 install -r ~/.claude/tasks/requirements.txt
```

### 3. Set up GitHub sync

```bash
python3 ~/.claude/tasks/github_sync.py --setup
```

This wizard will ask for:
- Your GitHub Personal Access Token (needs `repo` + `project` scopes — create one at [github.com/settings/tokens](https://github.com/settings/tokens))
- Your GitHub username
- The org/username and repo name where tasks should sync as Issues
- An optional GitHub Projects v2 board name (for status tracking)

Your config is saved to `github_config.json` (this file is gitignored — never committed).

### 4. Install the Claude instructions

Copy the CLAUDE.md file to your global Claude config:

```bash
cp ~/.claude/tasks/CLAUDE.md ~/.claude/CLAUDE.md
```

Or merge its contents into an existing `~/.claude/CLAUDE.md`.

### 5. (Optional) Create framework files

Create `~/.claude/framework/` with markdown files that give Claude context about you and your work:

```bash
mkdir -p ~/.claude/framework

# Tell Claude about your role
cat > ~/.claude/framework/ROLE.md << 'EOF'
# My Role

I am [your name], [your job title] at [your company].

My main responsibilities:
- [responsibility 1]
- [responsibility 2]

When working my tasks, prioritise [what matters most].
EOF

# Tell Claude about your company
cat > ~/.claude/framework/COMPANY.md << 'EOF'
# Company

[Company name] is a [description]. We [what you do].

Key context:
- [anything Claude should know]
EOF
```

### 6. Start the dashboard

```bash
bash ~/.claude/tasks/start.sh
```

Open [http://localhost:7777](http://localhost:7777) in your browser.

---

## Using the Dashboard

**Creating tasks:**
- Click **+ New Task**
- Set a title, description, priority (High / Medium / Low), and status
- Check "Involves outreach" if the task requires contacting another person — Claude will always ask for approval before acting on these
- Save, then reopen to attach files

**Task statuses:**
- `Pending` — ready to be worked
- `In Progress` — currently being worked
- `Blocked` — waiting on something external
- `Complete` — done

**Attachments:**
- Open an existing task, drag & drop files into the upload zone
- Accepted: CSV, XLSX, PDF, DOCX, PPTX, TXT, MD, JSON, PNG, JPG, WebP, GIF (max 50 MB)
- Claude reads attached files automatically when working a task

**GitHub sync:**
- Click **Sync GitHub** in the header to push/pull task status to Issues
- Task status maps to your project board automatically

---

## Using Claude as Your Task Agent

Once `CLAUDE.md` is in place, open Claude Code and ask it to work your tasks:

```
Work my task queue.
```

Claude will:
1. Load your framework files (role/company context)
2. Find the highest-priority pending task
3. Pause and ask for approval on any outreach tasks
4. Do the work
5. Save a deliverable to `outputs/<task-id>.md`
6. Post it as a GitHub issue comment
7. Mark the task complete and move to the next one

You can review all deliverables in the dashboard — tasks with output show a **View Output** button, and a **Needs Review** badge appears when the output has been posted to GitHub.

---

## File Structure

```
~/.claude/tasks/
├── server.py            # Flask API + static file server
├── index.html           # Dashboard UI
├── github_sync.py       # GitHub Issues + project board sync
├── start.sh             # Start the server
├── stop.sh              # Stop the server
├── tasks.json           # Task store
├── tasks.log            # Activity log
├── github_config.json   # Your GitHub credentials (gitignored)
├── requirements.txt     # Python dependencies
├── outputs/             # Deliverable files from Claude
│   └── <task-id>.md
└── uploads/             # Task attachments
    └── <task-id>/
        └── filename.pdf

~/.claude/
├── CLAUDE.md            # Agent instructions (copy from this repo)
└── framework/           # (optional) Role + company context files
    ├── ROLE.md
    └── COMPANY.md
```

---

## GitHub Sync Details

`github_sync.py` handles:

- **Push**: new tasks → new GitHub Issues (auto-assigned to you)
- **Pull**: if an issue is closed on GitHub, the task is marked complete locally
- **Labels**: `priority: high/medium/low`, `status: blocked/in-progress`, `outreach`, `needs-review`
- **Project board**: task status → board column (Todo / In Progress / Blocked / Done / Needs Review)

Run it manually anytime:

```bash
python3 ~/.claude/tasks/github_sync.py
```

Post a completed deliverable to GitHub:

```bash
python3 ~/.claude/tasks/github_sync.py --comment <task-id>
```

---

## API Reference

The local server exposes a simple REST API:

| Method | Path | Description |
|---|---|---|
| GET | `/api/tasks` | List all tasks (sorted by priority) |
| POST | `/api/tasks` | Create a task |
| PUT | `/api/tasks/<id>` | Update a task |
| DELETE | `/api/tasks/<id>` | Delete a task |
| GET | `/api/tasks/<id>/output` | Get the markdown output file |
| POST | `/api/tasks/<id>/attachments` | Upload a file attachment |
| GET | `/api/tasks/<id>/attachments/<filename>` | Download an attachment |
| DELETE | `/api/tasks/<id>/attachments/<filename>` | Remove an attachment |
| POST | `/api/github-sync` | Trigger a GitHub sync |
| GET | `/api/log` | Get the last 200 log lines |

---

## Security Notes

- The server binds to `127.0.0.1` only — not accessible on your network
- `github_config.json` is gitignored and stays local
- Never commit your GitHub token
- The outreach flag exists specifically so Claude cannot contact anyone without your explicit approval

---

## Troubleshooting

**Dashboard not loading:**
```bash
# Check if the server is running
cat ~/.claude/tasks/server.pid
# View logs
cat ~/.claude/tasks/server.stdout.log
# Restart
bash ~/.claude/tasks/stop.sh && bash ~/.claude/tasks/start.sh
```

**GitHub sync failing:**
```bash
# Re-run setup to check/update credentials
python3 ~/.claude/tasks/github_sync.py --setup
```

**Claude not finding tasks:**
Make sure `~/.claude/CLAUDE.md` exists and contains the agent instructions from `CLAUDE.md` in this repo.

---

## Inspiration

Built by [Hugh Russell-Parsons](https://github.com/hughrpswym) at [Swym](https://swym.it) as an internal APAC growth tool. Open-sourced so anyone can run their own AI-powered task agent.
