#!/usr/bin/env python3
"""Audit candidate_ready artifacts from check_updates.py through verify, build, patch and SHA-256.

Without --keep-artifacts, the candidate artifact from the monitor report and the
ephemeral workspaces (including the patched APK) are removed after each app.
Exit code 0 means the pipeline completed and wrote --results; per-app failures
are recorded in the results JSON and in $GITHUB_OUTPUT.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPTS_DIR.parent
VERIFY_TIMEOUT = 300
GRADLE_TIMEOUT = 1800
CLI_TIMEOUT = 1800
APKSIGNER_TIMEOUT = 180
TAIL_LINES = 40
VERIFIER_STATUS = {
    1: "fingerprint_failed",
    2: "pairip_native",
    3: "artifact_invalid",
}


class BuildFailure(RuntimeError):
    def __init__(self, message: str, stderr_tail: str = "") -> None:
        super().__init__(message)
        self.stderr_tail = stderr_tail


class CliFailure(RuntimeError):
    def __init__(self, message: str, stderr_tail: str = "") -> None:
        super().__init__(message)
        self.stderr_tail = stderr_tail


def tail_lines(text, count: int = TAIL_LINES) -> str:
    if isinstance(text, bytes):
        text = text.decode("utf-8", "replace")
    return "\n".join(str(text or "").splitlines()[-count:])


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run_verifier(app_key: str, artifact: Path) -> tuple[int, dict | None, str, str]:
    command = [
        sys.executable,
        str(SCRIPTS_DIR / "verify_targets.py"),
        "--app",
        app_key,
        "--json",
        str(artifact),
    ]
    try:
        proc = subprocess.run(
            command,
            cwd=ROOT_DIR,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=VERIFY_TIMEOUT,
        )
    except subprocess.TimeoutExpired as error:
        raise RuntimeError(f"verify_targets.py timed out after {VERIFY_TIMEOUT}s") from error
    try:
        payload = json.loads(proc.stdout)
    except Exception:
        payload = None
    return proc.returncode, payload, proc.stdout, proc.stderr


def build_candidate_mpp(
    config_path: Path, app_key: str, version_name: str, version_code: int
) -> tuple[Path, str]:
    original_bytes = config_path.read_bytes()
    original_stat = config_path.stat()
    try:
        config = json.loads(original_bytes.decode("utf-8"))
        if app_key not in config or not isinstance(config[app_key], dict):
            raise BuildFailure(f"app {app_key!r} not found in {config_path}")
        config[app_key]["currentVersion"] = str(version_name)
        config[app_key]["currentVersionCode"] = int(version_code)
        config_path.write_text(
            json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

        wrapper = ROOT_DIR / ("gradlew.bat" if os.name == "nt" else "gradlew")
        if not wrapper.is_file():
            raise BuildFailure(f"Gradle wrapper not found: {wrapper}")
        try:
            proc = subprocess.run(
                [str(wrapper), "buildAndroid", "--console=plain"],
                cwd=ROOT_DIR,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=GRADLE_TIMEOUT,
            )
        except subprocess.TimeoutExpired as error:
            raise BuildFailure(
                f"Gradle buildAndroid timed out after {GRADLE_TIMEOUT}s",
                tail_lines(error.stderr),
            ) from error
        if proc.returncode != 0:
            raise BuildFailure(
                f"Gradle buildAndroid failed (exit {proc.returncode})",
                tail_lines(proc.stderr),
            )

        generated = (
            ROOT_DIR
            / "patches"
            / "build"
            / "generated"
            / "source"
            / "appVersions"
            / "kotlin"
            / "app"
            / "morphe"
            / "patches"
            / "shared"
            / "AppVersions.kt"
        )
        if generated.is_file():
            generated_text = generated.read_text(encoding="utf-8", errors="replace")
            pattern = (
                rf'const val\s+{re.escape(app_key.upper())}\s*=\s*"{re.escape(str(version_name))}"'
            )
            if not re.search(pattern, generated_text):
                raise BuildFailure(
                    f"generated AppVersions.kt does not contain candidate version {version_name!r}"
                )

        libs_dir = ROOT_DIR / "patches" / "build" / "libs"
        bundles = [
            path
            for path in sorted(libs_dir.glob("*.mpp"))
            if not path.name.endswith(("-sources.mpp", "-javadoc.mpp"))
        ]
        if len(bundles) != 1:
            raise BuildFailure(
                f"expected exactly 1 candidate .mpp, found {len(bundles)}: "
                f"{[path.name for path in bundles]}"
            )
        return bundles[0], tail_lines(proc.stderr)
    finally:
        config_path.write_bytes(original_bytes)
        with contextlib.suppress(OSError):
            os.utime(
                config_path,
                ns=(original_stat.st_atime_ns, original_stat.st_mtime_ns),
            )


def run_cli(
    cli_jar: Path, artifact: Path, mpp: Path, workdir: Path, app_key: str
) -> tuple[Path, subprocess.CompletedProcess]:
    java = os.environ.get("MORPHE_CLI_JAVA") or shutil.which("java")
    if not java or not Path(java).is_file():
        raise CliFailure(f"Java executable not found for Morphe CLI: {java!r}")
    if not cli_jar.is_file():
        raise CliFailure(f"Morphe CLI jar not found: {cli_jar}")

    patched = workdir / f"{app_key}-patched.apk"
    temp_dir = workdir / "morphe-tmp"
    data_dir = workdir / "morphe-data"
    temp_dir.mkdir(parents=True, exist_ok=True)
    data_dir.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    env["MORPHE_DATA_DIR"] = str(data_dir)
    command = [
        java,
        "-jar",
        str(cli_jar),
        "patch",
        "--patches",
        str(mpp),
        "--out",
        str(patched),
        "--temporary-files-path",
        str(temp_dir),
        "--save-original=OFF",
        str(artifact),
    ]
    try:
        proc = subprocess.run(
            command,
            cwd=workdir,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=CLI_TIMEOUT,
        )
    except subprocess.TimeoutExpired as error:
        raise CliFailure(
            f"Morphe CLI timed out after {CLI_TIMEOUT}s",
            tail_lines(error.stderr),
        ) from error
    if proc.returncode != 0:
        raise CliFailure(
            f"Morphe CLI failed (exit {proc.returncode})",
            tail_lines(proc.stderr),
        )
    if not patched.is_file():
        raise CliFailure(
            "Morphe CLI exited 0 but did not create the patched APK",
            tail_lines(proc.stderr),
        )
    return patched, proc


def validate_zip(path: Path) -> tuple[bool, str | None]:
    if not zipfile.is_zipfile(path):
        return False, "not a valid ZIP archive"
    try:
        with zipfile.ZipFile(path) as archive:
            corrupt = archive.testzip()
    except Exception as error:
        return False, f"{type(error).__name__}: {error}"
    if corrupt is not None:
        return False, f"corrupt ZIP entry: {corrupt}"
    return True, None


def run_apksigner(path: Path) -> dict:
    executable = shutil.which("apksigner")
    if not executable:
        return {"available": False, "ok": None}
    try:
        proc = subprocess.run(
            [executable, "verify", "--verbose", str(path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=APKSIGNER_TIMEOUT,
        )
    except Exception as error:
        return {
            "available": True,
            "ok": False,
            "exit_code": None,
            "output_tail": tail_lines(getattr(error, "stderr", "")),
            "error": str(error),
        }
    return {
        "available": True,
        "ok": proc.returncode == 0,
        "exit_code": proc.returncode,
        "output_tail": tail_lines((proc.stdout or "") + "\n" + (proc.stderr or "")),
    }


def process_app(
    app_key: str,
    monitor_entry: dict,
    args: argparse.Namespace,
    config_path: Path,
    cli_jar: Path,
) -> dict:
    artifact_raw = monitor_entry.get("artifact")
    artifact = Path(str(artifact_raw)).expanduser().resolve() if artifact_raw else None
    result: dict = {
        "packageName": monitor_entry.get("packageName"),
        "status": "artifact_invalid",
        "artifact": str(artifact) if artifact else None,
        "verifier_exit_code": None,
        "verifier": None,
        "mpp": None,
        "patched_apk": None,
        "artifact_sha256": None,
        "patched_apk_sha256": None,
        "apksigner": None,
        "stderr_tail": None,
        "error": None,
    }
    if artifact is None:
        result["error"] = "candidate_ready sem caminho de artefato"
        return result
    workdir: Path | None = None

    try:
        try:
            code, verifier, stdout, stderr = run_verifier(app_key, artifact)
        except Exception as error:
            result["status"] = "artifact_invalid"
            result["error"] = str(error)
            return result

        result["verifier_exit_code"] = code
        result["verifier"] = verifier
        if code != 0:
            result["status"] = VERIFIER_STATUS.get(code, "artifact_invalid")
            if verifier is None:
                result["error"] = (
                    f"verify_targets.py exited {code} without JSON output: "
                    f"{tail_lines(stderr or stdout)}"
                )
            return result

        version_name = str(
            (verifier or {}).get("version")
            or monitor_entry.get("latestVersion")
            or ""
        ).strip()
        version_code_raw = (verifier or {}).get("version_code") or monitor_entry.get(
            "latestVersionCode"
        )
        version_code = str(version_code_raw or "").strip()
        if not version_name or not version_code.isdigit():
            result["status"] = "build_failed"
            result["error"] = (
                f"candidate version invalid: version={version_name!r}, "
                f"versionCode={version_code_raw!r}"
            )
            return result

        try:
            mpp, _ = build_candidate_mpp(config_path, app_key, version_name, int(version_code))
        except BuildFailure as error:
            result["status"] = "build_failed"
            result["error"] = str(error)
            if error.stderr_tail:
                result["stderr_tail"] = error.stderr_tail
            return result
        except Exception as error:
            result["status"] = "build_failed"
            result["error"] = str(error)
            return result
        result["mpp"] = str(mpp)

        workdir = Path(tempfile.mkdtemp(prefix=f"morphe-audit-{app_key}-"))
        try:
            patched, _ = run_cli(cli_jar, artifact, mpp, workdir, app_key)
        except CliFailure as error:
            result["status"] = "cli_failed"
            result["error"] = str(error)
            result["stderr_tail"] = error.stderr_tail
            return result

        zip_ok, zip_error = validate_zip(patched)
        if not zip_ok:
            result["status"] = "patched_invalid"
            result["error"] = f"patched APK ZIP validation failed: {zip_error}"
            return result

        apksigner = run_apksigner(patched)
        result["apksigner"] = apksigner
        if apksigner.get("available") and not apksigner.get("ok"):
            result["status"] = "apksigner_failed"
            result["error"] = "apksigner verify failed"
            return result

        result["artifact_sha256"] = sha256_file(artifact)
        result["patched_apk_sha256"] = sha256_file(patched)
        result["patched_apk"] = str(patched) if args.keep_artifacts else None
        result["status"] = "passed"
        return result
    finally:
        if not args.keep_artifacts:
            if workdir is not None:
                shutil.rmtree(workdir, ignore_errors=True)
            with contextlib.suppress(OSError):
                artifact.unlink()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Audita candidatos candidate_ready do monitoramento e tenta gerar um APK patcheado."
        )
    )
    parser.add_argument("--monitor-report", required=True, type=Path)
    parser.add_argument("--config", type=Path, default=ROOT_DIR / "apps.json")
    parser.add_argument("--cli-jar", required=True, type=Path)
    parser.add_argument("--results", required=True, type=Path)
    parser.add_argument(
        "--keep-artifacts",
        action="store_true",
        help="mantem o artefato candidato, o APK patcheado e o diretorio de trabalho",
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()

    try:
        monitor = json.loads(args.monitor_report.read_text(encoding="utf-8"))
    except Exception as error:
        print(
            f"ERRO: nao foi possivel carregar relatorio de monitoramento "
            f"{args.monitor_report}: {error}",
            file=sys.stderr,
        )
        return 2
    apps = monitor.get("apps") if isinstance(monitor, dict) else None
    if not isinstance(apps, dict):
        print(
            f"ERRO: {args.monitor_report} deve conter um objeto 'apps'",
            file=sys.stderr,
        )
        return 2
    if not args.config.is_file():
        print(f"ERRO: apps.json nao encontrado: {args.config}", file=sys.stderr)
        return 2
    if not args.cli_jar.is_file():
        print(f"ERRO: CLI jar nao encontrado: {args.cli_jar}", file=sys.stderr)
        return 2

    config_path = args.config.resolve()
    cli_jar = args.cli_jar.resolve()
    results_by_app: dict[str, dict] = {}

    for app_key, monitor_entry in apps.items():
        if not isinstance(monitor_entry, dict):
            continue
        if monitor_entry.get("status") != "candidate_ready":
            continue
        try:
            result = process_app(
                app_key, monitor_entry, args, config_path, cli_jar
            )
        except Exception as error:
            artifact_raw = monitor_entry.get("artifact")
            result = {
                "packageName": monitor_entry.get("packageName"),
                "status": "artifact_invalid",
                "artifact": (
                    str(Path(str(artifact_raw)).expanduser().resolve())
                    if artifact_raw
                    else None
                ),
                "error": str(error),
            }
        results_by_app[app_key] = result
        print(
            f"[{app_key}] {result['status']}"
            + (f": {result['error']}" if result.get("error") else ""),
            file=sys.stderr,
        )

    has_passed = any(item["status"] == "passed" for item in results_by_app.values())
    has_failures = any(item["status"] != "passed" for item in results_by_app.values())
    results = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "monitor_report": str(args.monitor_report.resolve()),
        "config": str(config_path),
        "cli_jar": str(cli_jar),
        "keep_artifacts": bool(args.keep_artifacts),
        "has_passed": has_passed,
        "has_failures": has_failures,
        "apps": results_by_app,
    }

    args.results.parent.mkdir(parents=True, exist_ok=True)
    args.results.write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    github_output = os.environ.get("GITHUB_OUTPUT")
    if github_output:
        with open(github_output, "a", encoding="utf-8") as handle:
            handle.write(f"has_passed={'true' if has_passed else 'false'}\n")
            handle.write(f"has_failures={'true' if has_failures else 'false'}\n")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
