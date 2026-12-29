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

## Referência oficial de estilo
- `MorpheApp/morphe-patches` (https://github.com/MorpheApp/morphe-patches) é a referência permanente para layout do repositório, nomenclatura de patches e fluxo de release/changelog.
- Nomes de patches: sentence case, claros e didáticos, sem jargão interno (ex.: `Unlock premium features`, `Bypass license verification`), sempre com descrição objetiva do efeito prático para o usuário final.
- Commits seguem Conventional Commits (`feat`, `fix`, `perf`, `bump`, `build(Needs bump)`, `chore`, `ci`, `docs`). O release agrupa as notas por tipo como na referência.
- `patches-list.json`, `patches-bundle.json`, `CHANGELOG.md` e a seção entre `<!-- PATCHES_START -->` e `<!-- PATCHES_END -->` do `README.md` são gerados pelo `release.yml`; não editar manualmente.
- A versão da tag `v*.*.*` deve ser igual à `version` de `gradle.properties`.

## Higiene
- Extrações temporárias sempre em `%TEMP%` e removidas ao final.
- Nunca commitar `.apk`, `.xapk` ou `.mpp`.
