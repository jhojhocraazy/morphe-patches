package app.morphe.patches.stickerly

import app.morphe.patcher.extensions.InstructionExtensions.addInstructions
import app.morphe.patcher.patch.PatchException
import app.morphe.patcher.patch.bytecodePatch
import app.morphe.patches.stickerly.shared.COMPATIBILITY_STICKERLY
import app.morphe.patches.shared.clearBody

private const val SUBSCRIPTION_MODEL =
    "Lcom/snowcorp/stickerly/android/base/domain/payment/SubscriptionModel;"

@Suppress("unused", "DEPRECATION")
val unlockPlusPatch = bytecodePatch(
    name = "Unlock premium features",
    description = "Unlocks Sticker.ly Plus subscription features without an active subscription. " +
        "If you use Facebook login, uninstall the Facebook app first.",
    default = true,
) {
    compatibleWith(COMPATIBILITY_STICKERLY)

    execute {
        val premiumModelSmali = """
            new-instance v0, $SUBSCRIPTION_MODEL
            new-instance v1, Ljava/util/Date;
            const-wide/16 v2, 0x0
            invoke-direct {v1, v2, v3}, Ljava/util/Date;-><init>(J)V
            new-instance p0, Ljava/util/Date;
            const-wide v2, 0x3bb2cc3d800L
            invoke-direct {p0, v2, v3}, Ljava/util/Date;-><init>(J)V
            const/4 v2, 0x1
            const-string v3, "plus"
            invoke-direct {v0, v2, v3, v1, p0}, $SUBSCRIPTION_MODEL-><init>(ZLjava/lang/String;Ljava/util/Date;Ljava/util/Date;)V
            return-object v0
        """.trimIndent()

        val cacheMatches = SubscriptionCacheReadFingerprint.matchAllOrNull().orEmpty()
        if (cacheMatches.size != 1) {
            throw PatchException(
                "Expected exactly 1 subscription cache reader, found ${cacheMatches.size}.",
            )
        }
        cacheMatches.single().method.apply {
            clearBody()
            addInstructions(0, premiumModelSmali)
        }

        val mapperMatches = SubscriptionResponseMapperFingerprint.matchAllOrNull().orEmpty()
        if (mapperMatches.size != 1) {
            throw PatchException(
                "Expected exactly 1 subscription response mapper, found ${mapperMatches.size}.",
            )
        }
        mapperMatches.single().method.apply {
            clearBody()
            addInstructions(
                0,
                """
                    new-instance v0, $SUBSCRIPTION_MODEL
                    new-instance v1, Ljava/util/Date;
                    const-wide/16 v2, 0x0
                    invoke-direct {v1, v2, v3}, Ljava/util/Date;-><init>(J)V
                    new-instance v4, Ljava/util/Date;
                    const-wide v2, 0x3bb2cc3d800L
                    invoke-direct {v4, v2, v3}, Ljava/util/Date;-><init>(J)V
                    const/4 v2, 0x1
                    const-string v3, "plus"
                    invoke-direct {v0, v2, v3, v1, v4}, $SUBSCRIPTION_MODEL-><init>(ZLjava/lang/String;Ljava/util/Date;Ljava/util/Date;)V
                    return-object v0
                """.trimIndent(),
            )
        }
    }
}
