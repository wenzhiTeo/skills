# Backend Skills

[English](README.md) · [中文](README-zh.md)

Agent skills I built and used in my day-to-day backend work at Tencent, cleaned up so anyone can use them.
They cover the loop around the code: check that the data supports a requirement, write test cases, run them and
hand over a readable report, then find out why something is slow or failing.

They work with [Claude Code](https://code.claude.com/docs/en/skills) and other agents that load `SKILL.md`
folders, such as CodeBuddy and Codex. Most of the instructions are written in Chinese; the agent follows them and
answers in whichever language you use.

> This is a personal project. It is not an official Tencent product and is not endorsed by Tencent. The
> repository contains no passwords, tokens or accounts; you use your own.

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
| [`api-test-cases`](skills/api-test-cases/SKILL.md) | Writes test cases from a PRD or from API code, turns them into a Postman collection, runs Newman and writes an HTML report | "Write test cases for this PRD", "Convert to postman and run newman" |
| [`wecom-sheet-fill`](skills/wecom-sheet-fill/SKILL.md) | Fills a WeCom online sheet cell by cell, screenshots included, and checks each cell | "Put the screenshots in the test sheet" |
| [`api-doc`](skills/api-doc/SKILL.md) | Writes and updates API docs from code, with real responses | "Write the API doc for this endpoint" |
| [`db-query`](skills/db-query/SKILL.md) | Read-only SQL on BigQuery, MySQL and PostgreSQL; stops expensive BigQuery scans | "How many orders came in yesterday?" |
| [`trace-diagnosis`](skills/trace-diagnosis/SKILL.md) | Finds the slow call in a SkyWalking trace and checks a fix with a load test | "Why is this endpoint slow? Here's the trace" |
| [`cls-alert-check`](skills/cls-alert-check/SKILL.md) | Checks Tencent Cloud CLS logs to decide whether an alert is real, using your own rules | "Is this alert real?" plus a trace ID |
| [`dev-knowledge`](skills/dev-knowledge/SKILL.md) | Saves and searches short development notes in a Markdown or Obsidian folder | "Save this as a note" |

### From real projects

Written for the projects I work on and published as they are. The databases and sites they name need an account
there, so read them as worked examples, or change the names and use them in your own project.

| Skill | What it does | Try saying |
|---|---|---|
| [`opinion-backend-dev`](skills/opinion-backend-dev/SKILL.md) | How I judge, write, review and commit code in three real Go backends: principles, code style, pitfalls | "Review the staged changes" |
| [`db-guide`](skills/db-guide/SKILL.md) | BigQuery query patterns for Go backends: Top N, filters, KPI comparison, time zones | "How should I write this Top N query?" |
| [`opinion-db-query`](skills/opinion-db-query/SKILL.md) | Read-only SQL on the opinion databases; `bq-opinion` and `mysql-opinion` are shortcuts to it | "Run this SQL on release" |
| [`custom-summary-trace`](skills/custom-summary-trace/SKILL.md) | Follows one AI summary task through its tables to find where it got stuck | "Why did this scheduled summary not arrive?" |
| [`gpt-daily-report`](skills/gpt-daily-report/SKILL.md) | Daily status report for a GPT task system: failures, causes, trends | "Write today's GPT report" |
| [`browser-token-fill`](skills/browser-token-fill/SKILL.md) | Takes the login state from your own Chrome into the test config; the token never enters the chat (macOS) | "The token expired, log in again" |
| [`iwiki-sync`](skills/iwiki-sync/SKILL.md) | Publishes local Markdown docs to iWiki and skips unchanged ones | "Sync this doc to iwiki" |

[`repos/`](repos) holds skills that live inside one repository: `api-create` and `code-review` for two backends, plus
`component-sql-generator`, `data-fetch-backend` and `data-fetch-checklist`. `install.sh` does not install these; copy
the ones you want into your project's skills folder.

How they fit together:

```text
requirement ──→ requirement-data-review ──→ question-xmind
PRD or API code ──→ api-test-cases ──→ wecom-sheet-fill
slow or failing endpoint ──→ cls-alert-check / trace-diagnosis ──→ dev-knowledge
```

## Requirements and setup

`requirement-data-review`, `question-xmind` and `api-doc` need nothing beyond Python 3.9. The others need their own tools:

| Skill | Needs | Your settings, in `~/.config/agent-skills/` |
|---|---|---|
| `db-query` | [uv](https://docs.astral.sh/uv/); `bq` for BigQuery | `db-query/connections.json`, `db-query/credentials.env` |
| `cls-alert-check` | Node.js, uv | `cls-alert-check/topics.json`, `credentials.env`, `user-rules.md` |
| `dev-knowledge` | Python 3.9 | `dev-knowledge/config.json` |
| `api-test-cases` | Node.js; Playwright for screenshots | none; each test folder has its own `run_profiles.local.json` |
| `wecom-sheet-fill` | `playwright-cli` and a WeCom login | none |
| `trace-diagnosis` | SkyWalking; Go for the load test | none |
| `opinion-db-query`, `custom-summary-trace` | Python packages named by the script, uv, `bq`, `mysql` | `config/credentials.env` in the `opinion-db-query` folder (git-ignored) |
| `browser-token-fill` | macOS, Chrome | `config/environments.local.json` in its folder (git-ignored) |
| `iwiki-sync` | Playwright and an iWiki login | none |

The first time you use a skill that needs settings, the agent tells you what to create. Example files are in each
skill's `config/` folder. `./install.sh --check` shows which tools you have.

**Keep credentials out of the repository and out of chat.** Fill in `credentials.env` yourself, set it to
`chmod 600`, and use read-only accounts. `cls-alert-check` expects a specific log layout; map your own field names in
`topics.json`.

## License

[MIT](LICENSE)
