package app.morphe.patches.lyfta.shared

import app.morphe.patcher.patch.AppTarget
import app.morphe.patcher.patch.Compatibility
import app.morphe.patches.shared.AppVersions

// Locked to 1.614: the last Lyfta release without libpairipcore.so / native PairIP VM checks.
internal val COMPATIBILITY_LYFTA = Compatibility(
    name = "Lyfta",
    packageName = AppVersions.LYFTA_PACKAGE,
    targets = listOf(AppTarget(AppVersions.LYFTA)),
)
