package app.morphe.patches.adobescan.misc

import app.morphe.patcher.Fingerprint
import app.morphe.patcher.Match
import app.morphe.patcher.extensions.InstructionExtensions.addInstructions
import app.morphe.patcher.patch.AppTarget
import app.morphe.patcher.patch.Compatibility
import app.morphe.patcher.patch.PatchException
import app.morphe.patcher.patch.classDefBy
import app.morphe.patcher.patch.classDefByOrNull
import app.morphe.patcher.patch.classDefForEach
import app.morphe.patcher.patch.mutableClassDefBy
import app.morphe.patcher.patch.patch
import app.morphe.patcher.util.returnEarly
import app.morphe.patches.shared.AppVersions
import com.android.tools.smali.dexlib2.AccessFlags
import com.android.tools.smali.dexlib2.iface.Method

/**
 * Part A anchor: static getter that reads the OCR and Acrobat Pro subscription keys.
 */
private object OcrServiceFingerprint : Fingerprint(
    isStatic = true,
    returnType = "Z",
    parameters = listOf("L"),
    strings = listOf("ocrServiceSubscribed_KEY", "acrobatProServiceSubscribed_KEY"),
    custom = { method, _ -> AccessFlags.PUBLIC.isSet(method.accessFlags) },
)

/**
 * Part A: static getters in the anchor class that read the Studio Lite and PDF Pack status keys.
 */
private object StudioLiteStatusFingerprint : Fingerprint(
    isStatic = true,
    returnType = "Z",
    parameters = listOf("L"),
    strings = listOf("acrobatStudioLiteSubscriptionStatusKey", "pdfPackSubscriptionStatusKey"),
    custom = { method, _ -> AccessFlags.PUBLIC.isSet(method.accessFlags) },
)

/**
 * Temporary registers t0/t1 let the patcher pick free registers and grow the frame when needed,
 * so the prologue works regardless of the original .locals/registerCount layout.
 */
private val FORCE_FEATURE_FLAG_PROLOGUE = """
    if-eqz p0, :original
    invoke-virtual {p0}, Ljava/lang/Enum;->name()Ljava/lang/String;
    move-result-object t0
    const-string t1, "UNAVAILABLE_SERVICE"
    invoke-virtual {t0, t1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result t0
    if-nez t0, :original
    const/4 t0, 0x1
    return t0
    :original
""".trimIndent()

private const val FEATURE_FLAG_INTERFACE_MIN_BOOLEAN_METHODS = 14

@Suppress("unused")
val forceFeatureFlagsPatch = patch(
    name = "Unlock premium features",
    description = "Unlocks Adobe Scan premium features, including OCR, Acrobat Pro, Studio Lite and PDF Pack, " +
        "by treating subscription checks as active.",
    default = true,
) {
    compatibleWith(
        Compatibility(
            name = "Adobe Scan",
            packageName = AppVersions.ADOBESCAN_PACKAGE,
            targets = listOf(AppTarget(AppVersions.ADOBESCAN)),
        )
    )

    execute {
        applyPartA()
        applyPartB()
    }
}

private fun applyPartA() {
    val primaryMatches = OcrServiceFingerprint.matchAllOrNull().orEmpty()
    if (primaryMatches.size != 1) {
        throw PatchException(
            "Part A: expected exactly 1 method with ocrServiceSubscribed_KEY and " +
                "acrobatProServiceSubscribed_KEY, found ${primaryMatches.size}."
        )
    }

    val primary = primaryMatches.single()
    val primaryClass = primary.originalClassDef
    val statusMatches = StudioLiteStatusFingerprint.matchAllOrNull(primaryClass).orEmpty()
    if (statusMatches.size != 2) {
        throw PatchException(
            "Part A: expected exactly 2 methods with acrobatStudioLiteSubscriptionStatusKey and " +
                "pdfPackSubscriptionStatusKey in ${primaryClass.type}, found ${statusMatches.size}."
        )
    }

    val matches = listOf(primary) + statusMatches
    val signatures = matches.map { it.signature() }
    if (signatures.toSet().size != matches.size) {
        throw PatchException("Part A: expected 3 distinct feature flag methods, found: $signatures")
    }

    matches.forEach { it.method.addInstructions(0, FORCE_FEATURE_FLAG_PROLOGUE) }
}

private fun Match.signature(): String {
    val method = originalMethod
    return buildString {
        append(method.definingClass).append("->").append(method.name).append('(')
        method.parameterTypes.forEach { append(it) }
        append(')').append(method.returnType)
    }
}

private fun applyPartB() {
    val featureFlagInterface = findFeatureFlagInterface()
    val booleanMethodNames = featureFlagInterface.booleanMethodNames

    val implementers = mutableListOf<String>()
    classDefForEach { classDef ->
        val accessFlags = classDef.accessFlags
        if (!AccessFlags.INTERFACE.isSet(accessFlags) &&
            !AccessFlags.ABSTRACT.isSet(accessFlags) &&
            implementsInterface(classDef.type, featureFlagInterface.type, mutableSetOf())
        ) {
            implementers += classDef.type
        }
    }

    if (implementers.isEmpty()) {
        throw PatchException("Part B: no concrete class implements ${featureFlagInterface.type}.")
    }

    var patchedMethods = 0
    for (classType in implementers) {
        val classDef = classDefBy(classType)
        if (classDef.methods.none { it.isContractBooleanMethod(booleanMethodNames) }) continue

        val mutableClass = mutableClassDefBy(classDef)
        for (method in mutableClass.methods) {
            if (method.isContractBooleanMethod(booleanMethodNames)) {
                method.returnEarly(true)
                patchedMethods++
            }
        }
    }

    if (patchedMethods == 0) {
        throw PatchException(
            "Part B: found ${implementers.size} concrete implementer(s) of ${featureFlagInterface.type}, " +
                "but none declares a boolean feature flag method from the interface contract."
        )
    }
}

private fun implementsInterface(type: String, target: String, visited: MutableSet<String>): Boolean {
    if (!visited.add(type)) return false
    val classDef = classDefByOrNull(type) ?: return false
    if (type == target || target in classDef.interfaces) return true
    if (classDef.interfaces.any { implementsInterface(it, target, visited) }) return true
    val superclass = classDef.superclass ?: return false
    return implementsInterface(superclass, target, visited)
}

private fun findFeatureFlagInterface(): FeatureFlagInterface {
    val candidates = mutableListOf<FeatureFlagInterface>()
    classDefForEach { classDef ->
        val accessFlags = classDef.accessFlags
        if (!AccessFlags.PUBLIC.isSet(accessFlags) ||
            !AccessFlags.INTERFACE.isSet(accessFlags) ||
            !AccessFlags.ABSTRACT.isSet(accessFlags) ||
            classDef.superclass != "Ljava/lang/Object;" ||
            classDef.fields.count() != 1
        ) {
            return@classDefForEach
        }

        val abstractMethods = classDef.methods.filter { AccessFlags.ABSTRACT.isSet(it.accessFlags) }
        val booleanContract = abstractMethods.filter { it.parameterTypes.isEmpty() && it.returnType == "Z" }
        val otherAbstract = abstractMethods.filterNot { it.parameterTypes.isEmpty() && it.returnType == "Z" }

        if (booleanContract.size >= FEATURE_FLAG_INTERFACE_MIN_BOOLEAN_METHODS &&
            otherAbstract.size == 2 &&
            otherAbstract.all { it.returnType.startsWith("L") || it.returnType.startsWith("[") }
        ) {
            candidates += FeatureFlagInterface(
                type = classDef.type,
                booleanMethodNames = booleanContract.mapTo(mutableSetOf()) { it.name },
            )
        }
    }

    if (candidates.size != 1) {
        val found = if (candidates.isEmpty()) "none" else candidates.joinToString { it.type }
        throw PatchException("Part B: expected exactly 1 feature flag interface, found ${candidates.size}: $found.")
    }

    return candidates.single()
}

private fun Method.isContractBooleanMethod(names: Set<String>) =
    name in names &&
        parameterTypes.isEmpty() &&
        returnType == "Z" &&
        !AccessFlags.STATIC.isSet(accessFlags) &&
        !AccessFlags.ABSTRACT.isSet(accessFlags)

private data class FeatureFlagInterface(
    val type: String,
    val booleanMethodNames: Set<String>,
)
