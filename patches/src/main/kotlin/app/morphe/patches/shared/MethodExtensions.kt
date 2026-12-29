package app.morphe.patches.shared

import app.morphe.patcher.patch.PatchException
import app.morphe.patcher.util.proxy.mutableTypes.MutableMethod
import com.android.tools.smali.dexlib2.builder.BuilderTryBlock
import com.android.tools.smali.dexlib2.builder.MutableMethodImplementation
import java.lang.reflect.Field
import java.lang.reflect.ParameterizedType

/**
 * Removes all instructions and try/catch ranges from the method body.
 *
 * Leaving try blocks pointing at removed instruction offsets makes ART reject the dex.
 */
fun MutableMethod.clearBody() {
    val impl = implementation ?: return
    val field = tryBlocksField
        ?: throw PatchException(
            "MutableMethodImplementation has no List<BuilderTryBlock> field. dexlib2 layout changed?",
        )
    @Suppress("UNCHECKED_CAST")
    (field.get(impl) as MutableList<BuilderTryBlock>).clear()
    val instructionCount = impl.instructions.toList().size
    repeat(instructionCount) { impl.removeInstruction(0) }
}

private val tryBlocksField: Field? = run {
    MutableMethodImplementation::class.java.declaredFields
        .firstOrNull { field ->
            if (!MutableList::class.java.isAssignableFrom(field.type) &&
                !List::class.java.isAssignableFrom(field.type)
            ) {
                return@firstOrNull false
            }
            val genericType = field.genericType as? ParameterizedType ?: return@firstOrNull false
            val elementType = genericType.actualTypeArguments.firstOrNull() ?: return@firstOrNull false
            val elementTypeName = (elementType as? Class<*>)?.name ?: elementType.toString()
            elementTypeName == BuilderTryBlock::class.java.name ||
                elementTypeName.startsWith("${BuilderTryBlock::class.java.name}<")
        }
        ?.apply { isAccessible = true }
}
