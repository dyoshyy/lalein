# Lalein

English | [日本語](#日本語)

> **Formerly zundamon-jarvis.** Lalein (λαλεῖν) is Greek for "to talk". An install from before
> the rename moves itself on its first start after the update: its settings, logs and the voice
> engine move to the new folders, and its login services are registered under the new name. The
> commands are `lalein` and `laleinctl` (the old names went in 0.6). An install of 0.4 or earlier
> on macOS or Windows can't update to 0.6 by itself: run the installer again.

A hands-free voice assistant for [Claude Code](https://claude.com/claude-code), voiced by VOICEVOX's Zundamon.
You talk, it transcribes locally, asks Claude Code, and answers out loud.

- **Runs on:** macOS 14+ on Apple Silicon (beta), Windows 10/11 x64 (beta), Linux x86_64 (an NVIDIA GPU is used
  if there is one; without it everything runs on the CPU, more slowly).
- **Needs:** [Claude Code](https://claude.com/claude-code), logged in (run `claude` once), and about 8 GB of free disk.
- **Language:** it listens and speaks in Japanese. The screens are in Japanese or English.
- **Headphones recommended:** through speakers, the mic would hear her, so you can't interrupt her.

## Install

### Before you install

The installer stops if the `claude` command isn't found. The Claude desktop app alone doesn't provide it,
so install the Claude Code CLI first:

- **Mac:** `curl -fsSL https://claude.ai/install.sh | bash`
- **Windows:** `irm https://claude.ai/install.ps1 | iex` (PowerShell)

If the CLI installer says `~/.local/bin` (Windows: `%USERPROFILE%\.local\bin`) is not on your PATH, add it and
reopen the terminal. Then run `claude` once and log in. `claude --version` should work before you go on.

**Mac and Linux**

```sh
curl -fsSL https://raw.githubusercontent.com/dyoshyy/lalein/main/install.sh | sh
```

On Linux you also need PipeWire and a systemd user session. With an NVIDIA GPU and its driver, speech recognition
and the voice run on it; without one they run on the CPU and replies come more slowly. The on-screen
character needs GTK4 and gtk4-layer-shell with their Python bindings (Arch: `python-gobject gtk4 gtk4-layer-shell`).

**Windows** (PowerShell, no admin rights needed)

```powershell
iex (irm https://raw.githubusercontent.com/dyoshyy/lalein/main/install.ps1)
```

The installer opens the setup window. It downloads the voice engine and the speech model, then walks you
through the login check, mic, voice, notes folder and model, and starts the background service. Running
the same line again is safe. To run setup again later, use `lalein setup` (`--cli` runs it in the terminal).

## Linux extras

Echo cancellation (`lalein audio install`, so you can use speakers) and the Hyprland bar module are optional; see [docs/reference.md](docs/reference.md). To work on Lalein itself, run it from a git clone (also there).

## Use

- **Mac:** the menu bar icon. **Windows:** the tray icon. Both offer Pause/Resume, Conversation, Settings and Show / hide the character.
- **The character** sits on screen and shows what she is doing. Drag it anywhere, onto another display too. Click it for the conversation; right-click it to change its look (six of them), pick a display or hide it. You can also start it with `laleinctl character`.
- **Any OS:**
  - `laleinctl toggle | status | watch | settings`
  - `lalein doctor` gives a diagnostic report with personal data removed.
- **Update:** `lalein update`. On Mac and Windows the menu also offers it when a new version is out.
- **Display language:** set it on the setup page or in Settings, or with `language = "ja" | "en"` in `config.toml`.
  If it isn't set, the OS language is used.

Before sending messages or mail, changing your calendar, deleting things, spending money, `sudo` or a force
push, she asks you out loud first. Anything other than a clear "yes" cancels.

## Privacy

- Speech-to-text runs locally. Your audio never leaves the machine.
- Claude only gets the text of what you said. It works the same as a normal Claude Code session in your `workdir`.
- The conversation log stays on your machine and is deleted after 14 days.

## Credits and license

- Voice: [VOICEVOX](https://voicevox.hiroshiba.jp/) and **Zundamon (ずんだもん)**. Follow the
  [VOICEVOX terms](https://voicevox.hiroshiba.jp/term/) and each character's own terms. Published audio needs a
  credit such as **「VOICEVOX:ずんだもん」**. VOICEVOX is not bundled; the installer downloads the official release.
- VAD: [Silero VAD](https://github.com/snakers4/silero-vad) (MIT). Speech-to-text: [SenseVoice](https://github.com/FunAudioLLM/SenseVoice)
  ([FunASR model license](https://github.com/modelscope/FunASR/blob/main/MODEL_LICENSE)) through
  [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) (Apache-2.0); optionally ReazonSpeech or Whisper (`stt_backend`).
- [MIT](LICENSE) © 2026 dyoshyy. The license covers this code only, not VOICEVOX, its voices or the character.

Settings, file locations, the Windows service and troubleshooting are in [docs/reference.md](docs/reference.md).

---

# 日本語

> **旧名は zundamon-jarvis です。** Lalein（ラレイン、λαλεῖν）はギリシャ語で「話す」という意味です。
> 改名前に入れた環境は、更新後の最初の起動で自動的に引っ越します。設定、ログ、音声エンジンは新しいフォルダへ移り、
> ログイン時の自動起動も新しい名前で登録し直されます。コマンドは `lalein` と `laleinctl` です（旧名のコマンドは 0.6 でなくなりました）。
> macOS と Windows で 0.4 以前を使っている場合、0.6 へは自動で更新できないので、インストーラーをもう一度実行してください。

[Claude Code](https://claude.com/claude-code) を声で使える、VOICEVOX ずんだもんの音声アシスタントです。
話しかけると、手元で文字にして Claude Code に聞き、声で答えます。

- **対応環境:** macOS 14 以降の Apple シリコン Mac（ベータ）、Windows 10 / 11 の x64（ベータ）、Linux x86_64（NVIDIA の GPU があれば使い、なければすべて CPU で動きます。CPU だと返事が遅くなります）。
- **必要なもの:** [Claude Code](https://claude.com/claude-code) にログイン済みであること（`claude` を一度起動）と、8 GB ほどの空き容量。
- **言語:** 聞き取りと話す声は日本語です。画面の表示は日本語と英語を選べます。
- **ヘッドホン推奨:** スピーカーだと声をマイクが拾うので、話している途中で割り込めません。

## インストール

### インストールの前に

`claude` コマンドが見つからないと、インストーラは止まります。Claude のデスクトップアプリだけでは `claude` コマンドは入らないので、
先に Claude Code の CLI を入れてください。

- **Mac:** `curl -fsSL https://claude.ai/install.sh | bash`
- **Windows:** `irm https://claude.ai/install.ps1 | iex`（PowerShell で実行）

CLI のインストーラが「`~/.local/bin`（Windows は `%USERPROFILE%\.local\bin`）が PATH に入っていない」と言ったら、PATH に足してからターミナルを開き直します。
そのあと `claude` を一度起動してログインします。`claude --version` が動けば準備完了です。

上の Install にあるコマンドを、Mac と Linux はターミナル、Windows は PowerShell で実行します。
Linux では、PipeWire と systemd のユーザーセッションも必要です。NVIDIA の GPU とドライバーがあれば文字起こしと声に使い、なければ CPU で動かします（返事は遅くなります）。画面のキャラクターには GTK4 と gtk4-layer-shell、その Python バインディングが要ります（Arch なら `python-gobject gtk4 gtk4-layer-shell`）。

すると設定画面が開き、次のことをこの順で行います。

1. 声のエンジンと文字起こしのモデルをダウンロードする
2. ログインを確認する
3. マイク、声、メモのフォルダ、モデルを選ぶ
4. 常駐を始める

何度実行しても大丈夫です。あとから設定し直すときは `lalein setup` を使います（`--cli` を付けるとターミナルで設定します）。

スピーカーで使うときは、Linux では `lalein audio install` でエコーキャンセルを入れられます。Lalein 自体を開発するときは git clone から動かします（docs/reference.md を参照）。

## 使い方

- **Mac:** メニューバーのアイコン。**Windows:** タスクトレイのアイコン。どちらも一時停止、会話の表示、設定、キャラクターの表示 / 非表示ができます。
- **キャラクター**が画面の上で今の様子を見せます。ドラッグで好きな場所へ動かせて、別のディスプレイにも移せます。クリックで会話を表示し、右クリックで見た目（6 種類）の変更、表示するディスプレイの選択、非表示ができます。`laleinctl character` でも起動できます。
- **どの OS でも:**
  - `laleinctl toggle | status | watch | settings`
  - `lalein doctor` は診断を出力します。個人情報は伏せてあります。
- **更新:** `lalein update`。Mac と Windows では、新しい版が出るとメニューにも出ます。
- **表示言語:** 設定画面か設定ウィンドウで選びます。`config.toml` の `language = "ja" | "en"` でも指定できます。
  指定しないときは OS の言語になります。

メッセージやメールの送信、カレンダーの変更、削除、お金のこと、`sudo`、force push の前には、声で確認します。
はっきり「はい」と答えたとき以外は中止します。

## プライバシー

- 文字起こしは手元で行います。音声は外に出ません。
- Claude に送られるのは、話した内容のテキストだけです。`workdir` で動く、普通の Claude Code と同じです。
- 会話ログは手元にだけ残り、14 日で消えます。

## クレジット

音声は [VOICEVOX](https://voicevox.hiroshiba.jp/) とずんだもんです。[利用規約](https://voicevox.hiroshiba.jp/term/)とキャラクターごとの規約に従ってください。
音声を公開するときは「VOICEVOX:ずんだもん」のように表記してください。ライセンスは [MIT](LICENSE) です。
文字起こしは [SenseVoice](https://github.com/FunAudioLLM/SenseVoice)（[FunASR のモデルライセンス](https://github.com/modelscope/FunASR/blob/main/MODEL_LICENSE)）を [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) で動かしています。`stt_backend` で ReazonSpeech や Whisper にも切り替えられます。

設定の一覧、ファイルの置き場所、Windows の常駐の仕組み、うまくいかないときの対処は [docs/reference.md](docs/reference.md) にあります。
