# Backend Skills

[English](README.md) · [中文](README-zh.md)

Agent skills I built and used in my day-to-day backend work at Tencent, cleaned up so anyone can use them.
They cover the loop around the code: check that the data supports a requirement, write test cases, run them and
hand over a readable report, then find out why something is slow or failing.

They work with [Claude Code](https://code.claude.com/docs/en/skills) and other agents that load `SKILL.md`
folders, such as CodeBuddy and Codex. Most of the instructions are written in Chinese; the agent follows them and
answers in whichever language you use.

> This is a personal project. It is not an official Tencent product and is not endorsed by Tencent. All hosts,
> table names and sample data are placeholders.

## Install

**Claude Code, as a plugin:**

```
/plugin marketplace add wenzhiTeo/skills
/plugin install backend-skills@wenzhiteo
```

**Any agent, from a clone:**

```bash
git clone https://github.com/wenzhiTeo/skills.git backend-skills
cd backend-skills
./install.sh                       # links every skill into ~/.claude/skills
```

Other options: `--target codebuddy`, `--target codex`, `--dir <folder>`, `--copy`, or name only the skills you want
(`./install.sh db-query api-doc`). `./install.sh --uninstall` removes the links. Existing skills are never
overwritten. Update with `git pull`. Use the plugin or the clone, not both.

The installer is a bash script for macOS and Linux. On Windows, use WSL or copy the folders in `skills/` yourself.

## Skills

| Skill | What it does | Try saying |
|---|---|---|
| [`requirement-data-review`](skills/requirement-data-review/SKILL.md) | Probes the real tables before you write code and lists the questions to settle | "Can these two tables support this requirement?" |
| [`question-xmind`](skills/question-xmind/SKILL.md) | Turns a question list into a follow-up document and an XMind map | "Make these questions into an xmind" |
| [`prd-test-cases-xmind`](skills/prd-test-cases-xmind/SKILL.md) | Writes black-box acceptance cases from a PRD, before development | "Write test cases for this PRD" |
| [`test-cases-xmind`](skills/test-cases-xmind/SKILL.md) | Writes smoke cases from finished API code | "Write smoke tests for these endpoints" |
| [`test-cases-to-postman`](skills/test-cases-to-postman/SKILL.md) | Turns cases into a Postman collection, runs Newman and writes an HTML report | "Convert to postman and run newman" |
| [`wecom-sheet-fill`](skills/wecom-sheet-fill/SKILL.md) | Fills a WeCom online sheet cell by cell, screenshots included, and checks each cell | "Put the screenshots in the test sheet" |
| [`api-doc`](skills/api-doc/SKILL.md) | Writes and updates API docs from code, with real responses | "Write the API doc for this endpoint" |
| [`db-query`](skills/db-query/SKILL.md) | Read-only SQL on BigQuery, MySQL and PostgreSQL; stops expensive BigQuery scans | "How many orders came in yesterday?" |
| [`trace-diagnosis`](skills/trace-diagnosis/SKILL.md) | Finds the slow call in a SkyWalking trace and checks a fix with a load test | "Why is this endpoint slow? Here's the trace" |
| [`cls-alert-check`](skills/cls-alert-check/SKILL.md) | Checks Tencent Cloud CLS logs to decide whether an alert is real, using your own rules | "Is this alert real?" plus a trace ID |
| [`dev-knowledge`](skills/dev-knowledge/SKILL.md) | Saves and searches short development notes in a Markdown or Obsidian folder | "Save this as a note" |

How they fit together:

```text
requirement ──→ requirement-data-review ──→ question-xmind
PRD ──────────→ prd-test-cases-xmind ──┐
API code ─────→ test-cases-xmind ──────┴─→ test-cases-to-postman ──→ wecom-sheet-fill
slow or failing endpoint ──→ cls-alert-check / trace-diagnosis ──→ dev-knowledge
```

## Requirements and setup

The four review and test-case skills and `api-doc` need nothing beyond Python 3.9. The others need their own tools:

| Skill | Needs | Your settings, in `~/.config/agent-skills/` |
|---|---|---|
| `db-query` | [uv](https://docs.astral.sh/uv/); `bq` for BigQuery | `db-query/connections.json`, `db-query/credentials.env` |
| `cls-alert-check` | Node.js, uv | `cls-alert-check/topics.json`, `credentials.env`, `user-rules.md` |
| `dev-knowledge` | Python 3.9 | `dev-knowledge/config.json` |
| `test-cases-to-postman` | Node.js; Playwright for screenshots | none; each test folder has its own `run_profiles.local.json` |
| `wecom-sheet-fill` | `playwright-cli` and a WeCom login | none |
| `trace-diagnosis` | SkyWalking; Go for the load test | none |

The first time you use a skill that needs settings, the agent tells you what to create. Example files are in each
skill's `config/` folder. `./install.sh --check` shows which tools you have.

**Keep credentials out of the repository and out of chat.** Fill in `credentials.env` yourself, set it to
`chmod 600`, and use read-only accounts. `cls-alert-check` expects a specific log layout; map your own field names in
`topics.json`.

## License

[MIT](LICENSE)
