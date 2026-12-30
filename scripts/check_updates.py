#!/usr/bin/env python3
"""Monitor apps.json for newer versions and stage verified candidates.

Statuses per app:
  up_to_date / candidate_ready / skipped_abi / mirror_error / locked

Exit codes:
  0 - monitoring completed (per-app failures are recorded in the report)
  2 - invalid arguments, config, or missing dependency
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import importlib.util
import json
import os
import re
import sys
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timezone
from html import unescape
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPTS_DIR.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

USER_AGENT = "Mozilla/5.0 (compatible; morphe-patches-monitor/1.0)"
APKPURE_APP_URL = "https://apkpure.com/app/{package}"
APKPURE_DOWNLOAD_URL = "https://d.apkpure.com/b/{kind}/{package}"
VARIANT_GROUP_RE = re.compile(r'<div class="group-title">(?:<svg[\s\S]*?</svg>)?([^<]+)</div>')
VARIANT_CODE_RE = re.compile(r'<span class="code one-line">\((\d+)\)</span>')
VARIANT_LINK_RE = re.compile(r'<a class="download-btn" href="([^"]+)"')
CONTENT_DISPOSITION_RE = re.compile(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)"?', re.I)
BASE64_META_RE = re.compile(r"^(?P<package>.+)_(?P<code>\d+)_(?P<hash>[0-9a-fA-F]+)$")
VERSION_NAME_RE = re.compile(r'"versionName"\s*:\s*"([^"]+)"')
VERSION_CODE_RE = re.compile(r'"versionCode"\s*:\s*(\d+)')
FILENAME_VERSION_RE = re.compile(r"_(?P<version>[^_]+)_APKPure\.[^.]+$", re.I)


class MirrorError(RuntimeError):
    """Remote mirror unavailable or returned unusable metadata/artifact."""


def fetch_page(package: str, timeout: float) -> tuple[str | None, int | None, str]:
    url = APKPURE_APP_URL.format(package=urllib.parse.quote(package))
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        final_url = response.geturl()
        html = response.read(4_000_000).decode("utf-8", "replace")
    name, code = parse_page_metadata(html)
    return name, code, final_url


def parse_page_metadata(html: str) -> tuple[str | None, int | None]:
    marker = html.find("window.apkpure")
    scoped = html[marker:] if marker != -1 else html
    name_match = VERSION_NAME_RE.search(scoped)
    code_match = VERSION_CODE_RE.search(scoped)
    if not name_match and not code_match:
        raise MirrorError("APKPure page has no version metadata")
    name = name_match.group(1) if name_match else None
    code = int(code_match.group(1)) if code_match else None
    return name, code


def fetch_download_metadata(
    package: str, artifact_type: str, timeout: float
) -> tuple[str | None, int | None]:
    kind = "APK" if artifact_type.lower() == "apk" else "XAPK"
    url = APKPURE_DOWNLOAD_URL.format(kind=kind, package=urllib.parse.quote(package)) + "?version=latest"
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT}, method="HEAD")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        final_url = response.geturl()
        disposition = response.headers.get("Content-Disposition", "")
    return parse_download_metadata(final_url, disposition, package)


def parse_download_metadata(
    final_url: str, disposition: str, package: str
) -> tuple[str | None, int | None]:
    version_name = None
    match = CONTENT_DISPOSITION_RE.search(disposition)
    if match:
        filename = urllib.parse.unquote_plus(match.group(1).strip())
        version_match = FILENAME_VERSION_RE.search(filename)
        if version_match:
            version_name = version_match.group("version")

    version_code = None
    segment = urllib.parse.urlparse(final_url).path.rstrip("/").rsplit("/", 1)[-1]
    try:
        decoded = base64.urlsafe_b64decode(
            segment + "=" * (-len(segment) % 4)
        ).decode("utf-8")
    except Exception:
        decoded = ""
    meta_match = BASE64_META_RE.match(decoded)
    if meta_match and meta_match.group("package") == package:
        version_code = int(meta_match.group("code"))

    if version_name is None and version_code is None:
        raise MirrorError(f"APKPure download redirect lacks version metadata: {final_url}")
    return version_name, version_code


def parse_variants(html: str) -> list[dict]:
    """Extract the "All Variants" list (architecture, versionCode, download URL) from an APKPure /download page."""
    start = html.find("All Variants")
    if start == -1:
        return []
    end = html.find("old-versions-module", start)
    section = html[start:end] if end != -1 else html[start:]
    groups = list(VARIANT_GROUP_RE.finditer(section))
    variants = []
    for index, group in enumerate(groups):
        arch = group.group(1).strip()
        block_end = groups[index + 1].start() if index + 1 < len(groups) else len(section)
        for apk in section[group.end():block_end].split('<div class="apk"')[1:]:
            link = VARIANT_LINK_RE.search(apk)
            code = VARIANT_CODE_RE.search(apk)
            if link and code:
                variants.append(
                    {"arch": arch, "version_code": int(code.group(1)), "url": unescape(link.group(1))}
                )
    return variants


def fetch_variants(page_url: str, timeout: float) -> list[dict]:
    url = page_url.rstrip("/") + "/download"
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        html = response.read(4_000_000).decode("utf-8", "replace")
    return parse_variants(html)


def select_variant_url(variants: list[dict], version_code: int, arch: str) -> str | None:
    for variant in variants:
        if variant["version_code"] == version_code and variant["arch"] == arch:
            return variant["url"]
    return None


def build_download_url(package: str, kind: str, version_code: int | None, required_abi: str | None) -> str:
    """Deterministic fallback URL: specific versionCode + architecture, or latest when the code is unknown."""
    base = APKPURE_DOWNLOAD_URL.format(kind=kind, package=urllib.parse.quote(package))
    if version_code is None:
        return f"{base}?version=latest"
    query = f"versionCode={version_code}"
    if required_abi:
        query += f"&nc={urllib.parse.quote(required_abi)}"
    return f"{base}?{query}"


def fetch_latest(package: str, artifact_type: str, timeout: float) -> dict:
    errors: list[str] = []
    name: str | None = None
    code: int | None = None
    page_url: str | None = None
    sources: list[str] = []

    try:
        name, code, page_url = fetch_page(package, timeout)
        sources.append("apkpure-page")
    except Exception as error:
        errors.append(f"page: {error}")

    if name is None or code is None:
        try:
            fallback_name, fallback_code = fetch_download_metadata(package, artifact_type, timeout)
            if name is None:
                name = fallback_name
            if code is None:
                code = fallback_code
            sources.append("apkpure-download")
        except Exception as error:
            errors.append(f"download-metadata: {error}")

    if name is None and code is None:
        raise MirrorError("; ".join(errors) or "no version metadata found")
    return {"version_name": name, "version_code": code, "source": "+".join(sources), "page_url": page_url}


def as_int(value) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    text = str(value or "").strip()
    return int(text) if text.isdigit() else None


def normalize_version(value) -> tuple[int, ...]:
    parts = [int(part) for part in re.findall(r"\d+", str(value or ""))]
    while parts and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def is_newer(
    remote_name, remote_code, local_name, local_code
) -> bool:
    remote_code_int = as_int(remote_code)
    local_code_int = as_int(local_code)
    if remote_code_int is not None and local_code_int is not None:
        return remote_code_int > local_code_int
    remote = normalize_version(remote_name)
    local = normalize_version(local_name)
    width = max(len(remote), len(local))
    return remote + (0,) * (width - len(remote)) > local + (0,) * (width - len(local))


def download_file(url: str, dest: Path, timeout: float) -> None:
    part = dest.with_name(dest.name + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response, part.open("wb") as output:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                output.write(chunk)
        os.replace(part, dest)
    except Exception as error:
        with contextlib.suppress(OSError):
            part.unlink()
        raise MirrorError(f"download failed: {error}") from error


def discard(path: Path) -> None:
    with contextlib.suppress(OSError):
        path.unlink()


def validate_artifact(path: Path, package: str) -> dict:
    if not zipfile.is_zipfile(path):
        raise MirrorError("downloaded artifact is not a valid ZIP")
    try:
        with zipfile.ZipFile(path) as archive:
            corrupt = archive.testzip()
    except zipfile.BadZipFile as error:
        raise MirrorError(f"corrupt ZIP: {error}") from error
    if corrupt is not None:
        raise MirrorError(f"corrupt ZIP entry: {corrupt}")

    from checks.common import ArtifactError, Bundle

    bundle = Bundle(path)
    try:
        bundle.open()
        bundle.load_base(package)
        bundle.scan_native()
        if bundle.package_name != package:
            raise MirrorError(
                f"manifest packageName {bundle.package_name!r} != expected {package!r}"
            )
        version_code = as_int(bundle.version_code)
        if version_code is None:
            raise MirrorError(f"manifest versionCode is invalid: {bundle.version_code!r}")
        return {
            "package": bundle.package_name,
            "version_name": bundle.version_name,
            "version_code": version_code,
            "abis": sorted(bundle.abis),
        }
    except ArtifactError as error:
        raise MirrorError(str(error)) from error
    finally:
        bundle.close()


def process_app(key: str, app: dict, args: argparse.Namespace) -> dict:
    entry = {
        "packageName": app.get("packageName"),
        "status": "mirror_error",
        "currentVersion": app.get("currentVersion"),
        "currentVersionCode": app.get("currentVersionCode"),
        "latestVersion": None,
        "latestVersionCode": None,
        "source": None,
        "artifact": None,
        "error": None,
    }

    if args.target == "all" and not app.get("autoUpdate", False):
        entry["status"] = "locked"
        entry["error"] = app.get("lockReason") or "autoUpdate=false"
        return entry

    package = app.get("packageName")
    if not package:
        entry["error"] = "packageName missing in apps.json"
        return entry

    artifact_type = str(app.get("artifactType") or "XAPK").lower()
    if artifact_type not in {"apk", "xapk", "apkm"}:
        entry["error"] = f"unsupported artifactType: {artifact_type!r}"
        return entry

    try:
        latest = fetch_latest(package, artifact_type, args.timeout)
        entry["latestVersion"] = latest["version_name"]
        entry["latestVersionCode"] = latest["version_code"]
        entry["source"] = latest["source"]

        if not is_newer(
            latest["version_name"],
            latest["version_code"],
            app.get("currentVersion"),
            app.get("currentVersionCode"),
        ):
            entry["status"] = "up_to_date"
            return entry

        if args.dry_run:
            entry["status"] = "candidate_ready"
            return entry

        kind = "APK" if artifact_type == "apk" else "XAPK"
        required_abi = app.get("requiredAbi")
        expected_code = as_int(latest["version_code"])
        url = None
        if expected_code is not None and required_abi and latest.get("page_url"):
            try:
                variants = fetch_variants(latest["page_url"], args.timeout)
                url = select_variant_url(variants, expected_code, required_abi)
            except Exception:
                url = None
        if url is None:
            url = build_download_url(package, kind, expected_code, required_abi)
        version_label = f"{latest['version_name'] or 'latest'}_{latest['version_code'] or 'unknown'}"
        safe_label = re.sub(r"[^A-Za-z0-9._-]+", "_", version_label)
        dest = args.out_dir / key / f"{package}_{safe_label}.{artifact_type}"
        dest.parent.mkdir(parents=True, exist_ok=True)

        download_file(url, dest, args.timeout)
        try:
            info = validate_artifact(dest, package)
            if expected_code is not None and info["version_code"] != expected_code:
                raise MirrorError(
                    f"manifest versionCode {info['version_code']} != mirror versionCode {expected_code}"
                )
            if expected_code is None:
                local_code = as_int(app.get("currentVersionCode"))
                if local_code is not None and info["version_code"] <= local_code:
                    discard(dest)
                    entry["status"] = "up_to_date"
                    entry["latestVersion"] = info["version_name"] or latest["version_name"]
                    entry["latestVersionCode"] = info["version_code"]
                    return entry
        except Exception:
            discard(dest)
            raise

        entry["latestVersion"] = info["version_name"] or latest["version_name"]
        entry["latestVersionCode"] = info["version_code"]
        if required_abi and required_abi not in info["abis"]:
            discard(dest)
            entry["status"] = "skipped_abi"
            entry["error"] = (
                f"required ABI {required_abi} not found; "
                f"detected: {', '.join(info['abis']) or '(none)'}"
            )
            return entry

        entry["status"] = "candidate_ready"
        entry["artifact"] = str(dest.resolve())
        return entry
    except Exception as error:
        entry["status"] = "mirror_error"
        entry["error"] = str(error)
        return entry


def self_check() -> int:
    assert normalize_version("v2.10.0") == (2, 10)
    assert is_newer("1.628", 628, "1.614", 614)
    assert not is_newer("1.614", 614, "1.614", 614)
    assert is_newer("1.7.0", None, "1.6.9", None)
    assert not is_newer("1.6", None, "1.6.0", None)

    html = (
        '<script>window.apkpure = {pageData: {"packageName":"com.x",'
        '"versionName":"1.628","versionCode":628,"category":"X"}}</script>'
    )
    assert parse_page_metadata(html) == ("1.628", 628)

    segment = base64.urlsafe_b64encode(b"com.x_628_9de1bb73").decode().rstrip("=")
    final_url = f"https://data.winudf.com/XAPK/{segment}?_p=com.x"
    disposition = 'attachment; filename="App_1.628_APKPure.xapk"'
    assert parse_download_metadata(final_url, disposition, "com.x") == ("1.628", 628)

    variants_html = (
        "<h2>All Variants of the App</h2>"
        '<div class="group-title"><svg><use href="#x"></use></svg>armeabi-v7a</div>'
        '<div class="apk"><span class="name one-line">3.0.4</span><span class="code one-line">(30004)</span>'
        '<a class="download-btn" href="https://d.apkpure.com/b/XAPK/com.x?versionCode=30004&amp;nc=armeabi-v7a&amp;sv=32">'
        "<svg></svg><span>Download</span></a></div>"
        '<div class="group-title"><svg><use href="#x"></use></svg>arm64-v8a</div>'
        '<div class="apk"><span class="name one-line">3.0.4</span><span class="code one-line">(30004)</span>'
        '<a class="download-btn" href="https://d.apkpure.com/b/XAPK/com.x?versionCode=30004&amp;nc=arm64-v8a&amp;sv=26">'
        "<svg></svg><span>Download</span></a></div>"
        '<div class="old-versions-module"><div class="group-title">ignored</div></div>'
    )
    variants = parse_variants(variants_html)
    assert [(v["arch"], v["version_code"]) for v in variants] == [("armeabi-v7a", 30004), ("arm64-v8a", 30004)]
    assert (
        select_variant_url(variants, 30004, "arm64-v8a")
        == "https://d.apkpure.com/b/XAPK/com.x?versionCode=30004&nc=arm64-v8a&sv=26"
    )
    assert select_variant_url(variants, 30004, "x86") is None
    assert select_variant_url(variants, 30005, "arm64-v8a") is None
    assert parse_variants("<html>sem secao de variantes</html>") == []
    assert (
        build_download_url("com.x", "XAPK", 30004, "arm64-v8a")
        == "https://d.apkpure.com/b/XAPK/com.x?versionCode=30004&nc=arm64-v8a"
    )
    assert build_download_url("com.x", "XAPK", None, "arm64-v8a") == "https://d.apkpure.com/b/XAPK/com.x?version=latest"
    print("self-check OK")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Consulta versoes remotas e baixa candidatos verificados por app."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=ROOT_DIR / "apps.json",
        help="caminho do apps.json (padrao: raiz do repo)",
    )
    parser.add_argument(
        "--target",
        default="all",
        help="chave do app em apps.json ou 'all' (padrao: all)",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path("candidates"),
        help="diretorio de saida dos candidatos (padrao: candidates)",
    )
    parser.add_argument("--report", type=Path, help="caminho do relatorio JSON")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="apenas consulta versoes remotas, sem baixar binarios",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=30.0,
        help="timeout de rede em segundos (padrao: 30)",
    )
    parser.add_argument("--self-check", action="store_true", help="executa asserts offline")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if args.self_check:
        return self_check()

    try:
        apps = json.loads(args.config.read_text(encoding="utf-8"))
    except Exception as error:
        print(f"ERRO: nao foi possivel carregar {args.config}: {error}", file=sys.stderr)
        return 2
    if not isinstance(apps, dict) or not apps:
        print(f"ERRO: {args.config} deve ser um objeto JSON com apps", file=sys.stderr)
        return 2
    if args.target != "all" and args.target not in apps:
        print(f"ERRO: chave de app desconhecida: {args.target!r}", file=sys.stderr)
        print(f"Chaves validas: {', '.join(apps)}", file=sys.stderr)
        return 2
    if not args.dry_run and importlib.util.find_spec("androguard") is None:
        print(
            "ERRO: androguard e obrigatorio fora de --dry-run (pip install androguard)",
            file=sys.stderr,
        )
        return 2

    selected = list(apps) if args.target == "all" else [args.target]
    results: dict[str, dict] = {}
    for key in selected:
        app = apps[key]
        if not isinstance(app, dict):
            results[key] = {
                "status": "mirror_error",
                "error": "app entry in apps.json is not an object",
            }
        else:
            results[key] = process_app(key, app, args)
        result = results[key]
        detail = result.get("error") or (
            f"{result.get('currentVersion')} -> "
            f"{result.get('latestVersion')} ({result.get('latestVersionCode')})"
        )
        print(f"[{key}] {result['status']}: {detail}", file=sys.stderr)

    has_candidates = any(item["status"] == "candidate_ready" for item in results.values())
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "dry_run": bool(args.dry_run),
        "target": args.target,
        "config": str(args.config.resolve()),
        "has_candidates": has_candidates,
        "apps": results,
    }

    payload = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(payload, encoding="utf-8")
    else:
        sys.stdout.write(payload)

    github_output = os.environ.get("GITHUB_OUTPUT")
    if github_output:
        with open(github_output, "a", encoding="utf-8") as handle:
            handle.write(f"has_candidates={'true' if has_candidates else 'false'}\n")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
