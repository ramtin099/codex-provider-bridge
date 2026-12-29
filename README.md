# Codex Provider Bridge

## [⬇ ⁧دانلود مستقیم برنامه برای ویندوز ۶۴ بیتی⁩](https://github.com/ramtin099/codex-provider-bridge/releases/latest/download/AbanCodex.exe)

⁧فایل `AbanCodex.exe` را باز کنید، کلید شخصی آبان را وارد کنید و روی `Test and install` بزنید. نیازی به حساب GitHub، نصب Python یا اجرای دستور نیست.⁩

**[Download the Windows x64 installer (.exe)](https://github.com/ramtin099/codex-provider-bridge/releases/latest/download/AbanCodex.exe)**

[راهنمای فارسی](README.fa.md) · [ZIP with guides](https://github.com/ramtin099/codex-provider-bridge/releases/latest/download/AbanCodex-Windows.zip) · [Checksums](https://github.com/ramtin099/codex-provider-bridge/releases/latest/download/SHA256SUMS.txt)

Use your own Aban subscription with Codex Desktop or CLI. This unofficial Windows app adds **Aban AI** alongside your existing provider. No separate Python installation or administrator privileges needed.

## v1.3.3

Uses a dedicated `code` argument for Codex Code Mode's JavaScript tool. When Codex supplies a regular command tool, the bridge can retry a malformed custom tool reply with that command tool available and the rejected tool omitted. Codex still handles execution and approvals.

## v1.3.2

Uses a dedicated `patch` argument for Codex's `apply_patch` and accepts a complete patch returned in a single string field. Unusable replies return a terminal Responses error so Codex can show the cause without starting another reconnect cycle.

## v1.3.1

Validates Aban tool calls before sending them to Codex. The bridge can retry an invalid or truncated reply once when tool selection is automatic. This may use additional quota. If the second reply fails validation, Codex receives an actionable error. The bridge logs the validation reason without logging tool arguments or keys.

## v1.3.0

Keeps progress text with tool calls. Short English or Persian promises without a call may trigger one extra API request using quota. This heuristic cannot guarantee completion. Rotating aban-local-v1/bridge.log records timestamps, random IDs, finish reasons, counts and error types only.

## v1.2.0

Codex tool groups and reasoning effort now reach Aban. **Test tools only** checks a synthetic tool call and result without running model code. Leave the key blank to use the saved key. Close Codex before upgrading and use **Test and install**. The previous binary is backed up as `.exe.bak`.

## v1.1.0

Close Codex and run **Test and install** again with your key and model to upgrade. Setup tests the model directly. Desktop starts the windowless bridge on the first Aban request and stops it when the default provider changes. Wait for active replies before switching. An explicit CLI selection via `codex -p aban` uses its own profile. Idle timeout is 10 minutes. No startup task or permanent service.

## Get started

1. Run Codex once. Save your work and close Codex. You need a user config at `%USERPROFILE%\.codex\config.toml` or in `CODEX_HOME`.
2. Run [AbanCodex.exe](https://github.com/ramtin099/codex-provider-bridge/releases/latest/download/AbanCodex.exe). Enter your own Aban key and a model ID allowed by your plan. Select **Test and install**. One short prompt uses your quota.
3. After **ABAN_OK**, reopen Codex. In builds with **Settings → Model Providers**, choose **Aban AI → Switch provider**. Restart if prompted and start a new chat. Choose **OpenAI** to switch back. Desktop and CLI may share the default provider.
4. For CLI versions supporting separate profile files, run `codex -p aban`. The entered model is used for testing and CLI. In Desktop, select a supported model separately.

## Privacy and compatibility

The bridge starts on demand on Windows loopback and translates Responses requests to Aban Chat Completions. Prompts, relevant code, images and tool results may go to **api.aban.ai**. Use only with authorized projects. Each user needs a key with Chat Completions access. Never share keys, credentials or backups in issues.

Windows DPAPI protects the key under your user account. Other software running as you may access it. The bridge buffers responses. Tool support is partial, including patching and MCP. A successful test checks text generation only. Desktop menus vary by version.

## Maintenance

- Run setup again to replace the key. To uninstall, switch to OpenAI, close Codex and choose **Remove Aban**. Backups remain next to the original config.
- The installer adds a provider block, `aban.config.toml` and `aban-local-v1\` under the Codex home. It refuses to overwrite an unrelated Aban profile.
- For HTTP 401/403 check the key and model access. For 429 check quota. For an existing profile conflict review your old setup before migrating.

## Build and test

Windows x64, Python 3.12 with Tk. From a fresh virtual environment:

```powershell
python -m pip install -r requirements-build.txt
python -m unittest -v
python -m PyInstaller --onefile --windowed --name AbanCodex setup.py
```

The executable is in `dist`. Console mode is required for Codex authentication. Push a version tag such as `v1.0.1` to build and publish via GitHub Actions.

## Optional PowerShell shortcut

Review [install.ps1](install.ps1) first. This command runs the current script from this repository. It downloads the latest unsigned executable, compares SHA-256 against the same release and opens setup. This checks file integrity but cannot establish publisher identity.

```powershell
irm https://raw.githubusercontent.com/ramtin099/codex-provider-bridge/main/install.ps1 | iex
```
