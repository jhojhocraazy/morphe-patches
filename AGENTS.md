# Diretrizes do monorepo morphe-patches

## Stack obrigatório
- Morphe Patcher `2.9.0`
- Plugin de patches `2.3.1` (`software.morphe.patches`)
- Grupo `dev.jhojhocraazy.morphe`
- ABI exigida `arm64-v8a`

## Política de segurança
- Nunca aplicar bypass estático em apps com VM nativa PairIP (`libpairipcore.so` / `VMRunner`).
- Manter esses apps travados na última versão funcional, com `autoUpdate: false` em `apps.json`.

## Fonte única de verdade
- `apps.json` na raiz controla `packageName`, `currentVersion`, `currentVersionCode`, `requiredAbi`, `forbidNativePairip` e `autoUpdate`.

## Higiene
- Extrações temporárias sempre em `%TEMP%` e removidas ao final.
- Nunca commitar `.apk`, `.xapk` ou `.mpp`.
