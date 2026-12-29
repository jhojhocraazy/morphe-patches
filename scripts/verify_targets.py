#!/usr/bin/env python3
"""Unified target verifier for the morphe-patches monorepo.

Exit codes:
  0 - all checks passed
  1 - fingerprint/target anchor failure
  2 - native PairIP/VMRunner detected
  3 - ABI or artifact error
"""

from __future__ import annotations

import argparse
import contextlib
import importlib
import io
import json
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPTS_DIR.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from checks.common import ArtifactError, open_bundle  # noqa: E402


def load_apps() -> dict:
    with (ROOT_DIR / "apps.json").open(encoding="utf-8") as handle:
        return json.load(handle)


def allowed_suffixes(config: dict) -> set[str]:
    allowed = {".apk"}
    artifact_type = str(config.get("artifactType", "")).strip().lower()
    if artifact_type:
        allowed.add(f".{artifact_type}")
    return allowed


def run_check(app_key: str, target: Path, config: dict) -> tuple[int, list[str], dict]:
    lines: list[str] = [f"App: {app_key}", f"Alvo: {target}"]
    summary: dict = {}
    package = None
    version = None
    version_code = None
    detected_abis: list[str] = []
    native_pairs = {"libraries": [], "vmrunner": []}
    code = 0
    error: str | None = None

    try:
        if not target.is_file():
            raise ArtifactError(f"arquivo nao encontrado: {target}")

        suffix = target.suffix.lower()
        allowed = allowed_suffixes(config)
        if suffix not in allowed:
            raise ArtifactError(
                f"formato nao suportado: {target.suffix or '(sem extensao)'} "
                f"(permitidos: {', '.join(sorted(allowed))})"
            )

        with open_bundle(target, config["packageName"]) as bundle:
            package = bundle.package_name
            version = bundle.version_name
            version_code = bundle.version_code
            detected_abis = sorted(bundle.abis)
            native_hits = bundle.scan_native()
            native_pairs = {
                "libraries": [
                    {"apk": member, "entry": entry} for member, entry in native_hits.libraries
                ],
                "vmrunner": [
                    {"apk": member, "entry": entry} for member, entry in native_hits.vmrunner
                ],
            }

            lines.append(f"Pacote: {package}")
            lines.append(f"Versao: {version} (codigo {version_code})")
            lines.append(
                f"ABIs detectadas: {', '.join(detected_abis) if detected_abis else '(nenhuma)'}"
                f" | exigida: {config.get('requiredAbi')}"
            )

            if config.get("forbidNativePairip") and native_hits:
                code = 2
                error = "native_pairip"
                lines.append("ERRO: PairIP nativo detectado (libpairipcore.so / VMRunner).")
                for item in native_pairs["libraries"]:
                    lines.append(f"  - lib: {item['apk']}:{item['entry']}")
                for item in native_pairs["vmrunner"]:
                    lines.append(f"  - VMRunner: {item['apk']}:{item['entry']}")
            else:
                lines.append("PairIP nativo: OK (ausente)")

            if code == 0:
                required_abi = config.get("requiredAbi")
                if required_abi and required_abi not in bundle.abis:
                    code = 3
                    error = "abi_artifact"
                    lines.append(
                        f"ERRO: ABI obrigatoria {required_abi!r} nao encontrada; "
                        f"ABIs presentes: {', '.join(detected_abis) if detected_abis else '(nenhuma)'}."
                    )

            if code == 0:
                module = importlib.import_module(f"checks.{app_key}")
                captured = io.StringIO()
                with contextlib.redirect_stdout(captured):
                    ok, summary = module.verify(bundle, config)
                lines.extend(captured.getvalue().splitlines())
                if not ok:
                    code = 1
                    error = "fingerprint"
    except ArtifactError as artifact_error:
        code = 3
        error = "abi_artifact"
        lines.append(f"ERRO: {artifact_error}")
    except Exception as unexpected_error:
        code = 3
        error = "abi_artifact"
        lines.append(f"ERRO: falha ao validar o artefato: {unexpected_error}")

    payload = {
        "app": app_key,
        "target": str(target),
        "status": "ok" if code == 0 else "error",
        "exit_code": code,
        "error": error,
        "package": package,
        "version": version,
        "version_code": version_code,
        "required_abi": config.get("requiredAbi"),
        "detected_abis": detected_abis,
        "native_pairip": native_pairs,
        "checks": summary,
        "output": lines,
    }
    return code, lines, payload


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Valida um APK/XAPK/APKM contra as ancoras e politicas do app informado."
    )
    parser.add_argument("--app", required=True, help="chave do app em apps.json")
    parser.add_argument("--json", action="store_true", help="emite o resultado em JSON")
    parser.add_argument("target", type=Path, help="caminho do APK, XAPK ou APKM")
    args = parser.parse_args()

    try:
        apps = load_apps()
    except Exception as error:
        print(f"ERRO: nao foi possivel carregar apps.json: {error}")
        print("EXIT=3")
        return 3

    if args.app not in apps:
        print(f"ERRO: chave de app desconhecida: {args.app!r}")
        print(f"Chaves validas: {', '.join(apps)}")
        print("EXIT=3")
        return 3

    code, lines, payload = run_check(args.app, args.target, apps[args.app])
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print("\n".join(lines))
        print()
        print(f"RESULTADO: {'OK' if code == 0 else 'FALHA'}")
        print(f"EXIT={code}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
