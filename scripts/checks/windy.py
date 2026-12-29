"""Validation logic for the Windy ForceClientStatePatch anchors."""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

MOBILE_JS_RE = re.compile(r"^assets/public/v/([^/]+)/mobile\.js$")

STORE_ALIAS_RE = re.compile(
    r"([A-Za-z_$][\w$]*)=new [A-Za-z_$][\w$]*\(\{ident:`store`\}\)",
    re.ASCII,
)
SUBSCRIPTION_DEFAULT_RE = re.compile(
    r"subscription:\{def:null,allowed:e=>!0,save:!0,nativeSync:!0\},"
    r"subscriptionInfo:\{def:null,allowed:([A-Za-z_$][\w$]*)\},",
    re.ASCII,
)
PREMIUM_FLAG_RE = re.compile(
    r"([A-Za-z_$][\w$]*)=!!([A-Za-z_$][\w$]*)\.get\(`subscription`\),"
    r"\1\|\|\2\.once\(`subscription`,e=>\1=!!e\)",
    re.ASCII,
)
HAS_ANY_RE = re.compile(
    r"([A-Za-z_$][\w$]*)=\(\)=>([A-Za-z_$][\w$]*)\.get\(`subscription`\)!==null",
    re.ASCII,
)
BODY_CLASS_ORIGINAL = "e&&document.body.classList.remove(`subs-${e}`)"


def locate_mobile_js(names: list[str]) -> str:
    prefix = "assets/public/v/"
    version_dirs = sorted(
        {
            name[len(prefix):].split("/", 1)[0]
            for name in names
            if name.startswith(prefix) and "/" in name[len(prefix):]
        }
    )
    if len(version_dirs) != 1:
        raise ValueError(
            f"esperado exatamente 1 diretorio em assets/public/v/, encontrado(s) {len(version_dirs)}"
        )

    mobile_paths = sorted(name for name in names if MOBILE_JS_RE.fullmatch(name))
    if len(mobile_paths) != 1:
        raise ValueError(
            f"esperado exatamente 1 mobile.js em assets/public/v/<versao>/, encontrado(s) {len(mobile_paths)}"
        )

    mobile_path = mobile_paths[0]
    if mobile_path != f"{prefix}{version_dirs[0]}/mobile.js":
        raise ValueError(f"mobile.js fora do diretorio de versao unico: {mobile_path}")
    return mobile_path


def require_single(label: str, regex: re.Pattern[str], content: str) -> re.Match[str]:
    matches = list(regex.finditer(content))
    if len(matches) != 1:
        raise ValueError(f"{label}: esperado exatamente 1 match, encontrado(s) {len(matches)}")
    match = matches[0]
    print(f"  [OK] {label}: 1 match (offset {match.start()})")
    return match


def apply_one(
    label: str,
    regex: re.Pattern[str],
    content: str,
    replacement,
) -> tuple[str, re.Match[str], str]:
    match = require_single(label, regex, content)
    new_text = replacement(match)
    updated = content[: match.start()] + new_text + content[match.end() :]
    return updated, match, new_text


def check_with_node(content: str) -> tuple[bool | None, str]:
    node = shutil.which("node")
    if node is None:
        return None, "node nao encontrado no PATH"
    with tempfile.TemporaryDirectory(prefix="morphe-windy-node-") as temp_dir:
        js_file = Path(temp_dir) / "mobile.js"
        with js_file.open("w", encoding="utf-8", newline="") as handle:
            handle.write(content)
        result = subprocess.run(
            [node, "--check", str(js_file)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if result.returncode == 0:
            return True, "OK"
        detail = (result.stderr or result.stdout).strip()
        return False, detail or f"node --check retornou {result.returncode}"


def verify(bundle, config: dict) -> tuple[bool, dict]:
    try:
        with zipfile.ZipFile(bundle.base_path) as archive:
            mobile_path = locate_mobile_js(archive.namelist())
            bundle_bytes = archive.read(mobile_path)

        if not bundle_bytes:
            print("ERRO: mobile.js vazio.")
            return False, {"error": "mobile.js vazio"}

        content = bundle_bytes.decode("utf-8")
        print(f"Base APK: {'base.apk do APKM' if bundle.base_path != bundle.target else 'proprio APK'}")
        print(f"Bundle: {mobile_path} ({len(bundle_bytes)} bytes)")
        print()

        store_match = require_single("Store alias", STORE_ALIAS_RE, content)
        store = store_match.group(1)
        print(f"  Store alias capturado: {store}")

        def replace_p1(match: re.Match[str]) -> str:
            return (
                "subscription:{def:`premium`,allowed:e=>!0,save:!0,nativeSync:!0},"
                f"subscriptionInfo:{{def:null,allowed:{match.group(1)}}},"
            )

        def replace_p2(match: re.Match[str]) -> str:
            flag, store_alias = match.group(1), match.group(2)
            return f"{flag}=!0,!0||{store_alias}.once(`subscription`,e=>{flag}=!0)"

        def replace_p3(match: re.Match[str]) -> str:
            return f"{match.group(1)}=()=>!0"

        content, _, _ = apply_one(
            "P1 subscription store default",
            SUBSCRIPTION_DEFAULT_RE,
            content,
            replace_p1,
        )
        content, _, _ = apply_one(
            "P2 premium flag init",
            PREMIUM_FLAG_RE,
            content,
            replace_p2,
        )
        content, _, _ = apply_one(
            "P3 hasAny gate",
            HAS_ANY_RE,
            content,
            replace_p3,
        )
        content, _, _ = apply_one(
            "P4 subscription store clear",
            re.compile(
                re.escape(
                    f"{store}.set(`subscription`,null),{store}.set(`subscriptionInfo`,null)"
                )
            ),
            content,
            lambda _: "void 0",
        )
        content, _, _ = apply_one(
            "P5 body class direction",
            re.compile(re.escape(BODY_CLASS_ORIGINAL)),
            content,
            lambda _: BODY_CLASS_ORIGINAL.replace(".remove(", ".add(", 1),
        )

        print()
        print(f"Bundle simulado: {len(content.encode('utf-8'))} bytes")
        node_ok, node_detail = check_with_node(content)
        if node_ok is True:
            print("Node --check: OK")
        elif node_ok is False:
            print("Node --check: FALHA")
            print(node_detail)
        else:
            print(f"Node --check: IGNORADO ({node_detail})")

        ok = node_ok is not False
        return ok, {
            "bundle": mobile_path,
            "original_bytes": len(bundle_bytes),
            "patched_bytes": len(content.encode("utf-8")),
            "node_check": node_ok,
        }
    except Exception as error:
        print(f"ERRO: {error}")
        return False, {"error": str(error)}
