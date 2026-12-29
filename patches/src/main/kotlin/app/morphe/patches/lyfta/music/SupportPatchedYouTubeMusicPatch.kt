package app.morphe.patches.lyfta.music

import app.morphe.patcher.Fingerprint
import app.morphe.patcher.extensions.InstructionExtensions.getInstruction
import app.morphe.patcher.extensions.InstructionExtensions.replaceInstruction
import app.morphe.patcher.patch.PatchException
import app.morphe.patcher.patch.bytecodePatch
import app.morphe.patcher.patch.resourcePatch
import app.morphe.patcher.patch.stringOption
import app.morphe.patches.lyfta.misc.disablePairipCheckPatch
import app.morphe.patches.lyfta.shared.COMPATIBILITY_LYFTA
import com.android.tools.smali.dexlib2.Opcode
import com.android.tools.smali.dexlib2.builder.instruction.BuilderInstruction21c
import com.android.tools.smali.dexlib2.iface.instruction.OneRegisterInstruction
import com.android.tools.smali.dexlib2.immutable.reference.ImmutableStringReference
import org.w3c.dom.Element

private const val ORIGINAL_YOUTUBE_MUSIC_PACKAGE = "com.google.android.apps.youtube.music"

private const val PACKAGE_NAME_REGEX = "^[a-z]\\w*(\\.[a-z]\\w*)+\$"

private val youTubeMusicPackages = mapOf(
    "Morphe" to "app.morphe.android.apps.youtube.music",
    "ReVanced" to "app.revanced.android.apps.youtube.music",
    "Anddea" to "anddea.youtube.music",
    "Clone" to "bill.youtube.music",
)

private fun Element.directChildrenNamed(vararg names: String): List<Element> {
    val accepted = names.toSet()
    return (0 until childNodes.length)
        .map { childNodes.item(it) }
        .filterIsInstance<Element>()
        .filter { it.nodeName in accepted }
}

/**
 * Matches the workout music button handler — picks the stock YouTube Music package when
 * Spotify is not connected, otherwise Spotify, then calls `getLaunchIntentForPackage`.
 */
object MusicIntentFingerprint : Fingerprint(
    strings = listOf(
        "com.google.android.apps.youtube.music",
        "com.spotify.music",
    ),
)

// Android 11+ package visibility: without a <queries> entry,
// getLaunchIntentForPackage returns null for the patched package and the music button
// falls back to the "app is not installed" toast. Only the preset packages are added;
// a custom option value needs its own <queries> entry because the resource patch cannot
// read the option.
private val youTubeMusicQueriesPatch = resourcePatch(
    name = "Open patched YouTube Music",
    description = "Registers the patched YouTube Music packages so the workout music button " +
        "can open them instead of the stock package.",
) {
    compatibleWith(COMPATIBILITY_LYFTA)

    execute {
        document("AndroidManifest.xml").use { document ->
            val manifest = document.documentElement
            val queries = manifest.directChildrenNamed("queries").firstOrNull()
                ?: document.createElement("queries").also {
                    val application = manifest.directChildrenNamed("application").single()
                    manifest.insertBefore(it, application)
                }

            val declared = queries.directChildrenNamed("package")
                .map { it.getAttribute("android:name") }
                .toSet()

            youTubeMusicPackages.values.filterNot { it in declared }.forEach { pkg ->
                queries.appendChild(document.createElement("package").also {
                    it.setAttribute("android:name", pkg)
                })
            }
        }
    }
}

@Suppress("unused")
val supportPatchedYouTubeMusicPatch = bytecodePatch(
    name = "Open patched YouTube Music",
    description = "Opens the patched YouTube Music app from the workout music button " +
        "instead of the stock YouTube Music package. Supports Morphe, ReVanced, Anddea and Clone " +
        "by default; custom packages may require a <queries> entry on Android 11+.",
    default = true,
) {
    compatibleWith(COMPATIBILITY_LYFTA)
    dependsOn(youTubeMusicQueriesPatch, disablePairipCheckPatch)

    val youTubeMusicPackage by stringOption(
        key = "youTubeMusicPackage",
        default = "app.morphe.android.apps.youtube.music",
        values = youTubeMusicPackages,
        title = "YouTube Music package",
        description = "Package name of the patched YouTube Music app installed on the device.",
        required = true,
    ) { it!!.matches(Regex(PACKAGE_NAME_REGEX)) }

    execute {
        val matches = MusicIntentFingerprint.matchAllOrNull().orEmpty()
        if (matches.size != 1) {
            throw PatchException(
                "Expected exactly 1 workout music intent handler, found ${matches.size}.",
            )
        }
        val match = matches.single()
        val method = match.method
        val constIndex = match.stringMatches
            .first { it.string == ORIGINAL_YOUTUBE_MUSIC_PACKAGE }
            .index
        val register = method.getInstruction<OneRegisterInstruction>(constIndex).registerA
        method.replaceInstruction(
            constIndex,
            BuilderInstruction21c(
                Opcode.CONST_STRING,
                register,
                ImmutableStringReference(youTubeMusicPackage!!),
            ),
        )
    }
}
