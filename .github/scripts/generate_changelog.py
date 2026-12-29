#!/usr/bin/env python3
"""
Generates structured release notes and CHANGELOG.md from Conventional Commits,
following the sections used by MorpheApp/morphe-patches:
feat -> ✨ New Features, perf -> 🔧 Improvements, fix -> 🐛 Bug Fixes,
bump (or build(Needs bump)) -> 🚀 Updated App Support.

Also keeps patches-list.json and patches-bundle.json in sync with the release.

python3 generate_changelog.py --version 1.0.2 --repo owner/repo \
    [--notes-out release-notes.md] [--date YYYY-MM-DD]
"""

import argparse
import datetime as dt
import json
import pathlib
import re
import subprocess
import sys

SECTION_HEADERS = {
    "feat": "### ✨ New Features",
    "perf": "### 🔧 Improvements",
    "fix": "### 🐛 Bug Fixes",
    "bump": "### 🚀 Updated App Support",
}
SECTION_ORDER = ("feat", "perf", "fix", "bump")
HIDDEN_TYPES = {"build", "chore", "ci", "docs", "refactor", "test", "style"}

CONVENTIONAL_RE = re.compile(
    r"^(?P<type>[A-Za-z]+)(?:\((?P<scope>[^)]+)\))?(?P<breaking>!)?: (?P<subject>.+)$"
)


def git(*args: str, check: bool = True) -> str:
    result = subprocess.run(
        ["git", *args],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if check and result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout


def tag_exists(tag: str) -> bool:
    return subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", f"refs/tags/{tag}"],
        capture_output=True,
    ).returncode == 0


def previous_tag(ref: str) -> str | None:
    out = git(
        "describe", "--tags", "--abbrev=0", "--match", "v*.*.*", f"{ref}^", check=False
    ).strip()
    return out or None


def collect_commits(range_spec: str) -> list[tuple[str, str, str]]:
    raw = git("log", "--no-merges", "--format=%H%x1f%s%x1f%b%x1e", range_spec, check=False)
    commits = []
    for record in raw.split("\x1e"):
        record = record.strip("\n")
        if not record:
            continue
        parts = record.split("\x1f")
        sha = parts[0]
        subject = parts[1] if len(parts) > 1 else ""
        body = parts[2] if len(parts) > 2 else ""
        commits.append((sha, subject, body))
    return commits


def format_entry(sha: str, scope: str | None, subject: str, repo: str) -> str:
    scope_part = f"**{scope}:** " if scope else ""
    subject = subject[:1].upper() + subject[1:]
    return f"* {scope_part}{subject} ([{sha[:7]}](https://github.com/{repo}/commit/{sha}))"


def build_notes(
    version: str,
    repo: str,
    date: str,
    commits: list[tuple[str, str, str]],
    prev_tag: str | None,
    tag: str,
) -> str:
    sections: dict[str, list[str]] = {key: [] for key in SECTION_ORDER}
    breaking: list[str] = []
    fallback: list[str] = []

    for sha, subject, body in commits:
        match = CONVENTIONAL_RE.match(subject)
        if not match:
            fallback.append(format_entry(sha, None, subject, repo))
            continue
        ctype = match.group("type").lower()
        scope = match.group("scope")
        if ctype == "build" and scope and scope.strip().lower() == "needs bump":
            ctype = "bump"
        if ctype in HIDDEN_TYPES:
            continue
        if ctype not in sections:
            fallback.append(format_entry(sha, scope, match.group("subject"), repo))
            continue

        entry = format_entry(sha, scope, match.group("subject"), repo)
        sections[ctype].append(entry)

        breaking_match = re.search(r"BREAKING[- ]CHANGE:\s*(.+)", body)
        if match.group("breaking") or breaking_match:
            note = breaking_match.group(1).strip() if breaking_match else match.group("subject").strip()
            breaking.append(f"* {note}")

    if prev_tag:
        compare_url = f"https://github.com/{repo}/compare/{prev_tag}...{tag}"
    else:
        compare_url = f"https://github.com/{repo}/releases/tag/{tag}"

    lines = [f"## [{version}]({compare_url}) ({date})"]

    if not any(sections.values()) and fallback:
        sections["perf"] = fallback

    for key in SECTION_ORDER:
        entries = sections[key]
        if not entries:
            continue
        lines.append("")
        lines.append(SECTION_HEADERS[key])
        lines.append("")
        lines.extend(entries)

    if breaking:
        lines.append("")
        lines.append("### ⚠ BREAKING CHANGES")
        lines.append("")
        lines.extend(breaking)

    return "\n".join(lines) + "\n"


def update_changelog(path: pathlib.Path, version: str, notes: str) -> None:
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    lines = existing.splitlines(keepends=True)
    if lines and lines[0].startswith(f"## [{version}]"):
        # Replace the current version's block when the workflow is re-run.
        end = len(lines)
        for index in range(1, len(lines)):
            if lines[index].startswith("## ["):
                end = index
                break
        existing = "".join(lines[end:])
    new_content = notes + ("\n" + existing if existing else "")
    path.write_text(new_content, encoding="utf-8", newline="\n")


def sync_patches_list(path: pathlib.Path, version: str) -> None:
    if not path.exists():
        return
    text = path.read_text(encoding="utf-8")
    updated, count = re.subn(
        r'^(\s*"version":\s*)"[^"]*"',
        rf'\1"{version}"',
        text,
        count=1,
        flags=re.MULTILINE,
    )
    if count != 1:
        raise RuntimeError(f"Could not find a version field in {path}")
    json.loads(updated)
    path.write_text(updated, encoding="utf-8", newline="\n")


def sync_patches_bundle(path: pathlib.Path, version: str, repo: str, notes: str) -> None:
    existing = {}
    if path.exists():
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            existing = {}

    created_at = existing.get("created_at")
    if existing.get("version") != version or not created_at:
        created_at = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")

    payload = {
        "created_at": created_at,
        "description": notes.strip(),
        "download_url": f"https://github.com/{repo}/releases/download/v{version}/patches-{version}.mpp",
        "signature_download_url": "",
        "version": version,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", required=True)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--date", default=dt.date.today().isoformat())
    parser.add_argument("--notes-out", default="release-notes.md")
    parser.add_argument("--changelog", default="CHANGELOG.md")
    parser.add_argument("--patches-list", default="patches-list.json")
    parser.add_argument("--patches-bundle", default="patches-bundle.json")
    args = parser.parse_args()

    version = args.version.lstrip("v")
    tag = f"v{version}"
    end_ref = tag if tag_exists(tag) else "HEAD"
    prev_tag = previous_tag(end_ref)
    range_spec = f"{prev_tag}..{end_ref}" if prev_tag else end_ref

    commits = collect_commits(range_spec)
    notes = build_notes(version, args.repo, args.date, commits, prev_tag, tag)

    pathlib.Path(args.notes_out).write_text(notes, encoding="utf-8", newline="\n")
    update_changelog(pathlib.Path(args.changelog), version, notes)
    sync_patches_list(pathlib.Path(args.patches_list), version)
    sync_patches_bundle(pathlib.Path(args.patches_bundle), version, args.repo, notes)

    print(f"Release notes for v{version} written to {args.notes_out} ({len(commits)} commits since {prev_tag or 'start'})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
