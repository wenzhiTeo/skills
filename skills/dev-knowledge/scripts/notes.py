#!/usr/bin/env python3
"""Search, check and add development notes. Standard library only.

  notes.py where                                          print the notes folder
  notes.py search ["words"] [--project P] [--type T] [--tag T] [--since YYYY-MM-DD] [--limit 10]
  notes.py add --to <relative path> [--update]            note text from stdin; rejected if the format is wrong
  notes.py check                                          list notes that do not follow the format

The folder comes from $DEV_NOTES_DIR, else "notes_dir" in ~/.config/agent-skills/dev-knowledge/config.json.
"""
import argparse
import datetime
import json
import os
import re
import sys
from pathlib import Path

CONFIG = Path(os.path.expanduser(os.environ.get("AGENT_SKILLS_CONFIG") or "~/.config/agent-skills")) / "dev-knowledge" / "config.json"
TYPES = ("patterns", "troubleshoot", "decisions")
TYPE_TAGS = ("模式", "踩坑", "方案", "技巧", "pattern", "pitfall", "decision", "tip")
FILE_RE = re.compile(r"\d{4}-\d{2}-\d{2}-[a-z0-9]+(?:-[a-z0-9]+)*\.md")
SECRET_RE = re.compile(
    r"AKID\w{13,}|AKIA[A-Z0-9]{16}|AIza[\w-]{30,}|\bsk-[\w-]{20,}|gh[pousr]_\w{30,}|xox[baprs]-[\w-]{10,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----|eyJ[\w-]{15,}\.[\w-]{10,}\."
    r"|(?:password|passwd|secret|token|api_?key)[\"']?\s*[:=]\s*[\"']?(?![\"'<$%{*]|xxx|your|os\.|process\.)[^\s\"']{8,}", re.I)


def notes_dir():
    d = os.environ.get("DEV_NOTES_DIR")
    if not d and CONFIG.is_file():
        d = json.loads(CONFIG.read_text(encoding="utf-8")).get("notes_dir")
    if not d:
        sys.exit(f'No notes folder configured. Create {CONFIG} with: {{"notes_dir": "~/Documents/dev-notes"}}')
    return Path(os.path.expanduser(d)).resolve()


def tags_of(text):
    return re.findall(r"(?:^|\s)#([^\s#]+)", "\n".join(text.splitlines()[1:5]))


def first_sentence(text):
    for head in ("## 背景", "## 问题", "## Background", "## Problem"):
        m = re.search(rf"^{re.escape(head)}.*\n+([^#\n].*)", text, re.M)
        if m:
            return m.group(1).strip()
    return ""


def problems(rel, text):
    out = []
    dirs, name = Path(rel).parts[:-1], Path(rel).name
    if not FILE_RE.fullmatch(name):
        out.append(f"file name must be YYYY-MM-DD-english-words.md: {name}")
    if not dirs or dirs[-1] not in TYPES or len(dirs) > 2:
        out.append(f"path must be <type>/ or <project>/<type>/, type is one of {', '.join(TYPES)}")
    if not re.match(r"# \S", text):
        out.append("the first line must be '# title'")
    tags = tags_of(text)
    if not any(t in TYPE_TAGS for t in tags):
        out.append("the tag line needs a type tag: " + " ".join("#" + t for t in TYPE_TAGS))
    if not any(re.fullmatch(r"\d{4}-\d{2}-\d{2}", t) for t in tags):
        out.append("the tag line needs a date tag like #2026-01-05")
    if len(first_sentence(text)) < 15:
        out.append("the first sentence under '## 背景' (or '## 问题' / '## Background' / '## Problem') needs at least 15 characters: it is the search summary")
    if SECRET_RE.search(text):
        out.append("it looks like it contains a password, key or token: remove it")
    return out


def load(root):
    for p in sorted(root.rglob("*.md")):
        rel = p.relative_to(root)
        if not any(part.startswith(".") for part in rel.parts):
            yield rel.as_posix(), p.read_text(encoding="utf-8", errors="replace")


def terms_of(query):
    """Words for Latin text; two-character pieces for Chinese, which has no spaces."""
    out = set()
    for w in re.findall(r"[a-z0-9_.-]+|[\u4e00-\u9fff]+", query.lower()):
        if re.match(r"[\u4e00-\u9fff]", w) and len(w) > 2:
            out.update(w[i:i + 2] for i in range(len(w) - 1))
        else:
            out.add(w)
    return out


def search(root, a):
    terms, hits = terms_of(a.query), []
    for rel, text in load(root):
        parts, tags = rel.split("/"), tags_of(text)
        date = rel.rsplit("/", 1)[-1][:10]
        if a.project and not (parts[0] == a.project and len(parts) > 1) and a.project not in tags:
            continue
        if a.type and a.type not in parts[:-1] or a.tag and a.tag.lstrip("#") not in tags or a.since and date < a.since:
            continue
        title = text.splitlines()[0].lstrip("# ").strip() if text.strip() else rel
        head, body = (title + " " + " ".join(tags) + " " + rel).lower(), text.lower()
        score = sum(3 * (t in head) + (t in body) for t in terms)
        if not terms or score:
            hits.append((score, date, {"path": rel, "title": title, "summary": first_sentence(text)[:120], "score": score}))
    hits.sort(key=lambda h: (h[0], h[1]), reverse=True)
    return {"root": str(root), "found": len(hits), "notes": [h[2] for h in hits[:a.limit]]}


def add(root, a):
    text = sys.stdin.read().strip() + "\n"
    target = (root / a.to).resolve()
    if root not in target.parents:
        return {"ok": False, "errors": ["the path is outside the notes folder"]}
    rel = target.relative_to(root).as_posix()
    errors = problems(rel, text)
    if target.exists() and not a.update:
        errors.append("the note already exists: use --update to replace it with the merged text")
    if a.update and not target.exists():
        errors.append("--update was given but the note does not exist")
    if errors:
        return {"ok": False, "errors": errors}
    warnings = []
    parts = rel.split("/")
    if len(parts) == 3 and not (root / parts[0]).is_dir():
        warnings.append(f"new project folder: {parts[0]}")
    prose = re.sub(r"```.*?```", "", text, flags=re.S)
    if len([l for l in prose.splitlines() if l.strip()]) > 25:
        warnings.append("long note: aim for 20 lines without code")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    return {"ok": True, "path": rel, "file": str(target), "warnings": warnings}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("where")
    sub.add_parser("check")
    s = sub.add_parser("search")
    s.add_argument("query", nargs="?", default="")
    for f in ("--project", "--tag"):
        s.add_argument(f)
    s.add_argument("--type", choices=TYPES)
    s.add_argument("--since", type=lambda v: datetime.date.fromisoformat(v).isoformat())
    s.add_argument("--limit", type=int, default=10)
    s = sub.add_parser("add")
    s.add_argument("--to", required=True)
    s.add_argument("--update", action="store_true")
    a = p.parse_args()
    root = notes_dir()
    if a.cmd == "where":
        out = {"root": str(root), "exists": root.is_dir()}
    elif a.cmd == "check":
        bad = {rel: e for rel, text in load(root) if (e := problems(rel, text))}
        out = {"root": str(root), "bad": bad}
    else:
        out = (search if a.cmd == "search" else add)(root, a)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out.get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(main())
