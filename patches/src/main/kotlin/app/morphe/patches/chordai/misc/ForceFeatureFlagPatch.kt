package app.morphe.patches.chordai.misc

import app.morphe.patcher.Fingerprint
import app.morphe.patcher.patch.AppTarget
import app.morphe.patcher.patch.Compatibility
import app.morphe.patcher.patch.patch
import app.morphe.patcher.util.returnEarly
import app.morphe.patches.shared.AppVersions

internal val COMPATIBILITY_CHORDAI = Compatibility(
    name = "Chord AI",
    packageName = AppVersions.CHORDAI_PACKAGE,
    targets = listOf(AppTarget(AppVersions.CHORDAI)),
)

internal object ForceFeatureFlagFingerprint : Fingerprint(
    returnType = "Z",
    parameters = emptyList(),
    strings = listOf("cai_p_date_billing_v2"),
)

@Suppress("unused")
val forceFeatureFlagPatch = patch(
    name = "Unlock premium features",
    description = "Unlocks Chord AI premium features by treating the app's billing status as active.",
    default = true,
) {
    compatibleWith(COMPATIBILITY_CHORDAI)

    execute {
        ForceFeatureFlagFingerprint.method.returnEarly(true)
    }
}
