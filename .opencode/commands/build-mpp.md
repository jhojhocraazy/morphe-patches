---
description: Compila o bundle .mpp e valida classes.dex e META-INF/morphe/patch-classes
---

Na raiz do repositório, rode:

```powershell
.\gradlew.bat clean buildAndroid --console=plain
```

Depois valide o `.mpp` gerado em `patches/build/libs/`:

```powershell
python -c "import glob, sys, zipfile; p = sorted(glob.glob('patches/build/libs/*.mpp'))[-1]; z = zipfile.ZipFile(p); names = set(z.namelist()); missing = [n for n in ('classes.dex', 'META-INF/morphe/patch-classes') if n not in names]; print(p); print('\n'.join(sorted(names))); sys.exit(1 if missing else 0)"
```

Reporte o caminho do `.mpp`, o resultado do build e se `classes.dex` e `META-INF/morphe/patch-classes` estão presentes. Não faça commit nem push.
