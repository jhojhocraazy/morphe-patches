<div align="center">

# 🧩 jhojhocraazy patches

[![Última release](https://img.shields.io/github/v/release/jhojhocraazy/morphe-patches?style=for-the-badge&label=release)](https://github.com/jhojhocraazy/morphe-patches/releases/latest)
[![Morphe Patcher](https://img.shields.io/badge/Morphe%20Patcher-2.9.0-1E5AA8?style=for-the-badge)](https://github.com/MorpheApp/morphe-patcher)
[![Patches plugin](https://img.shields.io/badge/software.morphe.patches-2.3.1-00AFAE?style=for-the-badge)](https://github.com/MorpheApp/morphe-patches)
[![Licença](https://img.shields.io/badge/Licen%C3%A7a-GPLv3-blue?style=for-the-badge)](https://www.gnu.org/licenses/gpl-3.0.html)

</div>

## ❓ Sobre

Monorepo de patches [Morphe](https://morphe.software) (`software.morphe.patches` 2.3.1, Morphe Patcher 2.9.0) para Android `arm64-v8a`, mantido por [jhojhocraazy](https://github.com/jhojhocraazy).

O layout, a nomenclatura dos patches e o fluxo de release/changelog seguem como referência permanente o repositório oficial [MorpheApp/morphe-patches](https://github.com/MorpheApp/morphe-patches).

## 📲 Como adicionar no Morphe Manager

1. Abra o **Morphe Manager** e toque em **Sources** na barra inferior.
2. Toque em **+** e selecione a aba **Remote**.
3. Cole a URL do repositório:

   ```text
   https://github.com/jhojhocraazy/morphe-patches
   ```

4. Aguarde a validação da URL e toque em **Add**.
5. A fonte remota é mantida atualizada automaticamente pelo Morphe Manager; use o botão **Update** no cartão da fonte para buscar a versão mais recente na hora.

## 📱 Apps suportados

A fonte de verdade de pacotes, versões, ABI e política de atualização é [`apps.json`](apps.json).

| App | Chave | Pacote Android | Versão atual | Atualização automática |
|---|---|---|---|---|
| Adobe Scan | `adobescan` | `com.adobe.scan.android` | 26.12.14 | Sim |
| Chord AI | `chordai` | `com.chordai` | 3.0.3 | Sim |
| Lyfta | `lyfta` | `com.lyfta` | 1.614 | Não (travado) |
| Sticker.ly | `stickerly` | `com.snowcorp.stickerly.android` | 3.44.0 | Sim |
| Windy.com | `windy` | `com.windyty.android` | 51.5.0 | Sim |

> **🔒 Trava do Lyfta:** o Lyfta está travado na **1.614** (`autoUpdate: false` em `apps.json`). Versões `>= 1.628` introduzem PairIP nativo (`libpairipcore.so` / `VMRunner`), que não deve receber bypass estático.

## 🩹 Patches

<!-- PATCHES_START -->
> **[v1.1.2](https://github.com/jhojhocraazy/morphe-patches/releases/tag/v1.1.2)**&nbsp;&nbsp;•&nbsp;&nbsp;`main`&nbsp;&nbsp;•&nbsp;&nbsp;7 patches no total
<details open>
<summary>📦 Adobe Scan&nbsp;&nbsp;•&nbsp;&nbsp;1 patch</summary>
<br>

**🎯 Versões suportadas:**

| 26.12.14 |
| :---: |

| 💊&nbsp;Patch | 📜&nbsp;Descrição | ⚙️&nbsp;Opções |
|----------|----------------|-----------|
| [Unlock premium features](#unlock-premium-features) | Unlocks Adobe Scan premium features, including OCR, Acrobat Pro, Studio Lite and PDF Pack, by treating subscription checks as active. |  |

</details>

<details open>
<summary>📦 Chord AI&nbsp;&nbsp;•&nbsp;&nbsp;1 patch</summary>
<br>

**🎯 Versões suportadas:**

| 3.0.4 |
| :---: |

| 💊&nbsp;Patch | 📜&nbsp;Descrição | ⚙️&nbsp;Opções |
|----------|----------------|-----------|
| [Unlock premium features](#unlock-premium-features) | Unlocks Chord AI premium features by treating the app's billing status as active. |  |

</details>

<details open>
<summary>📦 Lyfta&nbsp;&nbsp;•&nbsp;&nbsp;3 patches</summary>
<br>

**🎯 Versões suportadas:**

| 1.614 |
| :---: |

| 💊&nbsp;Patch | 📜&nbsp;Descrição | ⚙️&nbsp;Opções |
|----------|----------------|-----------|
| [Bypass license verification](#bypass-license-verification) | Bypasses Google Play license verification (PairIP) so the patched app starts without license errors, paywalls or forced exits. |  |
| [Open patched YouTube Music](#open-patched-youtube-music) | Opens the patched YouTube Music app from the workout music button instead of the stock YouTube Music package. Supports Morphe, ReVanced, Anddea and Clone by default; custom packages may require a <queries> entry on Android 11+. | • YouTube Music package |
| [Unlock premium features](#unlock-premium-features) | Unlocks Lyfta premium features by setting the client subscription tier to premium. |  |

</details>

<details open>
<summary>📦 Sticker.ly&nbsp;&nbsp;•&nbsp;&nbsp;1 patch</summary>
<br>

**🎯 Versões suportadas:**

| 3.44.0 |
| :---: |

| 💊&nbsp;Patch | 📜&nbsp;Descrição | ⚙️&nbsp;Opções |
|----------|----------------|-----------|
| [Unlock premium features](#unlock-premium-features) | Unlocks Sticker.ly Plus subscription features without an active subscription. If you use Facebook login, uninstall the Facebook app first. |  |

</details>

<details open>
<summary>📦 Windy.com&nbsp;&nbsp;•&nbsp;&nbsp;1 patch</summary>
<br>

**🎯 Versões suportadas:**

| 51.5.0 |
| :---: |

| 💊&nbsp;Patch | 📜&nbsp;Descrição | ⚙️&nbsp;Opções |
|----------|----------------|-----------|
| [Unlock premium features](#unlock-premium-features) | Unlocks Windy Premium features by keeping the subscription state active in the app's mobile bundle. |  |

</details>

<!-- PATCHES_END -->

## 🧑‍💻 Desenvolvimento local

Requisitos: JDK 17. No Windows PowerShell, use `.\gradlew.bat` no lugar de `./gradlew`.

```powershell
./gradlew buildAndroid
```

O bundle é gerado em `patches/build/libs/patches-<versão>.mpp`.

Para regenerar o `patches-list.json` na raiz:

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

### Release e changelog

- As releases são criadas por tags `v*.*.*` (ex.: `git tag -a v1.0.2 -m "Release v1.0.2"`), e a versão em `gradle.properties` deve ser igual à da tag.
- Use mensagens de commit no padrão Conventional Commits (`feat:`, `fix:`, `perf:`, `bump:` ou `build(Needs bump):`) para que as notas da release e o `CHANGELOG.md` sejam agrupados por tipo.
- O workflow [`release.yml`](.github/workflows/release.yml) gera as notas estruturadas, atualiza `CHANGELOG.md`, `patches-bundle.json`, `patches-list.json` e a seção de patches deste README, e publica a release com o `.mpp`.
