"""Shared artifact loading and inspection for verify_targets.py."""

from __future__ import annotations

import logging
import re
import shutil
import tempfile
import zipfile
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

try:
    from loguru import logger

    logger.remove()
except Exception:
    pass

logging.getLogger("androguard").setLevel(logging.ERROR)

from androguard.core.apk import APK  # noqa: E402
from androguard.core.dex import DEX  # noqa: E402

DEX_NAME_RE = re.compile(r"^classes\d*\.dex$")


class ArtifactError(Exception):
    """Invalid, unreadable, or incompatible target artifact."""


@dataclass
class NativePairipHits:
    libraries: list[tuple[str, str]] = field(default_factory=list)
    vmrunner: list[tuple[str, str]] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.libraries or self.vmrunner)


class Bundle:
    """An APK or the APKs extracted from an APKM/XAPK archive."""

    def __init__(self, target: Path):
        self.target = target
        self.apks: list[tuple[str, Path]] = []
        self._temp_dir: tempfile.TemporaryDirectory[str] | None = None
        self._classes = None
        self._dex_count = 0
        self._native_scanned = False

        self.base_name = ""
        self.base_path = Path()
        self.base_apk: APK | None = None
        self.package_name = ""
        self.version_name = ""
        self.version_code = ""

        self.abis: set[str] = set()
        self.pairip_libs: list[tuple[str, str]] = []
        self.vmrunner_hits: list[tuple[str, str]] = []

    def open(self) -> None:
        suffix = self.target.suffix.lower()
        if suffix == ".apk":
            self.apks = [(self.target.name, self.target)]
        else:
            try:
                self._temp_dir = tempfile.TemporaryDirectory(prefix="morphe-verify-")
                work_dir = Path(self._temp_dir.name)
                with zipfile.ZipFile(self.target) as archive:
                    members = [
                        info
                        for info in archive.infolist()
                        if not info.is_dir() and info.filename.lower().endswith(".apk")
                    ]
                    if not members:
                        raise ArtifactError("arquivo sem APKs internos")
                    for index, info in enumerate(members):
                        dest = work_dir / f"{index:02d}-{Path(info.filename).name}"
                        with archive.open(info) as source, dest.open("wb") as output:
                            shutil.copyfileobj(source, output)
                        self.apks.append((info.filename, dest))
            except ArtifactError:
                self.close()
                raise
            except Exception as error:
                self.close()
                raise ArtifactError(f"nao foi possivel ler {self.target}: {error}") from error

    def close(self) -> None:
        if self._temp_dir is not None:
            self._temp_dir.cleanup()
            self._temp_dir = None

    def load_base(self, expected_package: str) -> None:
        def priority(item: tuple[str, Path]) -> tuple[int, str]:
            name = Path(item[0]).name.lower()
            if name == "base.apk":
                rank = 0
            elif name == f"{expected_package}.apk":
                rank = 1
            elif not name.startswith(("split_", "config.")):
                rank = 2
            else:
                rank = 3
            return rank, name

        found_packages = []
        for member_name, apk_path in sorted(self.apks, key=priority):
            try:
                apk = APK(str(apk_path))
            except Exception as error:
                raise ArtifactError(f"APK invalido em {member_name}: {error}") from error
            package_name = apk.get_package()
            found_packages.append(package_name)
            if package_name != expected_package:
                continue

            self.base_name = member_name
            self.base_path = apk_path
            self.base_apk = apk
            self.package_name = package_name
            self.version_name = apk.get_androidversion_name()
            self.version_code = apk.get_androidversion_code()
            return

        packages = ", ".join(f"{name}={pkg}" for name, pkg in zip(self.apks, found_packages))
        raise ArtifactError(
            f"pacote esperado {expected_package!r}, encontrado(s): {packages or '(nenhum)'}"
        )

    def scan_native(self) -> NativePairipHits:
        if not self._native_scanned:
            for member_name, apk_path in self.apks:
                try:
                    with zipfile.ZipFile(apk_path) as archive:
                        for entry in archive.namelist():
                            normalized = entry.replace("\\", "/")
                            parts = normalized.split("/")
                            if len(parts) >= 3 and parts[0] == "lib" and parts[1]:
                                self.abis.add(parts[1])

                            basename = normalized.rsplit("/", 1)[-1]
                            if basename.lower() == "libpairipcore.so":
                                self.pairip_libs.append((member_name, entry))
                            elif DEX_NAME_RE.fullmatch(basename):
                                data = archive.read(entry)
                                if b"VMRunner" in data:
                                    self.vmrunner_hits.append((member_name, entry))
                except Exception as error:
                    raise ArtifactError(
                        f"nao foi possivel inspecionar {member_name}: {error}"
                    ) from error
            self._native_scanned = True

        return NativePairipHits(
            libraries=list(self.pairip_libs),
            vmrunner=list(self.vmrunner_hits),
        )

    @property
    def classes(self):
        if self._classes is None:
            classes = []
            dex_count = 0
            for member_name, apk_path in self.apks:
                try:
                    with zipfile.ZipFile(apk_path) as archive:
                        for entry in archive.namelist():
                            if not DEX_NAME_RE.fullmatch(entry.rsplit("/", 1)[-1]):
                                continue
                            dex_count += 1
                            classes.extend(DEX(archive.read(entry)).get_classes())
                except Exception as error:
                    raise ArtifactError(
                        f"nao foi possivel ler DEX de {member_name}: {error}"
                    ) from error
            self._classes = classes
            self._dex_count = dex_count
        return self._classes

    @property
    def dex_count(self) -> int:
        if self._classes is None:
            _ = self.classes
        return self._dex_count


@contextmanager
def open_bundle(target: Path, expected_package: str):
    bundle = Bundle(target)
    try:
        bundle.open()
        bundle.load_base(expected_package)
        bundle.scan_native()
        yield bundle
    finally:
        bundle.close()
