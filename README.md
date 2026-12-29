# jhojhocraazy patches

Monorepo de patches Morphe (`software.morphe.patches` 2.3.1, Morphe Patcher 2.9.0) para Android `arm64-v8a`.

## Como adicionar no Morphe Manager

[![Última release](https://img.shields.io/github/v/release/jhojhocraazy/morphe-patches?label=release)](https://github.com/jhojhocraazy/morphe-patches/releases/latest)

1. Abra o **Morphe Manager** e toque em **Sources** na barra inferior.
2. Toque em **+** e selecione a aba **Remote**.
3. Cole a URL do repositório:

   ```text
   https://github.com/jhojhocraazy/morphe-patches
   ```

4. Aguarde a validação da URL e toque em **Add**.
5. A fonte remota é mantida atualizada automaticamente pelo Morphe Manager; use o botão **Update** no cartão da fonte para buscar a versão mais recente na hora.

## Apps suportados

A fonte de verdade de pacotes, versões, ABI e política de atualização é [`apps.json`](apps.json). Apps atuais:

- **Adobe Scan** (`adobescan`) — `com.adobe.scan.android`
- **Chord AI** (`chordai`) — `com.chordai`
- **Lyfta** (`lyfta`) — `com.lyfta`
- **Sticker.ly** (`stickerly`) — `com.snowcorp.stickerly.android`
- **Windy.com** (`windy`) — `com.windyty.android`

### Trava do Lyfta

O Lyfta está travado na **1.614** (`autoUpdate: false` em `apps.json`). Versões `>= 1.628` introduzem PairIP nativo (`libpairipcore.so` / `VMRunner`), que não deve receber bypass estático.

## Uso local

Requisitos: JDK 17. No Windows PowerShell, use `.\gradlew.bat` no lugar de `./gradlew`.

```powershell
./gradlew buildAndroid
```

O bundle é gerado em `patches/build/libs/patches-<versão>.mpp`.

Para gerar o `patches-list.json` na raiz:

```powershell
./gradlew generatePatchesList
```

### Verificação de alvos

Requisitos: Python 3.10+ com `androguard`. Use as chaves de `apps.json`:

```powershell
python scripts/verify_targets.py --app <chave> <caminho.apk|.xapk|.apkm>
python scripts/verify_targets.py --app <chave> --json <caminho>
```

Códigos de saída: `0` OK, `1` falha de fingerprint/âncora, `2` PairIP nativo/VMRunner detectado, `3` erro de ABI ou artefato.
