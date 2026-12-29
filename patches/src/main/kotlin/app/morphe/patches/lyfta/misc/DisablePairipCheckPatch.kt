package app.morphe.patches.lyfta.misc

import app.morphe.patcher.Fingerprint
import app.morphe.patcher.extensions.InstructionExtensions.addInstruction
import app.morphe.patcher.extensions.InstructionExtensions.replaceInstruction
import app.morphe.patcher.fieldAccess
import app.morphe.patcher.patch.InstallerType
import app.morphe.patcher.patch.PatchAvailability
import app.morphe.patcher.patch.PatchException
import app.morphe.patcher.patch.bytecodePatch
import app.morphe.patcher.patch.resourcePatch
import app.morphe.patches.lyfta.shared.COMPATIBILITY_LYFTA
import app.morphe.patcher.util.returnEarly
import com.android.tools.smali.dexlib2.Opcode
import com.android.tools.smali.dexlib2.iface.instruction.OneRegisterInstruction
import org.w3c.dom.Element

private const val ANDROID_NAMESPACE = "http://schemas.android.com/apk/res/android"
private const val PAIRIP_LICENSE_ACTIVITY = "com.pairip.licensecheck.LicenseActivity"
private const val PAIRIP_LICENSE_PERMISSION = "com.android.vending.CHECK_LICENSE"

private fun Element.directChildrenNamed(name: String): List<Element> =
    (0 until childNodes.length)
        .map { childNodes.item(it) }
        .filterIsInstance<Element>()
        .filter { it.nodeName == name }

private fun Element.androidName(): String {
    val qualified = getAttributeNS(ANDROID_NAMESPACE, "name")
    return if (qualified.isNotEmpty()) qualified else getAttribute("android:name")
}

/** Matches `LicenseClient.checkLicense()` — the main entry point starting the license check. */
private object CheckLicenseFingerprint : Fingerprint(
    definingClass = "Lcom/pairip/licensecheck/LicenseClient;",
    name = "checkLicense",
)

/** Matches `LicenseClient.processResponse()` — handles the license server response. */
private object ProcessLicenseResponseFingerprint : Fingerprint(
    definingClass = "Lcom/pairip/licensecheck/LicenseClient;",
    name = "processResponse",
)

/** Matches `LicenseClient.performLocalInstallerCheck()` — fails when not installed from Play Store. */
private object LocalInstallerCheckFingerprint : Fingerprint(
    definingClass = "Lcom/pairip/licensecheck/LicenseClient;",
    name = "performLocalInstallerCheck",
)

/** Matches `LicenseClient.startErrorDialogActivity()` — launches the "Google Play" error dialog. */
private object StartErrorDialogFingerprint : Fingerprint(
    definingClass = "Lcom/pairip/licensecheck/LicenseClient;",
    name = "startErrorDialogActivity",
)

/** Matches `LicenseClient.scheduleAppShutdown()` — kills the app after a failed check. */
private object ScheduleAppShutdownFingerprint : Fingerprint(
    definingClass = "Lcom/pairip/licensecheck/LicenseClient;",
    name = "scheduleAppShutdown",
)

/** Matches `LicenseClient.initializeLicenseCheck()` — second entry point called by the provider. */
private object InitializeLicenseCheckFingerprint : Fingerprint(
    definingClass = "Lcom/pairip/licensecheck/LicenseClient;",
    name = "initializeLicenseCheck",
)

/** Matches `LicenseContentProvider.onCreate()` — starts a license check at app startup. */
private object LicenseContentProviderOnCreateFingerprint : Fingerprint(
    definingClass = "Lcom/pairip/licensecheck/LicenseContentProvider;",
    name = "onCreate",
)

/** Matches `SignatureCheck.verifyIntegrity()` — throws when the APK signature is not Play's. */
private object SignatureCheckFingerprint : Fingerprint(
    definingClass = "Lcom/pairip/SignatureCheck;",
    name = "verifyIntegrity",
)

/** Matches `SignatureCheck.verifySignatureMatches()` — public signature-match check. */
private object SignatureCheckVerifySignatureMatchesFingerprint : Fingerprint(
    definingClass = "Lcom/pairip/SignatureCheck;",
    name = "verifySignatureMatches",
    returnType = "Z",
    parameters = listOf("Ljava/lang/String;"),
)

/** Matches any method reading the `repeatedCheckEnabled` static boolean field. */
private object RepeatedCheckFingerprint : Fingerprint(
    filters = listOf(
        fieldAccess(
            opcode = Opcode.SGET_BOOLEAN,
            name = "repeatedCheckEnabled",
        ),
    ),
)

/** Matches `LicenseClient.startPaywallActivity()` — launches PairIP's paywall. */
private object StartPaywallActivityFingerprint : Fingerprint(
    definingClass = "Lcom/pairip/licensecheck/LicenseClient;",
    name = "startPaywallActivity",
)

/** Matches `LicenseClient.startLicenseActivity()` — starts LicenseActivity; failure runs exitAction. */
private object StartLicenseActivityFingerprint : Fingerprint(
    definingClass = "Lcom/pairip/licensecheck/LicenseClient;",
    name = "startLicenseActivity",
    returnType = "V",
    parameters = listOf("Landroid/content/Intent;"),
)

/** Matches `LicenseClient.bindToLicensingService()` — binds to Google Play's licensing service. */
private object BindToLicensingServiceFingerprint : Fingerprint(
    definingClass = "Lcom/pairip/licensecheck/LicenseClient;",
    name = "bindToLicensingService",
    returnType = "V",
    parameters = listOf("Z"),
)

/** Matches `LicenseClient.scheduleRepeatedLicenseCheck()` — schedules a background recheck. */
private object ScheduleRepeatedLicenseCheckFingerprint : Fingerprint(
    definingClass = "Lcom/pairip/licensecheck/LicenseClient;",
    name = "scheduleRepeatedLicenseCheck",
    returnType = "V",
)

/** Matches `LicenseClient.handleTrialEnd()` — starts a fresh license connection on trial end. */
private object HandleTrialEndFingerprint : Fingerprint(
    definingClass = "Lcom/pairip/licensecheck/LicenseClient;",
    name = "handleTrialEnd",
    returnType = "V",
    parameters = emptyList(),
)

/** Matches `LicenseClient$1.run()` — the exitAction that calls `System.exit(0)`. */
private object LicenseClientExitActionFingerprint : Fingerprint(
    definingClass = "Lcom/pairip/licensecheck/LicenseClient\$1;",
    name = "run",
    returnType = "V",
    parameters = emptyList(),
)

/** Matches `LicenseActivity.showPaywallAndCloseApp()` — PairIP's own paywall screen. */
private object ShowPaywallAndCloseAppFingerprint : Fingerprint(
    definingClass = "Lcom/pairip/licensecheck/LicenseActivity;",
    name = "showPaywallAndCloseApp",
)

/** Matches `LicenseActivity.onStart()` — dispatches paywall or error dialog. */
private object LicenseActivityOnStartFingerprint : Fingerprint(
    definingClass = "Lcom/pairip/licensecheck/LicenseActivity;",
    name = "onStart",
    returnType = "V",
    parameters = emptyList(),
)

/** Matches `LicenseActivity.showErrorDialog()` — displays the Google Play error dialog. */
private object LicenseActivityShowErrorDialogFingerprint : Fingerprint(
    definingClass = "Lcom/pairip/licensecheck/LicenseActivity;",
    name = "showErrorDialog",
    returnType = "V",
    parameters = emptyList(),
)

/** Matches `LicenseActivity.logAndShowErrorDialog(String)`. */
private object LicenseActivityLogAndShowErrorDialogStringFingerprint : Fingerprint(
    definingClass = "Lcom/pairip/licensecheck/LicenseActivity;",
    name = "logAndShowErrorDialog",
    returnType = "V",
    parameters = listOf("Ljava/lang/String;"),
)

/** Matches `LicenseActivity.logAndShowErrorDialog(String, Exception)`. */
private object LicenseActivityLogAndShowErrorDialogStringExceptionFingerprint : Fingerprint(
    definingClass = "Lcom/pairip/licensecheck/LicenseActivity;",
    name = "logAndShowErrorDialog",
    returnType = "V",
    parameters = listOf("Ljava/lang/String;", "Ljava/lang/Exception;"),
)

/** Matches `LicenseActivity.closeApp()` — chooses graceful close or immediate exit. */
private object LicenseActivityCloseAppFingerprint : Fingerprint(
    definingClass = "Lcom/pairip/licensecheck/LicenseActivity;",
    name = "closeApp",
    returnType = "V",
    parameters = emptyList(),
)

/** Matches `LicenseActivity.closeAllTasks()` — removes app tasks before exiting. */
private object LicenseActivityCloseAllTasksFingerprint : Fingerprint(
    definingClass = "Lcom/pairip/licensecheck/LicenseActivity;",
    name = "closeAllTasks",
    returnType = "V",
    parameters = emptyList(),
)

/** Matches `LicenseActivity.exitApp()` — finishes the task and calls `System.exit(0)`. */
private object LicenseActivityExitAppFingerprint : Fingerprint(
    definingClass = "Lcom/pairip/licensecheck/LicenseActivity;",
    name = "exitApp",
    returnType = "V",
    parameters = emptyList(),
)

/** Matches `TrialClient.stopTrial()` — triggers the trial-end license check. */
private object TrialClientStopTrialFingerprint : Fingerprint(
    definingClass = "Lcom/pairip/licensecheck/TrialClient;",
    name = "stopTrial",
    returnType = "V",
    parameters = listOf("Landroid/content/Context;"),
)

/**
 * Matches `ResponseValidator.validateResponse()` / `LicenseResponseHelper.validateResponse()` —
 * validates the license server response.
 */
private object ValidateLicenseResponseFingerprint : Fingerprint(
    custom = { method, classDef ->
        (classDef.type == "Lcom/pairip/licensecheck/ResponseValidator;" ||
            classDef.type == "Lcom/pairip/licensecheck/LicenseResponseHelper;") &&
            method.name == "validateResponse"
    },
)

private val disablePairipManifestCleanupPatch = resourcePatch(
    name = "Remove license verification manifest entries",
    description = "Removes the PairIP license activity and the Google Play license permission from AndroidManifest.xml.",
) {
    compatibleWith(COMPATIBILITY_LYFTA)

    execute {
        document("AndroidManifest.xml").use { document ->
            val manifest = document.documentElement
            val application = manifest.directChildrenNamed("application").single()
            application.directChildrenNamed("activity")
                .filter { it.androidName() == PAIRIP_LICENSE_ACTIVITY }
                .forEach { application.removeChild(it) }
            manifest.directChildrenNamed("uses-permission")
                .filter { it.androidName() == PAIRIP_LICENSE_PERMISSION }
                .forEach { manifest.removeChild(it) }
        }
    }
}

@Suppress("unused")
val disablePairipCheckPatch = bytecodePatch(
    name = "Bypass license verification",
    description = "Bypasses Google Play license verification (PairIP) so the patched app starts " +
        "without license errors, paywalls or forced exits.",
    default = true,
) {
    compatibleWith(COMPATIBILITY_LYFTA)

    availability { installer, _ ->
        when (installer) {
            InstallerType.MOUNT -> PatchAvailability.UNAVAILABLE
            InstallerType.STANDARD, InstallerType.SHIZUKU -> PatchAvailability.REQUIRED
        }
    }

    dependsOn(disablePairipManifestCleanupPatch)

    execute {
        // Core targets: without them PairIP's response handling stays untouched.
        val processMatches = ProcessLicenseResponseFingerprint.matchAllOrNull().orEmpty()
        if (processMatches.size != 1) {
            throw PatchException(
                "Expected exactly 1 PairIP processResponse method, found ${processMatches.size}.",
            )
        }
        val validateMatches = ValidateLicenseResponseFingerprint.matchAllOrNull().orEmpty()
        if (validateMatches.size != 1) {
            throw PatchException(
                "Expected exactly 1 PairIP validateResponse method, found ${validateMatches.size}.",
            )
        }
        val processMatch = processMatches.single()
        val validateMatch = validateMatches.single()

        // Set the first parameter (responseCode) to 0 (success).
        processMatch.method.addInstruction(0, "const/4 p1, 0x0")

        // Disable the repeated check if present. Match against the original method so the
        // index still points at the original sget-boolean; +1 accounts for the instruction
        // inserted at index 0 above.
        RepeatedCheckFingerprint.matchOrNull(processMatch.originalMethod)?.let { repeated ->
            val repeatedCheck = repeated.instructionMatches.first()
            val register = repeatedCheck.getInstruction<OneRegisterInstruction>().registerA
            repeated.method.replaceInstruction(
                repeatedCheck.index + 1,
                "const/4 v$register, 0x0",
            )
        }

        // Short-circuit license response validation.
        validateMatch.method.returnEarly()

        // Pass the local installer check even when not installed from Play Store.
        LocalInstallerCheckFingerprint.methodOrNull?.returnEarly(true)

        // Never launch the license error dialog, no matter which sub-check failed.
        StartErrorDialogFingerprint.methodOrNull?.returnEarly()

        // Never launch PairIP's paywall.
        StartPaywallActivityFingerprint.methodOrNull?.returnEarly()
        ShowPaywallAndCloseAppFingerprint.methodOrNull?.returnEarly()

        // Never kill the app after a silently failed check.
        ScheduleAppShutdownFingerprint.methodOrNull?.returnEarly()

        // Stop both license check entry points.
        CheckLicenseFingerprint.methodOrNull?.returnEarly()
        InitializeLicenseCheckFingerprint.methodOrNull?.returnEarly()

        // Report the content provider as loaded without starting any check.
        LicenseContentProviderOnCreateFingerprint.methodOrNull?.returnEarly(true)

        // Skip the APK signature check — any patched install is re-signed.
        SignatureCheckFingerprint.methodOrNull?.returnEarly()
        SignatureCheckVerifySignatureMatchesFingerprint.methodOrNull?.returnEarly(true)

        // Hardening: close residual PairIP license, dialog and exit paths.
        StartLicenseActivityFingerprint.methodOrNull?.returnEarly()
        BindToLicensingServiceFingerprint.methodOrNull?.returnEarly()
        ScheduleRepeatedLicenseCheckFingerprint.methodOrNull?.returnEarly()
        HandleTrialEndFingerprint.methodOrNull?.returnEarly()
        LicenseClientExitActionFingerprint.methodOrNull?.returnEarly()
        TrialClientStopTrialFingerprint.methodOrNull?.returnEarly()

        LicenseActivityOnStartFingerprint.methodOrNull?.returnEarly()
        LicenseActivityShowErrorDialogFingerprint.methodOrNull?.returnEarly()
        LicenseActivityLogAndShowErrorDialogStringFingerprint.methodOrNull?.returnEarly()
        LicenseActivityLogAndShowErrorDialogStringExceptionFingerprint.methodOrNull?.returnEarly()
        LicenseActivityCloseAppFingerprint.methodOrNull?.returnEarly()
        LicenseActivityCloseAllTasksFingerprint.methodOrNull?.returnEarly()
        LicenseActivityExitAppFingerprint.methodOrNull?.returnEarly()
    }
}
