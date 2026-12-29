package app.morphe.patches.stickerly.shared

import app.morphe.patcher.patch.ApkFileType
import app.morphe.patcher.patch.AppTarget
import app.morphe.patcher.patch.Compatibility
import app.morphe.patches.shared.AppVersions

internal val COMPATIBILITY_STICKERLY = Compatibility(
    name = "Sticker.ly",
    packageName = AppVersions.STICKERLY_PACKAGE,
    apkFileType = ApkFileType.XAPK,
    appIconColor = 0x00ADEF,
    targets = listOf(AppTarget(AppVersions.STICKERLY)),
)
