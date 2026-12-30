---
name: agent-delegate
description: Delegate coding or reviews from the main agent to Codex CLI, Devin CLI, Claude Code CLI, or Google Antigravity CLI (agy). Save Markdown results and private per-session logs on Linux/macOS or Windows PowerShell 7.
---

# Agent delegate (Codex / Devin / Claude Code / Antigravity)

The main agent (whichever agent loaded this skill) remains the planner and final reviewer. Delegate only independent work. **Never relay a full child-agent terminal transcript into the main agent.**

When the backend matches the main agent (Claude Code calling `claude`, Codex calling `codex`), prefer native subagents unless a separate, resumable session record is needed. Delegation can outlast a foreground command timeout, so run the script in the background when the host supports it.

- **Default priority.** Choose Devin last among suitable delegation backends. Follow an explicit user instruction to use or prioritize Devin for the current task.
- **When to request approval.** Without existing user authorization, ask to use Devin only when the task explicitly requires a Claude model, Claude Code and AGY both have insufficient quota for the required work, and the other available models cannot meet the task requirements. Explain the quota limits and why the alternatives are inadequate, then wait for explicit approval before calling Devin.
- **Scope of approval.** An explicit instruction to use, allow, or prioritize Devin for the current task authorizes it within the stated scope. Permission to use Devin keeps its default priority. Apply the same authorization rules to new and resumed sessions.

Run from the **target project's directory**, with a UTF-8 task file (`.md` recommended):

```bash
# Linux / macOS
bash ~/.agents/skills/agent-delegate/scripts/delegate.sh codex /tmp/task.md
bash ~/.agents/skills/agent-delegate/scripts/delegate.sh devin /tmp/task.md
bash ~/.agents/skills/agent-delegate/scripts/delegate.sh claude /tmp/task.md
bash ~/.agents/skills/agent-delegate/scripts/delegate.sh agy /tmp/task.md
# Continue an existing session (third argument is the native session ID)
bash ~/.agents/skills/agent-delegate/scripts/delegate.sh agy /tmp/followup.md SESSION_ID
```

```powershell
# Windows / PowerShell 7+
pwsh -NoProfile -File "$HOME/.agents/skills/agent-delegate/scripts/delegate.ps1" codex C:/tasks/task.md
pwsh -NoProfile -File "$HOME/.agents/skills/agent-delegate/scripts/delegate.ps1" devin C:/tasks/task.md
pwsh -NoProfile -File "$HOME/.agents/skills/agent-delegate/scripts/delegate.ps1" claude C:/tasks/task.md
pwsh -NoProfile -File "$HOME/.agents/skills/agent-delegate/scripts/delegate.ps1" agy C:/tasks/task.md
# To resume: append the native SESSION_ID as the last argument.
```

- **Codex** uses `codex exec --json`, reads the task from stdin, takes the native ID from the `thread.started` event, and resumes with `codex exec resume`. Success requires `turn.completed` and a nonempty final message. Sandbox and approval settings come from the user's Codex configuration. Run from a Git repository that Codex accepts. Set `DELEGATE_CODEX_MODEL` to override the configured model.
- **Devin** uses `--print` with ATIF `--export`. **Claude Code** uses `--print --output-format json`. **Antigravity** uses headless `stream-json` input and output, sends one task on stdin, and resumes with `--conversation`. Use an authenticated `agy` that supports `--input-format stream-json`. [Antigravity headless mode](https://antigravity.google/docs/cli/headless/)
- On Linux, set `DELEGATE_AGY_CONTROLLED_WORKSPACE` to the absolute working directory to request `--dangerously-skip-permissions` for AGY's Default Agent. Use an existing isolated container with private PID, IPC, and network namespaces, a read-only overlay root, non-root execution, no capabilities, no new privileges, seccomp, and separate writable mounts for the workspace and `$HOME/.cache/agent-tmp`. The container operator controls outbound network access. If the adapter cannot verify the local constraints, AGY uses its normal permissions. Keep the main agent's sandbox and approvals in force.
- On Linux, AGY captures stdout and stderr under `$HOME/.cache/agent-tmp` and saves both to the run record. The adapter checks the process exit code, terminal JSON status, nonempty response, and `denied_actions` when present.
- Per invocation: `<log-root>/<agent>/<session-id>/<run-id>/result.md`, `status.json`, `task.md`, `stdout.log`, `stderr.log`. Devin also saves `transcript.json` (ATIF). Reusing a session creates **another run directory**, never overwriting earlier output.
- Claude's native ID comes from `session_id` in the JSON output. Antigravity's comes from `result.conversation_id` in the final event. Devin's comes from the ATIF export or a best-effort comparison of `devin list --format json` before and after the run. Runs without a known native ID go to `unresolved/<run-id>`.
- The main agent receives status, the native ID if known, artifact paths, and up to the last **1,500 UTF-8 bytes** of `result.md`. The complete Markdown result stays on disk. Codex uses `--output-last-message`, Claude takes the JSON `result` field and Antigravity takes the final event's `result.response`. Devin uses cleaned print-mode stdout, which can include more than the final reply. Read specific log sections on error and verify the work with Git diff and focused tests.
- Default logs: Linux `~/.local/state/agent-delegate/runs`; Windows `%LOCALAPPDATA%/codex-agent-delegate`. Override with `DELEGATE_LOG_DIR`. Logs may contain secrets: keep them private.
- Linux gives each run its own `TMPDIR` under `~/.cache/agent-tmp/delegate/managed-v1` and holds a run-directory lock across delegated CLI execution. Successful scratch is reclaimed immediately when unlocked. Failed scratch expires after 3 days. Interrupted runs expire 3 days after cleanup first observes them unlocked. Completed results and logs expire after 7 days on success and 14 days on failure. Numeric metrics in `~/.local/state/agent-delegate/metrics` expire after 90 days. Archive durable project evidence separately.
- On managed Linux hosts, the `agent-delegate-cleanup.timer` user unit invokes `scripts/cleanup-linux.py` daily for the default roots. Overridden roots require a matching cleanup invocation with `--runs`, `--cache` and `--metrics`. Cleanup uses nonblocking run locks and skips historical unmarked runs and native CLI data.
- Default Devin model `claude-opus-5-5-high`; override with `DELEGATE_DEVIN_MODEL`. Scripts preserve the previous Devin `smart` permission mode and workspace-trust override; review that policy before use. Do not automatically escalate CLI permissions.
- Claude `--print` is **not** an attachable `claude --bg` Agent View session. Use official background mode separately for live monitoring; keep any status polling output equally bounded.
