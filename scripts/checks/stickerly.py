"""Validation logic for the Sticker.ly Unlock Plus patch anchors."""

from __future__ import annotations

PACKAGE_NAME = "com.snowcorp.stickerly.android"
SUBSCRIPTION_MODEL = "Lcom/snowcorp/stickerly/android/base/domain/payment/SubscriptionModel;"
SUBSCRIPTION_RESPONSE = "Lcom/snowcorp/stickerly/android/base/data/serverapi/SubscriptionResponse;"
SUBSCRIPTION_CTOR = "<init>(ZLjava/lang/String;Ljava/util/Date;Ljava/util/Date;)V"
SUBSCRIPTION_CTOR_DESCRIPTOR = "(ZLjava/lang/String;Ljava/util/Date;Ljava/util/Date;)V"
SUBSCRIPTION_STRING = "subscription_model"


def normalize_descriptor(method) -> str:
    return method.get_descriptor().replace(" ", "")


def method_signature(class_def, method) -> str:
    return f"{class_def.get_name()}->{method.get_name()}{normalize_descriptor(method)}"


def access_flags(method) -> set[str]:
    return set((method.get_access_flags_string() or "").split())


def instructions(method):
    code = method.get_code()
    if code is None:
        return []
    return list(code.get_bc().get_instructions())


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
    for instruction in instructions(method):
        if instruction.get_name() in ("const-string", "const-string/jumbo"):
            strings.update(collect_strings(instruction.get_operands()))
    return strings


def reference_strings(instruction) -> list[str]:
    return [value for value in collect_strings(instruction.get_operands()) if "->" in value]


def is_subscription_model_sget(instruction) -> bool:
    if instruction.get_name() != "sget-object":
        return False
    for ref in reference_strings(instruction):
        if not ref.startswith(f"{SUBSCRIPTION_MODEL}->"):
            continue
        rest = ref[len(SUBSCRIPTION_MODEL) + 2 :]
        parts = rest.split(" ", 1)
        if len(parts) == 2 and parts[1] == SUBSCRIPTION_MODEL:
            return True
        parts = rest.split(":", 1)
        if len(parts) == 2 and parts[1] == SUBSCRIPTION_MODEL:
            return True
    return False


def calls_subscription_ctor(instruction) -> bool:
    if not instruction.get_name().startswith("invoke-"):
        return False
    for ref in reference_strings(instruction):
        if not ref.startswith(f"{SUBSCRIPTION_MODEL}->"):
            continue
        rest = ref[len(SUBSCRIPTION_MODEL) + 2 :].replace(" ", "")
        if rest == SUBSCRIPTION_CTOR:
            return True
    return False


def find_cache_read_matches(classes):
    matches = []
    for class_def in classes:
        for method in class_def.get_methods():
            if method.get_name().startswith("<"):
                continue
            descriptor = normalize_descriptor(method)
            if descriptor != f"(){SUBSCRIPTION_MODEL}":
                continue
            if not {"public", "final"} <= access_flags(method):
                continue
            if method.get_code() is None:
                continue
            if SUBSCRIPTION_STRING not in const_strings(method):
                continue
            if not any(is_subscription_model_sget(instruction) for instruction in instructions(method)):
                continue
            matches.append((class_def, method))
    return matches


def find_response_mapper_matches(classes):
    matches = []
    for class_def in classes:
        for method in class_def.get_methods():
            if method.get_name().startswith("<"):
                continue
            descriptor = normalize_descriptor(method)
            if descriptor != f"({SUBSCRIPTION_RESPONSE}){SUBSCRIPTION_MODEL}":
                continue
            if not {"public", "static"} <= access_flags(method):
                continue
            if method.get_code() is None:
                continue
            if not any(calls_subscription_ctor(instruction) for instruction in instructions(method)):
                continue
            matches.append((class_def, method))
    return matches


def find_subscription_ctors(classes):
    return [
        (class_def, method)
        for class_def in classes
        if class_def.get_name() == SUBSCRIPTION_MODEL
        for method in class_def.get_methods()
        if method.get_name() == "<init>" and normalize_descriptor(method) == SUBSCRIPTION_CTOR_DESCRIPTOR
    ]


def find_pairip_classes(classes) -> list[str]:
    return sorted(
        {class_def.get_name() for class_def in classes if class_def.get_name().startswith("Lcom/pairip/")}
    )


def status(ok: bool) -> str:
    return "OK" if ok else "FALHA"


def verify(bundle, config: dict) -> tuple[bool, dict]:
    base_apk = bundle.base_apk
    classes = bundle.classes
    pairip_libs = list(bundle.pairip_libs)

    print(f"APK base: {bundle.base_name}")
    print(f"APKs internos: {', '.join(name for name, _ in bundle.apks)}")
    print(f"DEXs analisados: {bundle.dex_count} | Classes: {len(classes)}")
    print()

    pairip_classes = find_pairip_classes(classes)
    ctor_matches = find_subscription_ctors(classes)
    cache_matches = find_cache_read_matches(classes)
    mapper_matches = find_response_mapper_matches(classes)

    pairip_classes_ok = len(pairip_classes) == 0
    pairip_libs_ok = len(pairip_libs) == 0
    print("PairIP:")
    print(f"  Classes Lcom/pairip/*: {status(pairip_classes_ok)} (count={len(pairip_classes)})")
    for class_name in pairip_classes[:20]:
        print(f"    - {class_name}")
    print(f"  libpairipcore.so: {status(pairip_libs_ok)} (count={len(pairip_libs)})")
    for member_name, entry in pairip_libs:
        print(f"    - {member_name}: {entry}")
    print()

    ctor_ok = len(ctor_matches) == 1
    print("SubscriptionModel:")
    print(
        f"  Construtor {SUBSCRIPTION_CTOR_DESCRIPTOR}: "
        f"{status(ctor_ok)} (count={len(ctor_matches)})"
    )
    for class_def, method in ctor_matches:
        print(f"    - {method_signature(class_def, method)}")
    print()

    cache_ok = len(cache_matches) == 1
    print("Fingerprint SubscriptionCacheReadFingerprint:")
    print(f"  Casamento unico: {status(cache_ok)} (count={len(cache_matches)})")
    for class_def, method in cache_matches:
        print(f"    - {method_signature(class_def, method)}")
    print()

    mapper_ok = len(mapper_matches) == 1
    print("Fingerprint SubscriptionResponseMapperFingerprint:")
    print(f"  Casamento unico: {status(mapper_ok)} (count={len(mapper_matches)})")
    for class_def, method in mapper_matches:
        print(f"    - {method_signature(class_def, method)}")
    print()

    ok = pairip_classes_ok and pairip_libs_ok and ctor_ok and cache_ok and mapper_ok
    return ok, {
        "pairip_classes": len(pairip_classes),
        "pairip_library": len(pairip_libs),
        "subscription_ctor": ctor_ok,
        "cache_read_count": len(cache_matches),
        "response_mapper_count": len(mapper_matches),
    }
