---
description: Valida as âncoras de um APK/XAPK para a chave de app informada
---

Na raiz do repositório, execute:

```powershell
python scripts/verify_targets.py --app $1 $2
```

Reporte a saída completa, o código de saída e qualquer divergência de `count=1` ou detecção de PairIP/ABI.
