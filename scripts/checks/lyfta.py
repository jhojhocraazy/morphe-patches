"""Validation logic for the Lyfta patch anchors."""

from __future__ import annotations

import re

PACKAGE_NAME = "com.lyfta"
PAIRIP_LICENSE_ACTIVITY = "com.pairip.licensecheck.LicenseActivity"
PAIRIP_LICENSE_PERMISSION = "com.android.vending.CHECK_LICENSE"
ORIGINAL_YOUTUBE_MUSIC_PACKAGE = "com.google.android.apps.youtube.music"
SPOTIFY_PACKAGE = "com.spotify.music"
PATCHED_YOUTUBE_MUSIC_PACKAGES = (
    "app.morphe.android.apps.youtube.music",
    "app.revanced.android.apps.youtube.music",
    "anddea.youtube.music",
    "bill.youtube.music",
)

PAIRIP_METHOD_TARGETS = (
    ("LicenseClient.checkLicense", "Lcom/pairip/licensecheck/LicenseClient;", "checkLicense"),
    ("LicenseClient.processResponse", "Lcom/pairip/licensecheck/LicenseClient;", "processResponse"),
    ("LicenseClient.performLocalInstallerCheck", "Lcom/pairip/licensecheck/LicenseClient;", "performLocalInstallerCheck"),
    ("LicenseClient.startErrorDialogActivity", "Lcom/pairip/licensecheck/LicenseClient;", "startErrorDialogActivity"),
    ("LicenseClient.scheduleAppShutdown", "Lcom/pairip/licensecheck/LicenseClient;", "scheduleAppShutdown"),
    ("LicenseClient.initializeLicenseCheck", "Lcom/pairip/licensecheck/LicenseClient;", "initializeLicenseCheck"),
    ("LicenseContentProvider.onCreate", "Lcom/pairip/licensecheck/LicenseContentProvider;", "onCreate"),
    ("SignatureCheck.verifyIntegrity", "Lcom/pairip/SignatureCheck;", "verifyIntegrity"),
    ("LicenseClient.startPaywallActivity", "Lcom/pairip/licensecheck/LicenseClient;", "startPaywallActivity"),
    ("LicenseActivity.showPaywallAndCloseApp", "Lcom/pairip/licensecheck/LicenseActivity;", "showPaywallAndCloseApp"),
    ("LicenseClient.startLicenseActivity", "Lcom/pairip/licensecheck/LicenseClient;", "startLicenseActivity"),
    ("LicenseClient.bindToLicensingService", "Lcom/pairip/licensecheck/LicenseClient;", "bindToLicensingService"),
    ("LicenseClient$1.run", "Lcom/pairip/licensecheck/LicenseClient$1;", "run"),
    ("SignatureCheck.verifySignatureMatches", "Lcom/pairip/SignatureCheck;", "verifySignatureMatches"),
)
RESPONSE_VALIDATOR_TYPES = (
    "Lcom/pairip/licensecheck/ResponseValidator;",
    "Lcom/pairip/licensecheck/LicenseResponseHelper;",
)
REPEATED_FIELD_PATTERN = re.compile(r"->repeatedCheckEnabled\b")
TOTAL_PAIRIP_TARGETS = 16
PAIRIP_OPTIONAL_TARGETS = frozenset(
    {
        "SignatureCheck.verifyIntegrity",
        "SignatureCheck.verifySignatureMatches",
        "LicenseClient.startLicenseActivity",
    }
)


def local_tag(tag) -> str:
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1]


def android_name(element) -> str:
    for key, value in element.attrib.items():
        if local_tag(key) == "name":
            return value
    return ""


def inspect_manifest(apk) -> tuple[int, set[str], int, int]:
    root = apk.get_android_manifest_xml()
    if root is None:
        return 0, set(), 0, 0

    queries_elements = [child for child in root if local_tag(child.tag) == "queries"]
    declared = set()
    for queries in queries_elements:
        for child in queries:
            if local_tag(child.tag) == "package":
                for key, value in child.attrib.items():
                    if local_tag(key) == "name":
                        declared.add(value)

    license_activity_count = sum(
        1
        for element in root.iter()
        if local_tag(element.tag) == "activity"
        and android_name(element) == PAIRIP_LICENSE_ACTIVITY
    )
    check_license_count = sum(
        1
        for element in root.iter()
        if local_tag(element.tag) == "uses-permission"
        and android_name(element) == PAIRIP_LICENSE_PERMISSION
    )
    return len(queries_elements), declared, license_activity_count, check_license_count


def normalize_descriptor(method) -> str:
    return method.get_descriptor().replace(" ", "")


def method_return_type(descriptor: str) -> str:
    return descriptor.split(")", 1)[1]


def method_signature(class_def, method) -> str:
    return f"{class_def.get_name()}->{method.get_name()}{normalize_descriptor(method)}"


def collect_strings(value) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, (tuple, list)):
        strings = []
        for item in value:
            strings.extend(collect_strings(item))
        return strings
    return []


def const_strings(method) -> set[str]:
    strings = set()
    if method.get_code() is None:
        return strings
    for instruction in method.get_instructions():
        if instruction.get_name() in ("const-string", "const-string/jumbo"):
            strings.update(collect_strings(instruction.get_operands()))
    return strings


def const_string_indices(method, literal: str) -> list[int]:
    if method.get_code() is None:
        return []
    indices = []
    for index, instruction in enumerate(method.get_instructions()):
        if instruction.get_name() not in ("const-string", "const-string/jumbo"):
            continue
        if literal in collect_strings(instruction.get_operands()):
            indices.append(index)
    return indices


def find_tier_matches(classes, return_type: str, literal: str) -> list[tuple[object, object]]:
    matches = []
    for class_def in classes:
        for method in class_def.get_methods():
            if method.get_name().startswith("<"):
                continue
            descriptor = normalize_descriptor(method)
            if not descriptor.startswith("()"):
                continue
            if method_return_type(descriptor) != return_type:
                continue
            if literal not in const_strings(method):
                continue
            matches.append((class_def, method))
    return matches


def find_music_matches(classes) -> list[tuple[object, object]]:
    matches = []
    for class_def in classes:
        for method in class_def.get_methods():
            strings = const_strings(method)
            if (
                ORIGINAL_YOUTUBE_MUSIC_PACKAGE in strings
                and SPOTIFY_PACKAGE in strings
            ):
                matches.append((class_def, method))
    return matches


def find_pairip_method(classes, class_type: str, method_name: str):
    return [
        (class_def, method)
        for class_def in classes
        if class_def.get_name() == class_type
        for method in class_def.get_methods()
        if method.get_name() == method_name
    ]


def find_response_validator_matches(classes):
    return [
        (class_def, method)
        for class_def in classes
        if class_def.get_name() in RESPONSE_VALIDATOR_TYPES
        for method in class_def.get_methods()
        if method.get_name() == "validateResponse"
    ]


def find_repeated_check_matches(classes):
    matches = []
    for class_def in classes:
        for method in class_def.get_methods():
            if method.get_code() is None:
                continue
            for index, instruction in enumerate(method.get_instructions()):
                if instruction.get_name() != "sget-boolean":
                    continue
                operands = " ".join(collect_strings(instruction.get_operands()))
                if REPEATED_FIELD_PATTERN.search(operands):
                    matches.append((class_def, method, index))
                    break
    return matches


def status(ok: bool) -> str:
    return "OK" if ok else "FALHA"


def verify(bundle, config: dict) -> tuple[bool, dict]:
    base_apk = bundle.base_apk
    classes = bundle.classes

    (
        manifest_queries_count,
        declared_queries,
        license_activity_count,
        check_license_count,
    ) = inspect_manifest(base_apk)

    print(f"APK base: {bundle.base_name}")
    print(f"APKs internos: {', '.join(name for name, _ in bundle.apks)}")
    print(f"DEXs analisados: {bundle.dex_count} | Classes: {len(classes)}")
    print()

    tier_string_matches = find_tier_matches(classes, "Ljava/lang/String;", "SUBSCRIPTION")
    tier_bool_matches = find_tier_matches(classes, "Z", "premium")
    music_matches = find_music_matches(classes)

    pairip_results = []
    for name, class_type, method_name in PAIRIP_METHOD_TARGETS:
        found = find_pairip_method(classes, class_type, method_name)
        pairip_results.append((name, found))

    validator_found = find_response_validator_matches(classes)
    pairip_results.append(("ResponseValidator/LicenseResponseHelper.validateResponse", validator_found))

    repeated_found = find_repeated_check_matches(classes)
    pairip_results.append(
        (
            "repeatedCheckEnabled (sget-boolean)",
            [(class_def, method, index) for class_def, method, index in repeated_found],
        )
    )

    tier_string_ok = len(tier_string_matches) == 1
    print("Tier premium:")
    print(
        f"  String getter (()Ljava/lang/String; + \"SUBSCRIPTION\", nao-construtor): "
        f"{status(tier_string_ok)} (count={len(tier_string_matches)})"
    )
    for class_def, method in tier_string_matches:
        print(f"    - {method_signature(class_def, method)}")

    tier_bool_ok = len(tier_bool_matches) == 1
    print(
        f"  Boolean gate (()Z + \"premium\", nao-construtor): "
        f"{status(tier_bool_ok)} (count={len(tier_bool_matches)})"
    )
    for class_def, method in tier_bool_matches:
        print(f"    - {method_signature(class_def, method)}")
    print()

    music_ok = len(music_matches) == 1
    print("YouTube Music:")
    print(
        f"  Intent handler (\"{ORIGINAL_YOUTUBE_MUSIC_PACKAGE}\" + \"{SPOTIFY_PACKAGE}\"): "
        f"{status(music_ok)} (count={len(music_matches)})"
    )
    for class_def, method in music_matches:
        print(f"    - {method_signature(class_def, method)}")
        indices = const_string_indices(method, ORIGINAL_YOUTUBE_MUSIC_PACKAGE)
        print(f"      const-string alvo em indice(s): {indices}")
    print()

    queries_ok = manifest_queries_count >= 1
    license_activity_ok = license_activity_count >= 1
    check_license_ok = check_license_count >= 1
    declared_patched = [pkg for pkg in PATCHED_YOUTUBE_MUSIC_PACKAGES if pkg in declared_queries]
    missing_patched = [pkg for pkg in PATCHED_YOUTUBE_MUSIC_PACKAGES if pkg not in declared_queries]
    print("Manifest:")
    print(f"  Elementos <queries> no manifest: {status(queries_ok)} (count={manifest_queries_count})")
    print(
        f"  Activity {PAIRIP_LICENSE_ACTIVITY}: "
        f"{status(license_activity_ok)} (count={license_activity_count})"
    )
    print(
        f"  Permissao {PAIRIP_LICENSE_PERMISSION}: "
        f"{status(check_license_ok)} (count={check_license_count})"
    )
    print(f"  Pacotes <package> declarados: {len(declared_queries)}")
    print(
        "  Pacotes de YouTube Music ja declarados: "
        f"{', '.join(declared_patched) if declared_patched else '(nenhum)'}"
    )
    print(
        "  Pacotes que o patch adicionara: "
        f"{', '.join(missing_patched) if missing_patched else '(nenhum)'}"
    )
    print()

    required_total = TOTAL_PAIRIP_TARGETS - len(PAIRIP_OPTIONAL_TARGETS)
    required_unique = 0
    optional_present = 0
    optional_ambiguous = 0
    print(f"PairIP ({TOTAL_PAIRIP_TARGETS} alvos, {required_total} obrigatorios):")
    for index, (name, found) in enumerate(pairip_results, start=1):
        count = len(found)
        optional = name in PAIRIP_OPTIONAL_TARGETS
        if optional and count == 0:
            print(f"  [{index:02d}] {name}: [OPCIONAL/AUSENTE] (count=0)")
        elif optional:
            if count == 1:
                optional_present += 1
            else:
                optional_ambiguous += 1
            print(f"  [{index:02d}] {name}: {status(count == 1)} (count={count})")
        else:
            if count == 1:
                required_unique += 1
            print(f"  [{index:02d}] {name}: {status(count == 1)} (count={count})")
        if name == "repeatedCheckEnabled (sget-boolean)":
            for class_def, method, instr_index in found:
                print(f"       - {method_signature(class_def, method)} @ indice {instr_index}")
        else:
            for class_def, method in found:
                print(f"       - {method_signature(class_def, method)}")
    print(f"  Alvos obrigatorios com casamento unico: {required_unique}/{required_total}")
    print(
        f"  Alvos opcionais presentes: {optional_present}/{len(PAIRIP_OPTIONAL_TARGETS)}"
        + (f" | ambiguos: {optional_ambiguous}" if optional_ambiguous else "")
    )
    pairip_ok = (
        required_unique == required_total
        and optional_ambiguous == 0
        and len(pairip_results) == TOTAL_PAIRIP_TARGETS
    )
    print()

    ok = (
        tier_string_ok
        and tier_bool_ok
        and music_ok
        and queries_ok
        and license_activity_ok
        and check_license_ok
        and pairip_ok
    )
    return ok, {
        "tier_string": tier_string_ok,
        "tier_boolean": tier_bool_ok,
        "music_intent": music_ok,
        "manifest_queries": manifest_queries_count,
        "pairip_license_activity": license_activity_count,
        "pairip_check_license_permission": check_license_count,
        "pairip_required_unique": required_unique,
        "pairip_required_total": required_total,
        "pairip_optional_present": optional_present,
        "pairip_optional_ambiguous": optional_ambiguous,
    }
