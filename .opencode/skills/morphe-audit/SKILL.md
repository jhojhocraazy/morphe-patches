---
name: Morphe Audit
description: Checklist técnico de auditoria de alvos Morphe (ABI arm64-v8a, PairIP/VM nativa, fingerprints count=1 e apksigner verify).
---

# Auditoria Morphe

Use antes de aceitar uma nova versão de app ou gerar um bundle `.mpp`.

## Checklist
- [ ] **ABI `arm64-v8a`**: confirmar `lib/arm64-v8a/` no APK base (e nos splits de XAPK/APKM) e ausência de dependência obrigatória de outra ABI.
- [ ] **PairIP/VM nativa**: confirmar ausência de `libpairipcore.so`, de classes `Lcom/pairip/*` e de referências a `VMRunner`. Se presente, não aplicar bypass estático; travar na última versão funcional com `autoUpdate: false` no `apps.json`.
- [ ] **Fingerprints**: executar `python scripts/verify_targets.py --app <chave> <caminho>` e confirmar `count=1` para cada fingerprint obrigatório; qualquer `0` ou `>1` exige manutenção.
- [ ] **Assinatura**: rodar `apksigner verify --verbose --print-certs <apk>` e confirmar a verificação do esquema de assinatura esperado.
- [ ] **Higiene**: extrações somente em `%TEMP%`, remover ao final; nunca commitar `.apk`, `.xapk` ou `.mpp`.

## Falhas comuns
- `count=0`: âncora removida ou renomeada na nova versão; não atualizar a compatibilidade.
- `count>1`: fingerprint ambíguo; refinar filtros antes de qualquer patch.
