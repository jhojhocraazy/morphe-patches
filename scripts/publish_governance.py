#!/usr/bin/env python3
"""Publica atualizacoes auditadas (PRs) e alertas de falha (Issues) via git/gh.

Em --dry-run nada e executado em git/gh: apenas o plano com branches, commits,
titulos e corpos e impresso em JSON.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPTS_DIR.parent
ALERT_LABEL = "bot-alert"
PAIRIP_LABEL = "pairip-native"
LABEL_DEFAULTS = {
    ALERT_LABEL: ("d93f0b", "Alerta de auditoria automatizada do monitor"),
    PAIRIP_LABEL: ("b60205", "PairIP nativo detectado (libpairipcore.so / VMRunner)"),
}
ISSUE_MARKER_RE = re.compile(
    r"<!--\s*morphe-governance\s+app=(\S+)\s+version=(\S+)\s+status=(\S+)\s*-->"
)
# Squash-merge subject consumed by .github/scripts/generate_changelog.py:
# "chore(<app>): update target to <version>" -> "### 🚀 Updated App Support" + patch bump.
PR_TITLE_TEMPLATE = "chore({app}): update target to {version}"
GIT_AUTHOR_NAME = "morphe-bot"
GIT_AUTHOR_EMAIL = "morphe-bot@users.noreply.github.com"
TAIL_CHARS = 2000


class GovernanceError(RuntimeError):
    pass


def run_command(command: list[str], check: bool = True) -> subprocess.CompletedProcess:
    try:
        proc = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except OSError as error:
        raise GovernanceError(f"falha ao executar {command[0]}: {error}") from error
    if check and proc.returncode != 0:
        shown = " ".join(command[:4]) + (" ..." if len(command) > 4 else "")
        stderr = (proc.stderr or "").strip()[-TAIL_CHARS:]
        raise GovernanceError(
            f"comando falhou (exit {proc.returncode}): {shown}\n{stderr}"
        )
    return proc


def git(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    return run_command(["git", *args], check=check)


def gh(*args: str) -> subprocess.CompletedProcess:
    return run_command(["gh", *args])


def gh_json(*args: str) -> object:
    proc = gh(*args)
    try:
        return json.loads(proc.stdout)
    except Exception as error:
        raise GovernanceError(
            f"resposta invalida de gh {' '.join(args[:3])}: {error}"
        ) from error


def marker_token(value: object) -> str:
    token = re.sub(r"\s+", "_", str(value if value is not None else "").strip())
    return token or "unknown"


def extract_version(result: dict) -> tuple[str, str]:
    verifier = result.get("verifier")
    verifier = verifier if isinstance(verifier, dict) else {}
    version = (
        verifier.get("version")
        or result.get("version")
        or result.get("latestVersion")
    )
    version_code = verifier.get("version_code")
    if version_code in (None, ""):
        version_code = result.get("version_code") or result.get("latestVersionCode")
    return (
        str(version).strip() if version is not None else "",
        str(version_code).strip() if version_code is not None else "",
    )


def format_verifier_summary(result: dict) -> str:
    verifier = result.get("verifier")
    exit_code = result.get("verifier_exit_code")
    if not isinstance(verifier, dict) or not verifier:
        return f"- `verify_targets.py`: exit `{exit_code}` (sem JSON detalhado)."

    error = verifier.get("error")
    lines = [
        f"- `verify_targets.py`: exit `{exit_code}` "
        f"(status `{verifier.get('status')}`"
        + (f", erro `{error}`" if error else "")
        + ")."
    ]
    package = verifier.get("package")
    version = verifier.get("version")
    version_code = verifier.get("version_code")
    if package or version:
        lines.append(
            f"- Pacote/versao: `{package}` / `{version}` (`{version_code}`)."
        )
    abis = verifier.get("detected_abis") or []
    required_abi = verifier.get("required_abi")
    if abis or required_abi:
        abis_text = ", ".join(f"`{abi}`" for abi in abis) if abis else "`nenhuma`"
        lines.append(f"- ABIs detectadas: {abis_text}; exigida: `{required_abi}`.")
    pairip = verifier.get("native_pairip") or {}
    libraries = pairip.get("libraries") or []
    vmrunner = pairip.get("vmrunner") or []
    if libraries or vmrunner:
        lines.append(
            f"- PairIP nativo: `{len(libraries)}` biblioteca(s), "
            f"`{len(vmrunner)}` hit(s) VMRunner."
        )
    else:
        lines.append("- PairIP nativo: ausente.")
    checks = verifier.get("checks")
    if checks:
        lines.append(f"- Checks: `{json.dumps(checks, ensure_ascii=False)}`.")
    output = verifier.get("output")
    if isinstance(output, list) and output:
        lines.extend(["", "```text", *[str(line) for line in output], "```"])
    return "\n".join(lines)


def format_apksigner(result: dict) -> str:
    apksigner = result.get("apksigner")
    if not isinstance(apksigner, dict):
        return "- `apksigner`: nao registrado."
    if not apksigner.get("available"):
        return "- `apksigner`: nao disponivel no PATH (verificacao ignorada)."
    if apksigner.get("ok"):
        lines = ["- `apksigner`: OK (exit `0`)."]
        output_tail = apksigner.get("output_tail")
        if output_tail:
            lines.extend(["", "```text", str(output_tail), "```"])
        return "\n".join(lines)
    lines = [
        f"- `apksigner`: FALHOU (exit `{apksigner.get('exit_code')}`)."
    ]
    detail = apksigner.get("output_tail") or apksigner.get("error")
    if detail:
        lines.extend(["", "```text", str(detail), "```"])
    return "\n".join(lines)


def build_pr_title(app_key: str, new_version: str) -> str:
    """Title (and squash-merge commit subject) that the release changelog recognizes."""
    return PR_TITLE_TEMPLATE.format(app=app_key, version=new_version.strip())


def build_pr_plan(
    app_key: str,
    result: dict,
    config: dict,
    config_path: Path,
) -> dict:
    new_version, new_code_raw = extract_version(result)
    if not new_version or not new_code_raw.isdigit():
        raise GovernanceError(
            f"[{app_key}] resultado passed sem versao/versionCode validos: "
            f"version={new_version!r}, versionCode={new_code_raw!r}"
        )
    entry = config.get(app_key)
    if not isinstance(entry, dict):
        raise GovernanceError(f"app {app_key!r} ausente em {config_path}")
    old_version = str(entry.get("currentVersion", ""))
    old_code = entry.get("currentVersionCode")
    if old_code is None:
        raise GovernanceError(
            f"app {app_key!r} sem currentVersionCode em {config_path}"
        )
    package_name = (
        result.get("packageName")
        or (result.get("verifier") or {}).get("package")
        or entry.get("packageName")
        or "desconhecido"
    )
    artifact_sha = result.get("artifact_sha256") or "nao informado"
    patched_sha = result.get("patched_apk_sha256") or "nao informado"
    title = build_pr_title(app_key, new_version)
    body = "\n".join(
        [
            f"## Atualizacao de alvo - `{app_key}`",
            "",
            f"- **Pacote:** `{package_name}`",
            f"- **Versao anterior:** `{old_version}` (codigo `{old_code}`)",
            f"- **Nova versao:** `{new_version}` (codigo `{new_code_raw}`)",
            f"- **Artefato original SHA-256:** `{artifact_sha}`",
            f"- **APK patcheado SHA-256:** `{patched_sha}`",
            "",
            "## Resumo do `verify_targets.py`",
            "",
            format_verifier_summary(result),
            "",
            "## Status do `apksigner`",
            "",
            format_apksigner(result),
            "",
            "A branch foi criada a partir de `main`; `main` nao foi alterada.",
            "",
            f"Merge: use **Squash and merge** mantendo o titulo `{title}` — o release automatico na `main` "
            "reconhece `chore(<app>): update target to <versao>` como atualizacao de app suportado.",
        ]
    )
    return {
        "action": "create_or_update",
        "app": app_key,
        "branch": f"bot/update-{app_key}",
        "base": "main",
        "head": f"bot/update-{app_key}",
        "title": title,
        "commit_message": title,
        "from_version": old_version,
        "from_version_code": old_code,
        "to_version": new_version,
        "to_version_code": int(new_code_raw),
        "body": body,
    }


def build_issue_plan(app_key: str, result: dict) -> dict:
    status = str(result.get("status") or "unknown")
    version, version_code = extract_version(result)
    package_name = result.get("packageName") or (
        result.get("verifier") or {}
    ).get("package")
    version_label = version or "versao desconhecida"
    title = f"[{ALERT_LABEL}] {app_key} {version_label}: {status}"
    marker = (
        f"<!-- morphe-governance app={marker_token(app_key)} "
        f"version={marker_token(version_label)} status={marker_token(status)} -->"
    )
    lines = [
        marker,
        f"## Alerta de auditoria - `{app_key}`",
        "",
        f"- **Status:** `{status}`",
        f"- **Pacote:** `{package_name or 'desconhecido'}`",
        f"- **Versao candidata:** `{version_label}`"
        + (f" (`{version_code}`)" if version_code else ""),
        f"- **Artefato:** `{result.get('artifact')}`",
        "- **Alteracao em `main`/`apps.json`:** nenhuma.",
    ]
    if result.get("error"):
        lines.append(f"- **Erro:** `{result.get('error')}`")
    if result.get("artifact_sha256"):
        lines.append(f"- **Artefato SHA-256:** `{result.get('artifact_sha256')}`")
    if result.get("patched_apk_sha256"):
        lines.append(f"- **APK patcheado SHA-256:** `{result.get('patched_apk_sha256')}`")
    lines.extend(
        [
            "",
            "## Resumo do `verify_targets.py`",
            "",
            format_verifier_summary(result),
        ]
    )
    stderr_tail = result.get("stderr_tail")
    if stderr_tail:
        lines.extend(
            ["", "## Ultimas 40 linhas de `stderr`", "", "```text", str(stderr_tail), "```"]
        )
    if result.get("apksigner") is not None:
        lines.extend(["", "## Status do `apksigner`", "", format_apksigner(result)])
    verifier = result.get("verifier")
    if verifier is not None:
        lines.extend(
            [
                "",
                "<details>",
                "<summary>JSON completo do verify_targets.py</summary>",
                "",
                "```json",
                json.dumps(verifier, ensure_ascii=False, indent=2),
                "```",
                "",
                "</details>",
            ]
        )
    labels = [ALERT_LABEL]
    if status == "pairip_native":
        labels.append(PAIRIP_LABEL)
        lines.extend(
            [
                "",
                "## Sugestao para `apps.json`",
                "",
                "PairIP nativo detectado (`libpairipcore.so` / `VMRunner`). "
                "Nao aplicar bypass estatico; sugerimos definir "
                f"`autoUpdate: false` para `{app_key}` no `apps.json` e manter "
                "a ultima versao funcional.",
            ]
        )
    return {
        "action": "create_or_update",
        "app": app_key,
        "error_type": status,
        "version": version_label,
        "labels": labels,
        "title": title,
        "body": "\n".join(lines),
    }


def find_alert_issue(
    issues: list[dict], app_key: str, version_label: str
) -> tuple[dict | None, str | None]:
    expected_app = marker_token(app_key)
    expected_version = marker_token(version_label)
    for issue in issues:
        match = ISSUE_MARKER_RE.search(str(issue.get("body") or ""))
        if not match:
            continue
        if match.group(1) == expected_app and match.group(2) == expected_version:
            return issue, match.group(3)
    return None, None


def list_alert_issues(repo: str) -> list[dict]:
    payload = gh_json(
        "issue",
        "list",
        "--repo",
        repo,
        "--label",
        ALERT_LABEL,
        "--state",
        "open",
        "--limit",
        "100",
        "--json",
        "number,title,body,labels",
    )
    if not isinstance(payload, list):
        raise GovernanceError("gh issue list nao retornou uma lista")
    return payload


def ensure_labels(repo: str, names: set[str]) -> None:
    if not names:
        return
    payload = gh_json(
        "label",
        "list",
        "--repo",
        repo,
        "--limit",
        "200",
        "--json",
        "name",
    )
    if not isinstance(payload, list):
        raise GovernanceError("gh label list nao retornou uma lista")
    existing = {
        str(item.get("name"))
        for item in payload
        if isinstance(item, dict) and item.get("name")
    }
    for name in sorted(names - existing):
        color, description = LABEL_DEFAULTS[name]
        gh(
            "label",
            "create",
            name,
            "--repo",
            repo,
            "--color",
            color,
            "--description",
            description,
        )


def label_names(issue: dict) -> set[str]:
    names: set[str] = set()
    for label in issue.get("labels") or []:
        if isinstance(label, dict) and label.get("name"):
            names.add(str(label["name"]))
        elif isinstance(label, str):
            names.add(label)
    return names


def publish_passed(
    plan: dict,
    args: argparse.Namespace,
    config_path: Path,
    rel_config: str,
) -> dict:
    app_key = plan["app"]
    branch = plan["branch"]
    git(
        "fetch",
        "--no-tags",
        "origin",
        "refs/heads/main:refs/remotes/origin/main",
    )
    git("checkout", "-B", branch, "refs/remotes/origin/main")

    config = json.loads(config_path.read_text(encoding="utf-8"))
    entry = config.get(app_key)
    if not isinstance(entry, dict):
        raise GovernanceError(f"app {app_key!r} ausente em {config_path}")
    entry["currentVersion"] = plan["to_version"]
    entry["currentVersionCode"] = plan["to_version_code"]
    config_path.write_text(
        json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    git("add", "--", rel_config)
    if git("diff", "--cached", "--quiet", check=False).returncode == 0:
        plan["action"] = "unchanged"
        return plan
    git(
        "-c",
        f"user.name={GIT_AUTHOR_NAME}",
        "-c",
        f"user.email={GIT_AUTHOR_EMAIL}",
        "commit",
        "-m",
        plan["commit_message"],
    )

    remote = git(
        "ls-remote", "--heads", "origin", f"refs/heads/{branch}"
    ).stdout.strip()
    if remote:
        git(
            "fetch",
            "--no-tags",
            "origin",
            f"refs/heads/{branch}:refs/remotes/origin/{branch}",
        )
    else:
        git("update-ref", "-d", f"refs/remotes/origin/{branch}", check=False)
    git("push", "--force-with-lease", "origin", f"HEAD:refs/heads/{branch}")

    existing = gh_json(
        "pr",
        "list",
        "--repo",
        args.repo,
        "--head",
        branch,
        "--state",
        "open",
        "--json",
        "number,title,body,url",
    )
    if not isinstance(existing, list):
        raise GovernanceError("gh pr list nao retornou uma lista")
    if existing:
        number = existing[0]["number"]
        gh(
            "pr",
            "edit",
            str(number),
            "--repo",
            args.repo,
            "--title",
            plan["title"],
            "--body",
            plan["body"],
        )
        plan["action"] = "updated"
        plan["number"] = number
        if existing[0].get("url"):
            plan["url"] = existing[0]["url"]
    else:
        proc = gh(
            "pr",
            "create",
            "--repo",
            args.repo,
            "--base",
            "main",
            "--head",
            branch,
            "--title",
            plan["title"],
            "--body",
            plan["body"],
        )
        plan["action"] = "created"
        if proc.stdout.strip():
            plan["url"] = proc.stdout.strip().splitlines()[-1]
    return plan


def publish_issue(
    plan: dict, args: argparse.Namespace, issues: list[dict]
) -> dict:
    existing, existing_status = find_alert_issue(
        issues, plan["app"], plan["version"]
    )
    if existing is None:
        command = [
            "issue",
            "create",
            "--repo",
            args.repo,
            "--title",
            plan["title"],
            "--body",
            plan["body"],
        ]
        for label in plan["labels"]:
            command.extend(["--label", label])
        proc = gh(*command)
        plan["action"] = "created"
        if proc.stdout.strip():
            plan["url"] = proc.stdout.strip().splitlines()[-1]
        return plan

    if existing_status == marker_token(plan["error_type"]):
        plan["action"] = "unchanged"
        plan["number"] = existing.get("number")
        return plan

    command = [
        "issue",
        "edit",
        str(existing["number"]),
        "--repo",
        args.repo,
        "--title",
        plan["title"],
        "--body",
        plan["body"],
    ]
    existing_labels = label_names(existing)
    if PAIRIP_LABEL in plan["labels"] and PAIRIP_LABEL not in existing_labels:
        command.extend(["--add-label", PAIRIP_LABEL])
    if PAIRIP_LABEL not in plan["labels"] and PAIRIP_LABEL in existing_labels:
        command.extend(["--remove-label", PAIRIP_LABEL])
    gh(*command)
    plan["action"] = "updated"
    plan["number"] = existing.get("number")
    return plan


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Cria/atualiza PRs para apps auditados com sucesso e Issues para falhas."
        )
    )
    parser.add_argument("--results", required=True, type=Path)
    parser.add_argument("--config", type=Path, default=ROOT_DIR / "apps.json")
    parser.add_argument("--repo", required=True)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="nao executa git push nem gh; imprime apenas o plano em JSON",
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        if not re.fullmatch(r"[^/\s]+/[^/\s]+", args.repo):
            raise GovernanceError(f"--repo invalido (esperado owner/repo): {args.repo!r}")
        results = json.loads(args.results.read_text(encoding="utf-8"))
        apps = results.get("apps") if isinstance(results, dict) else None
        if not isinstance(apps, dict):
            raise GovernanceError(f"{args.results} deve conter um objeto 'apps'")
        if not args.config.is_file():
            raise GovernanceError(f"apps.json nao encontrado: {args.config}")
        config_path = args.config.resolve()
        config = json.loads(config_path.read_text(encoding="utf-8"))
        if not isinstance(config, dict):
            raise GovernanceError(f"{config_path} deve conter um objeto JSON")

        pull_requests: list[dict] = []
        issues: list[dict] = []
        passed_keys: list[str] = []
        failed_keys: list[str] = []

        for app_key, result in apps.items():
            if not isinstance(result, dict):
                continue
            if not re.fullmatch(r"[A-Za-z0-9._-]+", app_key):
                raise GovernanceError(f"chave de app invalida: {app_key!r}")
            if result.get("status") == "passed":
                pull_requests.append(
                    build_pr_plan(app_key, result, config, config_path)
                )
                passed_keys.append(app_key)
            else:
                issues.append(build_issue_plan(app_key, result))
                failed_keys.append(app_key)

        repo_root: Path | None = None
        rel_config: str | None = None
        if not args.dry_run and passed_keys:
            repo_root = Path(git("rev-parse", "--show-toplevel").stdout.strip()).resolve()
            try:
                rel_config = config_path.relative_to(repo_root).as_posix()
            except ValueError as error:
                raise GovernanceError(
                    f"config {config_path} esta fora do repositorio {repo_root}"
                ) from error
            if git("status", "--porcelain", "-uno").stdout.strip():
                raise GovernanceError(
                    "working tree possui alteracoes rastreadas nao commitadas; abortando"
                )

        if args.dry_run:
            plan = {
                "dry_run": True,
                "repo": args.repo,
                "note": (
                    "dry-run nao executa git/gh; o estado remoto nao foi consultado, "
                    "entao cada item planeja criar ou atualizar (action=create_or_update)."
                ),
                "pull_requests": pull_requests,
                "issues": issues,
            }
        else:
            for index, plan_item in enumerate(pull_requests):
                assert rel_config is not None
                pull_requests[index] = publish_passed(
                    plan_item, args, config_path, rel_config
                )
            existing_issues: list[dict] = []
            if issues:
                ensure_labels(
                    args.repo,
                    {label for item in issues for label in item["labels"]},
                )
                existing_issues = list_alert_issues(args.repo)
            for index, plan_item in enumerate(issues):
                issues[index] = publish_issue(
                    plan_item, args, existing_issues
                )
            plan = {
                "dry_run": False,
                "repo": args.repo,
                "pull_requests": pull_requests,
                "issues": issues,
            }

        print(json.dumps(plan, ensure_ascii=False, indent=2))
        return 0
    except GovernanceError as error:
        print(f"ERRO: {error}", file=sys.stderr)
        return 1
    except Exception as error:
        print(f"ERRO inesperado: {type(error).__name__}: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
