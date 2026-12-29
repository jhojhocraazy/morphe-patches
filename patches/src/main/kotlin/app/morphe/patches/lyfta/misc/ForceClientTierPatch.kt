package app.morphe.patches.lyfta.misc

import app.morphe.patcher.Fingerprint
import app.morphe.patcher.patch.PatchException
import app.morphe.patcher.patch.bytecodePatch
import app.morphe.patches.lyfta.shared.COMPATIBILITY_LYFTA
import app.morphe.patcher.util.returnEarly

/**
 * Matches the method returning the subscription tier string
 * (`SessionManager.getValue("SUBSCRIPTION", null)`). R8 renames the class and method each
 * release, so only the signature and string literal are used (e.g. `Lvad;->t0()` in 1.628).
 */
object TierStringGetterFingerprint : Fingerprint(
    returnType = "Ljava/lang/String;",
    parameters = emptyList(),
    strings = listOf("SUBSCRIPTION"),
    custom = { method, _ -> !method.name.startsWith("<") },
)

/**
 * Matches the boolean premium gate reading the `"premium"` tier literal.
 * Optional: the string getter covers readers that compare the tier directly.
 */
object TierBooleanGateFingerprint : Fingerprint(
    returnType = "Z",
    parameters = emptyList(),
    strings = listOf("premium"),
    custom = { method, _ -> !method.name.startsWith("<") },
)

@Suppress("unused")
val forceClientTierPatch = bytecodePatch(
    name = "Unlock premium features",
    description = "Unlocks Lyfta premium features by setting the client subscription tier to premium.",
    default = true,
) {
    compatibleWith(COMPATIBILITY_LYFTA)
    dependsOn(disablePairipCheckPatch)

    execute {
        // Required anchor: fail loudly instead of reporting success with no tier change.
        val tierMatches = TierStringGetterFingerprint.matchAllOrNull().orEmpty()
        if (tierMatches.size != 1) {
            throw PatchException(
                "Expected exactly 1 client tier string getter " +
                    "(()Ljava/lang/String; with \"SUBSCRIPTION\"), found ${tierMatches.size}.",
            )
        }
        tierMatches.single().method.returnEarly("premium")

        // Optional gate: only patch when it resolves unambiguously.
        TierBooleanGateFingerprint.matchAllOrNull().orEmpty()
            .singleOrNull()
            ?.method
            ?.returnEarly(true)
    }
}
