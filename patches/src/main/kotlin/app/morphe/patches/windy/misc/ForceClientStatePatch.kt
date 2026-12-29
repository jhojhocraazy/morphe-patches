package app.morphe.patches.windy.misc

import app.morphe.patcher.patch.AppTarget
import app.morphe.patcher.patch.Compatibility
import app.morphe.patcher.patch.PatchException
import app.morphe.patcher.patch.rawResourcePatch
import app.morphe.patches.shared.AppVersions

private val STORE_ALIAS_REGEX = Regex(
    """([A-Za-z_$][\w$]*)=new [A-Za-z_$][\w$]*\(\{ident:`store`\}\)""",
)

private val SUBSCRIPTION_DEFAULT_REGEX = Regex(
    """subscription:\{def:null,allowed:e=>!0,save:!0,nativeSync:!0\},subscriptionInfo:\{def:null,allowed:([A-Za-z_$][\w$]*)\},""",
)

private val PREMIUM_FLAG_REGEX = Regex(
    """([A-Za-z_$][\w$]*)=!!([A-Za-z_$][\w$]*)\.get\(`subscription`\),\1\|\|\2\.once\(`subscription`,e=>\1=!!e\)""",
)

private val HAS_ANY_REGEX = Regex(
    """([A-Za-z_$][\w$]*)=\(\)=>([A-Za-z_$][\w$]*)\.get\(`subscription`\)!==null""",
)

@Suppress("unused")
val forceClientStatePatch = rawResourcePatch(
    name = "Unlock premium features",
    description = "Unlocks Windy Premium features by keeping the subscription state active " +
        "in the app's mobile bundle.",
    default = true,
) {
    compatibleWith(
        Compatibility(
            name = "Windy.com",
            packageName = AppVersions.WINDY_PACKAGE,
            targets = listOf(AppTarget(AppVersions.WINDY)),
        ),
    )

    execute {
        val versionDirs = get("assets/public/v")
            .listFiles()
            .orEmpty()
            .filter { it.isDirectory }
        if (versionDirs.size != 1) {
            throw PatchException(
                "Windy: expected exactly 1 directory under assets/public/v, found ${versionDirs.size}.",
            )
        }

        val versionDir = versionDirs.single()
        val mobileFiles = versionDir.listFiles()
            .orEmpty()
            .filter { it.isFile && it.name == "mobile.js" }
        if (mobileFiles.size != 1) {
            throw PatchException(
                "Windy: expected exactly 1 mobile.js in assets/public/v/${versionDir.name}, found ${mobileFiles.size}.",
            )
        }

        val bundleFile = mobileFiles.single()
        val original = bundleFile.readText(Charsets.UTF_8)
        if (original.isEmpty()) {
            throw PatchException("Windy: mobile.js is empty.")
        }

        val store = singleMatch(STORE_ALIAS_REGEX, original, "store alias").groupValues[1]

        var content = original
        content = applySinglePatch(
            content,
            "P1 subscription store default",
            SUBSCRIPTION_DEFAULT_REGEX,
        ) { match ->
            val validator = match.groupValues[1]
            "subscription:{def:`premium`,allowed:e=>!0,save:!0,nativeSync:!0}," +
                "subscriptionInfo:{def:null,allowed:$validator},"
        }
        content = applySinglePatch(
            content,
            "P2 premium flag init",
            PREMIUM_FLAG_REGEX,
        ) { match ->
            val flag = match.groupValues[1]
            val storeAlias = match.groupValues[2]
            "$flag=!0,!0||$storeAlias.once(`subscription`,e=>$flag=!0)"
        }
        content = applySinglePatch(
            content,
            "P3 hasAny gate",
            HAS_ANY_REGEX,
        ) { match ->
            "${match.groupValues[1]}=()=>!0"
        }
        content = applySinglePatch(
            content,
            "P4 subscription store clear",
            Regex(Regex.escape("$store.set(`subscription`,null),$store.set(`subscriptionInfo`,null)")),
        ) {
            "void 0"
        }
        content = applySinglePatch(
            content,
            "P5 body class direction",
            Regex(Regex.escape("e&&document.body.classList.remove(`subs-\${e}`)")),
        ) {
            "e&&document.body.classList.add(`subs-\${e}`)"
        }

        bundleFile.writeText(content, Charsets.UTF_8)
    }
}

private fun singleMatch(regex: Regex, content: String, label: String): MatchResult {
    val matches = regex.findAll(content).toList()
    if (matches.size != 1) {
        throw PatchException("Windy: '$label' expected exactly 1 match, found ${matches.size}.")
    }
    return matches.single()
}

private fun applySinglePatch(
    content: String,
    label: String,
    regex: Regex,
    replacement: (MatchResult) -> String,
): String {
    val match = singleMatch(regex, content, label)
    return content.replaceRange(match.range, replacement(match))
}
