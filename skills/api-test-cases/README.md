# api-test-cases · Quick Read for Humans

[English](README.md) · [中文文档](README-zh.md)

> For the AI → [SKILL.md](SKILL.md) (the single source for the flow, gates and commands)
> For humans → this file: what it can do, how to ask the AI, and how to resume in a new conversation

## In One Sentence

Writes `test_cases.md` (plain-language cases) from a PRD or API code, then turns it into **a Postman collection Newman can run, plus one clear, unified HTML test report**. Optionally adds **an xmind of tested results** and **Newman report screenshots from several environments** embedded in the xmind. You can also ask for **just the HTML report**.

| ✅ Does | ❌ Does not |
|--------|--------|
| Draft `test_cases.md` from a PRD or API code | Produce an xmind before running (it is only built from test results) |
| Break `test_cases.md` down into runnable steps + assertions | Write unit test code |
| Generate the collection, run Newman, write `test_cases.tested.md` | Modify a `test_cases.md` you already have |
| **Produce a unified HTML report automatically** (light theme, Chinese, filterable and searchable; expand a case to see request/assertions/response) | Guess your domain / token |
| **Produce only the HTML report in one step** (`--stage html`) | Commit screenshots / tokens to git |
| Optionally generate `test_cases.tested.xmind` | |
| Optionally capture several environments → `test_cases.tested.report.xmind`; environments can be added later | |

## Stages (can be run separately, or across conversations)

```
Draft         write cases   PRD or API code → test_cases.md (you confirm)
Stage A       first run     test_cases.md → cases.detailed.md (you confirm) → gen_collection.py → Newman → tested.md
Stage B       re-run        collection unchanged, service or data changed → also refreshes the unified HTML report
Stage C       xmind         tested.md → test_cases.tested.xmind (with placeholders for screenshots)
Stage D       screenshots   choose environments + fill in tokens → report cards captured and embedded in the xmind
Stage HTML    report only   collection.json → postman/test-report-<env>.html
Stage REPORT  rebuild       newman-report.json → postman/test-report.html (runs no tests)
```

> **The unified HTML report** is the main deliverable for people: `postman/test-report.html`. It is a single file with inline CSS/JS and no network dependencies, so a double-click opens it. It has a light theme, is in Chinese and grouped by section, with status filters, group filters, keyword search and expand-all. Each case card shows how it is tested, what is expected, and each step's request body, assertions ✓✕ and response body.
>
> **Stage D now captures this report too**: `capture_newman_report_shots.py` captures each `.step` element as a light-themed Chinese card, and that is the style embedded in the xmind. Newman's native `report-<env>.html` is kept as a compatibility archive (the old panel capture path still works as a fallback).
>
> **Stage HTML is a separate, lightweight entry point**: it needs no `test_cases.tested.md` / `newman-report.json` / `test_cases.tested.xmind`, generates no xmind or screenshots, needs no Playwright, and accepts a local `baseUrl`. If you only want HTML, use this instead of going through B→C→D.

The AI stops to ask you in only three places:

1. **Gate 1**: after writing the cases, it asks you to confirm (the drafted `test_cases.md` and the detailed `cases.detailed.md`)
2. **Gate 2**: if you want screenshots, it asks **at the start** which environments you want and has you fill in the remote `baseUrl` and token in `run_profiles.local.json` (**does not apply to stage HTML**). To get test / pre / prod in one go, fill in all three now; expired tokens are reported before anything runs
3. **Gate 3**: if Newman has FAILs, it asks whether to produce the xmind / screenshots anyway

## Running It Yourself, Without AI (stages B/C/D/HTML/REPORT)

```bash
SKILL=~/.claude/skills/api-test-cases   # change to where you installed it
WD=docs/orders

python3 $SKILL/tc2postman.py init --workdir $WD                    # first time
python3 $SKILL/tc2postman.py run  --workdir $WD --stage b          # re-run → tested.md + test-report.html
python3 $SKILL/tc2postman.py run  --workdir $WD --stage c          # xmind
python3 $SKILL/tc2postman.py run  --workdir $WD --stage d --only test   # screenshots (fill in run_profiles.local.json first)
python3 $SKILL/tc2postman.py run  --workdir $WD --stage html --only test # HTML only → test-report-test.html
python3 $SKILL/tc2postman.py run  --workdir $WD --stage report     # rebuild the unified report only (runs no tests)
python3 $SKILL/tc2postman.py check --workdir $WD --stage html      # HTML pre-check
```

- **Newman has FAILs**: `tested.md` and the unified HTML report are still written (with failure details), but it does not go on to the xmind / screenshots. To continue despite FAILs, add `--allow-fail`
- **Choosing environments**: `--only test,pre` runs only those listed; without it, every environment with a `baseUrl` runs. If you leave out one whose credentials are filled in, the output says so
- **Screenshots only**: `run --stage html,shots --only test,pre --reuse` runs the chosen environments and captures them in one go; an environment stage B has just run is not run again
- **Local addresses**: stage D rejects `127.0.0.1` / `localhost` by default (such screenshots cannot be delivered); add `--allow-local` if they are only for you. **Stage HTML does not need `--allow-local`** (it produces no deliverable screenshots)
- **Environment label in the report**: `--env-label "Test"` appears in the top-right corner of the report

### collection.json and environment.json

`gen_collection.py` generates both, with the same variables. Newman only uses `collection.json` (no `-e` needed); `environment.json` is for importing into the Postman desktop app to switch environments in the GUI. To change defaults, edit only `COLLECTION_VARIABLES` in `gen_collection.py`.

## What to Say to the AI (copy and paste)

**Draft: the API is not built yet, write cases from the PRD**
```
Follow the api-test-cases skill and write test_cases.md from this PRD. Do not run anything yet.
```

**Draft: the API is ready, write cases from the code**
```
Follow the api-test-cases skill and write smoke cases for the endpoints in services/<module>.
```

**Stage A: run from scratch**
```
Follow the api-test-cases skill and run stage A on docs/orders/test_cases.md:
write cases.detailed.md for me to confirm first, then gen_collection + newman, and produce test_cases.tested.md.
```

**Stage B: re-run only**
```
Follow the api-test-cases skill to re-run docs/orders and update test_cases.tested.md.
```

**Stage C: add the xmind**
```
Follow stage C of the api-test-cases skill and produce test_cases.tested.xmind for docs/orders.
```

**Stage D: add screenshots**
```
Follow stage D of the api-test-cases skill and capture the test environment for docs/orders (the token is already in run_profiles.local.json).
```

**Stage D, incremental: add pre-release only**
```
Follow stage D of the api-test-cases skill; for docs/orders add only pre and keep the existing test environment screenshots.
```

**HTML report only (lightest)**
```
Follow the api-test-cases skill and run stage HTML on docs/orders:
only produce postman/test-report-test.html, no xmind, no screenshots, using the local service.
```

**Rebuild the unified report (runs no tests)**
```
Follow the api-test-cases skill and run stage REPORT on docs/orders to regenerate the unified HTML report.
```

**Resuming in a new conversation**: tell the AI the directory, the current stage and this session's goal. It works out where to start from the files already in the directory.

## Local Dependencies (one-time)

```bash
npx --yes -p newman -p newman-reporter-html newman --version   # do not npm install inside postman/
pip install playwright && playwright install chromium          # only for stage D screenshots; not needed for the HTML report / stage HTML / REPORT
```
