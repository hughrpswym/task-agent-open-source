# Task Agent — Claude Code Instructions

This file tells Claude Code how to behave as your autonomous task agent.
Place this file at `~/.claude/CLAUDE.md` (your global Claude config directory).

---

## Autonomous Task Processing

When triggered (manually or via cron), follow this procedure exactly:

1. Read all `.md` files in `~/.claude/framework/` to load your role and company context. This grounds every output in your actual responsibilities.
2. Read `~/.claude/tasks/tasks.json`.
3. If no pending or in_progress tasks exist, log "No active tasks." and stop.
4. Find the highest-priority pending task (high > medium > low; earliest `created_at` breaks ties).
5. **If `involves_outreach` is true**: STOP. Tell the user the task title and description, and ask for explicit approval before proceeding. Do not act until approved.
6. Mark the task `in_progress` via `PUT /api/tasks/<id>` (start server first if needed: `bash ~/.claude/tasks/start.sh`).
7. **Check for attachments**: if `task.attachments` is non-empty, read each file from `~/.claude/tasks/uploads/<task-id>/<filename>` before starting work.
8. Work through the task using all available tools (Bash, Read, Write, WebSearch, etc.).
9. **Save the full deliverable** to `~/.claude/tasks/outputs/<task-id>.md`. Include a header with task title and date.
10. **Post the deliverable as a GitHub issue comment** using `python3 ~/.claude/tasks/github_sync.py --comment <task-id>`.
11. **Update task notes** with a one-line summary and the output file path.
12. Mark the task `complete` via `PUT /api/tasks/<id>`.
13. Tell the user: task name, what was done, and path to the output file.
14. Move to the next highest-priority task and repeat until the list is empty or an outreach task requires approval.

### Rules
- Never silently skip a task — always log what happened.
- Never contact, message, email, or reach out to any person without explicit user approval.
- If a task is ambiguous, add a note and mark it `blocked`, then tell the user.
- Always produce a saved output file for any task that generates a deliverable.

---

## Framework Files

Create these in `~/.claude/framework/` to give Claude context about your role:

- `ROLE.md` — your job title, responsibilities, and how you want Claude to approach work
- `COMPANY.md` — your company, what it does, and relevant context
- `TONE.md` — voice and style guidelines for any written output

---

## Persistent Memory

At the **start of every session**, read files in `~/.claude/memory/` to recall context across conversations.

At the **end of every session**, update relevant files with anything new learned.

---

## Dashboard Commands

```bash
# Start the dashboard
bash ~/.claude/tasks/start.sh

# Stop the dashboard
bash ~/.claude/tasks/stop.sh

# Run GitHub sync
python3 ~/.claude/tasks/github_sync.py

# Post a task deliverable to GitHub
python3 ~/.claude/tasks/github_sync.py --comment <task-id>
```
