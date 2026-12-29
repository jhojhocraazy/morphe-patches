"""Validation logic for the Adobe Scan ForceFeatureFlagsPatch anchors."""

from __future__ import annotations

import re

PACKAGE_NAME = "com.adobe.scan.android"
ACC_PUBLIC = 0x1
ACC_STATIC = 0x8
ACC_INTERFACE = 0x200
ACC_ABSTRACT = 0x400
BOOL_DESCRIPTOR = "()Z"
SINGLE_OBJECT_PARAM_BOOL = re.compile(r"^\(L[^;]+;\)Z$")

PRIMARY_KEYS = {"ocrServiceSubscribed_KEY", "acrobatProServiceSubscribed_KEY"}
STATUS_KEYS = {"acrobatStudioLiteSubscriptionStatusKey", "pdfPackSubscriptionStatusKey"}
MIN_BOOLEAN_CONTRACT_METHODS = 14


def method_descriptor(method) -> str:
    return method.get_descriptor()


def method_return_type(descriptor: str) -> str:
    return descriptor.split(")", 1)[1]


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


def is_public_static_single_object_bool(method) -> bool:
    flags = method.get_access_flags()
    return (
        bool(flags & ACC_PUBLIC)
        and bool(flags & ACC_STATIC)
        and SINGLE_OBJECT_PARAM_BOOL.fullmatch(method_descriptor(method)) is not None
    )


def method_signature(owner_type: str, method) -> str:
    return f"{owner_type}->{method.get_name()}{method_descriptor(method)}"


def format_method(owner_type: str, method, *extra: str) -> str:
    suffix = f" [{', '.join(extra)}]" if extra else ""
    return f"{method_signature(owner_type, method)}{suffix}"


def verify_part_a(classes: list) -> tuple[bool, dict | None, list[str]]:
    lines = []
    primary = []
    for class_def in classes:
        for method in class_def.get_methods():
            if is_public_static_single_object_bool(method) and PRIMARY_KEYS <= const_strings(method):
                primary.append((class_def, method))

    if len(primary) != 1:
        lines.append(f"ERRO: esperado exatamente 1 metodo ancora, encontrado(s) {len(primary)}.")
        for class_def, method in primary:
            lines.append(f"  - {format_method(class_def.get_name(), method)}")
        return False, None, lines

    anchor_class, anchor_method = primary[0]
    owner_type = anchor_class.get_name()
    lines.append(f"Ancora: {format_method(owner_type, anchor_method, *sorted(PRIMARY_KEYS))}")

    statuses = []
    for method in anchor_class.get_methods():
        if is_public_static_single_object_bool(method) and STATUS_KEYS <= const_strings(method):
            statuses.append(method)

    if len(statuses) != 2:
        lines.append(
            f"ERRO: esperados exatamente 2 metodos de status em {owner_type}, encontrado(s) {len(statuses)}."
        )
        for method in statuses:
            lines.append(f"  - {format_method(owner_type, method)}")
        return False, None, lines

    for method in sorted(statuses, key=lambda item: item.get_name()):
        lines.append(f"Status: {format_method(owner_type, method, *sorted(STATUS_KEYS))}")

    lines.append(f"Metodos a modificar na Parte A: {1 + len(statuses)}")
    return (
        True,
        {
            "class_type": owner_type,
            "anchor": method_signature(owner_type, anchor_method),
            "statuses": [method_signature(owner_type, method) for method in statuses],
            "count": 1 + len(statuses),
        },
        lines,
    )


def verify_part_b(classes: list) -> tuple[bool, dict | None, list[str]]:
    lines = []
    by_type = {class_def.get_name(): class_def for class_def in classes}
    candidates = []

    for class_def in classes:
        flags = class_def.get_access_flags()
        if flags & (ACC_PUBLIC | ACC_INTERFACE | ACC_ABSTRACT) != (ACC_PUBLIC | ACC_INTERFACE | ACC_ABSTRACT):
            continue
        if class_def.get_superclassname() != "Ljava/lang/Object;":
            continue
        if len(class_def.get_fields()) != 1:
            continue

        abstract_methods = [
            method for method in class_def.get_methods() if method.get_access_flags() & ACC_ABSTRACT
        ]
        boolean_methods = [
            method for method in abstract_methods if method_descriptor(method) == BOOL_DESCRIPTOR
        ]
        other_methods = [
            method for method in abstract_methods if method_descriptor(method) != BOOL_DESCRIPTOR
        ]
        if (
            len(boolean_methods) >= MIN_BOOLEAN_CONTRACT_METHODS
            and len(other_methods) == 2
            and all(method_return_type(method_descriptor(method)).startswith(("L", "[")) for method in other_methods)
        ):
            candidates.append((class_def, boolean_methods, other_methods))

    if len(candidates) != 1:
        lines.append(f"ERRO: esperada exatamente 1 interface de feature flags, encontrada(s) {len(candidates)}.")
        for class_def, boolean_methods, other_methods in candidates:
            lines.append(
                f"  - {class_def.get_name()} ({len(boolean_methods)} x ()Z, {len(other_methods)} outros)"
            )
        return False, None, lines

    interface, boolean_methods, other_methods = candidates[0]
    interface_type = interface.get_name()
    boolean_names = {method.get_name() for method in boolean_methods}
    other_summary = ", ".join(
        f"{method.get_name()}{method_descriptor(method)}" for method in sorted(other_methods, key=lambda item: item.get_name())
    )
    lines.append(
        f"Interface: {interface_type} ({interface.get_access_flags_string()}, "
        f"{len(interface.get_fields())} campo, {len(boolean_methods)} x ()Z, "
        f"2 objetos: {other_summary})"
    )

    def implements_interface(class_type: str, seen: set[str]) -> bool:
        if class_type in seen:
            return False
        seen.add(class_type)
        class_def = by_type.get(class_type)
        if class_def is None:
            return False
        if class_type == interface_type or interface_type in class_def.get_interfaces():
            return True
        if any(implements_interface(parent, seen) for parent in class_def.get_interfaces()):
            return True
        superclass = class_def.get_superclassname()
        return superclass is not None and implements_interface(superclass, seen)

    implementers = []
    for class_def in classes:
        flags = class_def.get_access_flags()
        if flags & ACC_INTERFACE or flags & ACC_ABSTRACT:
            continue
        if implements_interface(class_def.get_name(), set()):
            implementers.append(class_def)

    if not implementers:
        lines.append(f"ERRO: nenhuma classe concreta implementa {interface_type}.")
        return False, None, lines

    implementer_summary = []
    total_patched = 0
    for implementer in sorted(implementers, key=lambda item: item.get_name()):
        matching = sorted(
            method.get_name()
            for method in implementer.get_methods()
            if method.get_name() in boolean_names
            and method_descriptor(method) == BOOL_DESCRIPTOR
            and not (method.get_access_flags() & ACC_STATIC)
            and not (method.get_access_flags() & ACC_ABSTRACT)
        )
        total_patched += len(matching)
        implementer_summary.append((implementer.get_name(), matching))
        lines.append(
            f"  - {implementer.get_name()} ({implementer.get_access_flags_string()}): "
            f"{len(matching)} metodos ()Z -> {', '.join(matching) if matching else '(nenhum)'}"
        )

    if total_patched == 0:
        lines.append(f"ERRO: {len(implementers)} implementadora(s) localizada(s), mas nenhum metodo ()Z do contrato.")
        return False, None, lines

    lines.append(f"Implementadoras concretas: {len(implementers)}")
    lines.append(f"Metodos a modificar na Parte B: {total_patched}")
    return (
        True,
        {
            "interface": interface_type,
            "boolean_methods": len(boolean_methods),
            "implementers": [{"type": name, "methods": len(methods)} for name, methods in implementer_summary],
            "count": total_patched,
        },
        lines,
    )


def verify(bundle, config: dict) -> tuple[bool, dict]:
    classes = bundle.classes
    print(f"DEXs analisados: {bundle.dex_count} | Classes: {len(classes)}")
    print()

    part_a_ok, part_a, part_a_lines = verify_part_a(classes)
    print(f"Parte A: {'OK' if part_a_ok else 'FALHA'}")
    for line in part_a_lines:
        print(f"  {line}")
    print()

    part_b_ok, part_b, part_b_lines = verify_part_b(classes)
    print(f"Parte B: {'OK' if part_b_ok else 'FALHA'}")
    for line in part_b_lines:
        print(f"  {line}")
    print()

    return part_a_ok and part_b_ok, {
        "part_a": {"ok": part_a_ok, "details": part_a},
        "part_b": {"ok": part_b_ok, "details": part_b},
    }
