package app.morphe.patches.stickerly

import app.morphe.patcher.Fingerprint
import app.morphe.patcher.fieldAccess
import app.morphe.patcher.methodCall
import app.morphe.patcher.string
import com.android.tools.smali.dexlib2.AccessFlags
import com.android.tools.smali.dexlib2.Opcode

private const val SUBSCRIPTION_MODEL =
    "Lcom/snowcorp/stickerly/android/base/domain/payment/SubscriptionModel;"
private const val SUBSCRIPTION_RESPONSE =
    "Lcom/snowcorp/stickerly/android/base/data/serverapi/SubscriptionResponse;"

internal val SubscriptionCacheReadFingerprint = Fingerprint(
    returnType = SUBSCRIPTION_MODEL,
    accessFlags = listOf(AccessFlags.PUBLIC, AccessFlags.FINAL),
    parameters = emptyList(),
    filters = listOf(
        string("subscription_model"),
        fieldAccess(
            definingClass = SUBSCRIPTION_MODEL,
            type = SUBSCRIPTION_MODEL,
            opcode = Opcode.SGET_OBJECT,
        ),
    ),
)

internal val SubscriptionResponseMapperFingerprint = Fingerprint(
    returnType = SUBSCRIPTION_MODEL,
    accessFlags = listOf(AccessFlags.PUBLIC, AccessFlags.STATIC),
    parameters = listOf(SUBSCRIPTION_RESPONSE),
    filters = listOf(
        methodCall(
            smali = "$SUBSCRIPTION_MODEL-><init>(ZLjava/lang/String;Ljava/util/Date;Ljava/util/Date;)V",
        ),
    ),
)
