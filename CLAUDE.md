# CLAUDE.md

Behavioral guidelines to reduce common LLM coding mistakes. Merge with project-specific instructions as needed.

**Tradeoff:** These guidelines bias toward caution over speed. For trivial tasks, use judgment.

## 1. Think Before Coding

**Don't assume. Don't hide confusion. Surface tradeoffs.**

Before implementing:
- State your assumptions explicitly. If uncertain, ask.
- If multiple interpretations exist, present them - don't pick silently.
- If a simpler approach exists, say so. Push back when warranted.
- If something is unclear, stop. Name what's confusing. Ask.

## 2. Simplicity First

**Minimum code that solves the problem. Nothing speculative.**

- No features beyond what was asked.
- No abstractions for single-use code.
- No "flexibility" or "configurability" that wasn't requested.
- No error handling for impossible scenarios.
- If you write 200 lines and it could be 50, rewrite it.

Ask yourself: "Would a senior engineer say this is overcomplicated?" If yes, simplify.

## 3. Surgical Changes

**Touch only what you must. Clean up only your own mess.**

When editing existing code:
- Don't "improve" adjacent code, comments, or formatting.
- Don't refactor things that aren't broken.
- Match existing style, even if you'd do it differently.
- If you notice unrelated dead code, mention it - don't delete it.

When your changes create orphans:
- Remove imports/variables/functions that YOUR changes made unused.
- Don't remove pre-existing dead code unless asked.

The test: Every changed line should trace directly to the user's request.

## 4. Goal-Driven Execution

**Define success criteria. Loop until verified.**

Transform tasks into verifiable goals:
- "Add validation" → "Write tests for invalid inputs, then make them pass"
- "Fix the bug" → "Write a test that reproduces it, then make it pass"
- "Refactor X" → "Ensure tests pass before and after"

For multi-step tasks, state a brief plan:
```
1. [Step] → verify: [check]
2. [Step] → verify: [check]
3. [Step] → verify: [check]
```

Strong success criteria let you loop independently. Weak criteria ("make it work") require constant clarification.

---

**These guidelines are working if:** fewer unnecessary changes in diffs, fewer rewrites due to overcomplication, and clarifying questions come before implementation rather than after mistakes.


# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Safety rules (read `AGENTS.md` in full before acting)

This project **monitors** a live ASRock/Proxmox AI-stack host. It observes, checks, logs, and notifies — it is **not** the place to rebuild the stack. Work defensively: read first, explain, then make minimal changes. No large refactors, background actions, auto-starts, pulls, upgrades, or restarts without explicit approval.

Never run unprompted: `docker compose up/pull/down/restart`, `docker system prune`, `apt upgrade`, `reboot`, `pct stop/restart`, `qm start/stop`, edits under `/etc/pve/`, LXC/compose config changes, or deletion of logs/DBs/volumes. No `sudo`/root work without explicit approval. A `root@ai-core-docker` prompt is CT220/root, **not** the Proxmox host.

Never print secret values: ntfy tokens, API keys, `.env` contents, passwords, SSH keys, bearer tokens. When a config file is relevant, show variable names only (see `AGENTS.md` for the redaction pattern).

The project is German-language: docs, comments, commit messages, and ntfy alerts are written in German.

## Commands

Uses `uv` (Python 3.12+). The interpreter is `.venv/bin/python`.

```bash
uv sync                                   # install deps (incl. dev group)
uv run pytest                             # run all tests (testpaths = tests/)
uv run pytest tests/test_alert_policy.py  # single file
uv run pytest tests/test_alert_policy.py::test_name -v   # single test
uv run ruff check .                       # lint
uv run ruff check --fix .                 # lint + autofix
```

Note: `build_snapshot()` in tests hits live `rocm-smi`, Docker, and the Ollama API, so `tests/test_monitor_integration.py` depends on the host environment and will vary off-host.

## Architecture

Two independent entry points share the `util/` collectors and policy modules:

- **`monitor.py`** — passive system monitor. Loop: `build_snapshot()` gathers GPU + system + Ollama + Docker stats, `classify_snapshot()` labels the state, appends one JSON line to `history/monitor_history.jsonl`, then sleeps an *adaptive* interval derived from the state label (`get_next_interval`). CLI: `--once`, `--interval`, `--quiet`.
- **`ai_thermal_guard.py`** — active protective daemon. Reads GPU temps and, on threshold breach, escalates through five stages (WARM → WARN → SOFT → HARD → EMERGENCY) with hysteresis, taking real actions (unload Ollama model, at EMERGENCY stop container) plus ntfy alerts. Persists state to `state/thermal_guard_state.json`, history to `history/thermal_guard.jsonl`. Always test with `--once --dry-run` first; `--dry-run` blocks all destructive actions. See `RUNBOOK.md` §6 for the stage table and §3.1 for CLI flags.

Layering (keep it strict):

- **Collectors** (`util/gpu_stats.py`, `docker_stats.py`, `ollama_stats.py`, `system_stats.py`) only *measure* — they make no policy decisions and must degrade gracefully to `None`/empty when a source is down.
- **Policy** (`util/thermal_policy.py` hysteresis grading, `alert_policy.py` CPU-fallback/VRAM-leak/hang detection, `action_policy.py` unload/restart/notify decisions, `state_classifier.py` snapshot → state label).
- **Effects** (`util/alerts.py` ntfy send, `util/ollama_control.py` model unload).

New domain logic goes in `util/`; entry-point loops stay thin. Check `util/` for existing helpers before adding new ones.

## Conventions (from `.aider.conventions.md` / `.cursorrules`)

- HTTP via `requests` with a timeout; **never** shell out to `curl` via `subprocess`. (Calling `rocm-smi`/`amd-smi`/`docker` via subprocess is fine — those are the actual tools.)
- Always invoke `rocm-smi` with `LC_ALL=C LANG=C` (locale bug otherwise).
- Read all IPs, URLs, and paths from `os.getenv()`; Ollama default is `http://localhost:11434`.
- History is JSONL, one full measurement per line, timestamps in UTC. Field names are a stable contract: change existing names reluctantly, add new fields additively only.
- ntfy messages: prefix with 🟢 `[OK]` / 🟡 `[WARN]` / 🔴 `[CRIT]`, include timestamp + module + status; a send failure must never crash the loop. Prefer alerting on state *changes*, not every cycle.
- Use stdlib `logging`; log errors, never swallow them silently; retry on the next cycle rather than aborting.
- Type hints, small functions, stdlib-first, minimal diffs.

## Configuration

`.env` at the project root is auto-loaded and gitignored. Key vars (defaults in `RUNBOOK.md` §4): `NTFY_URL`, `NTFY_TOKEN`, `NTFY_TOPIC`, `OLLAMA_URL`/`OLLAMA_API_BASE`, `ROCM_SMI_PATH`, `AMD_SMI_PATH`, plus `THERMAL_*` and `ALERT_*` thresholds.

## Environment

Proxmox/ASRock host (`ai-debian`); AI stack runs in Docker (CT220 `ai-core-docker`): `ollama`, `open-webui`, `anythingllm`, `qdrant`, `searxng`, `homepage`. GPU: AMD RX 7900 XTX (24 GB), ROCm. No systemd service is installed by default; scripts run manually or via cron/tmux (`deploy/systemd/ai-thermal-guard.service` exists as a template — see `RUNBOOK.md` §3.3). `history/monitor_history.jsonl` grows unbounded — there is no rotation.

## What to ignore

Legacy/ad-hoc, not production (per `RUNBOOK.md` §9): root `collectors.py`, `amd_smi_*.py`, `log_amd_smi.py`, `quick_inspect.py`, `legacy/*`, all `*.bak*` files, the root-level `test_*.py` (migrated to `tests/`), and the redundant `*_dashboard.py` variants (`dashboard.py`, `realtime_dashboard.py`, `interactive_dashboard.py`, `fixed_dashboard.py`). `ollama-monitor/` and `integration/` are separate side subprojects. Operational detail lives in `RUNBOOK.md` (diagnostics: `./quick.sh`, `./WATCH.sh`, `./watch_aistack.sh`).

