"""Validation logic for the Chord AI ForceFeatureFlagPatch fingerprint."""

from __future__ import annotations

import zipfile

TARGET_STRING = "cai_p_date_billing_v2"
OFFLINE_ASSETS = ("whisper", "model_audio_tagging_pack", "sound_fonts")


def has_target_string(method, needle: str) -> bool:
    if method.get_code() is None:
        return False
    for instruction in method.get_instructions():
        if instruction.get_name() in ("const-string", "const-string/jumbo"):
            if instruction.get_string() == needle:
                return True
    return False


def find_candidates(classes) -> list[str]:
    candidates = []
    for cls in classes:
        for method in cls.get_methods():
            if method.get_descriptor() != "()Z":
                continue
            if has_target_string(method, TARGET_STRING):
                candidates.append(
                    f"{cls.get_name()}->{method.get_name()}{method.get_descriptor()}"
                )
    return candidates


def find_assets(bundle) -> dict[str, int]:
    counts = {name: 0 for name in OFFLINE_ASSETS}
    for _, apk_path in bundle.apks:
        with zipfile.ZipFile(apk_path) as archive:
            for entry in archive.namelist():
                for name in OFFLINE_ASSETS:
                    if entry == f"assets/{name}" or entry.startswith(f"assets/{name}/"):
                        counts[name] += 1
    return counts


def verify(bundle, config: dict) -> tuple[bool, dict]:
    classes = bundle.classes
    print(f"DEXs analisados: {bundle.dex_count} | Classes: {len(classes)}")

    candidates = find_candidates(classes)
    print(f"Crit\u00e9rio: returnType=Z, parameters=(), string={TARGET_STRING}")
    print(f"Candidatos encontrados: {len(candidates)}")
    for candidate in candidates:
        print(f"  {candidate}")

    assets = find_assets(bundle)
    for name, count in assets.items():
        status = f"presente ({count} arquivo(s))" if count else "ausente"
        print(f"Asset {name}: {status}")

    if len(candidates) != 1:
        print("ERRO: o Fingerprint precisa de manuten\u00e7\u00e3o (esperado exatamente 1 candidato).")
        return False, {"candidates": candidates, "assets": assets}

    print("OK: alvo \u00fanico confirmado.")
    return True, {"candidates": candidates, "assets": assets}
