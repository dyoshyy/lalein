# 統合レポート: lalein-A (STT フィルタ) + lalein-B (sherpa バックエンド)

## 統合

- ブランチ `dyoshyy/lalein-integ`。`ba5bf7a` から `dyoshyy/lalein-A`、続けて `dyoshyy/lalein-B` を `--no-ff` でマージした。
- コンフリクトは `core/config.py`、`tests/core/test_config.py`、`tests/voice/test_stt_backend.py` の3つ。どれも両方の追加を残して解決した。`stt.py` と `daemon.py` は自動マージで済んだ。
- `SherpaTranscriber` に `transcribe_detailed` を追加した。sherpa-onnx は信頼度を返さないので、指標3つはすべて `None`。`transcribe` はその `.text` を返す。
- フィルタは `None` の指標を見ないので、指標系チェック（no_speech、low_confidence、repetition）は素通りになる。定型句、有声時間（too_quiet、too_short）、エコー判定は指標なしでも効く。
- 追加テスト（`tests/voice/test_stt_backend.py`）は2件。`transcribe_detailed` が指標なしの `Transcription` を返すこと。`filtered_transcribe` 経由で、定型句は `phrase`、無音は `too_quiet`、読み上げ中の同じ文は `echo` で落ち、普通の発話は残ること。
- `uv run pytest`: 1610 passed, 7 skipped, 9 deselected。
- 既定 config（ファイルなし）は `stt_backend = "whisper"`、`[stt_filter]` は下の既定値で読めた。

## 設定項目と既定値

トップレベル:

| キー | 既定値 | 備考 |
|---|---|---|
| `stt_backend` | `"whisper"` | `"whisper"` / `"reazonspeech"` / `"sensevoice"`。不正値は警告して `"whisper"`。sherpa 系は `lalein[sherpa]` が要り、入っていない・ロードに失敗したときは Whisper に戻る |

`[stt_filter]` テーブル（型の違う値は警告して既定値に戻る。未知のキーは無視）:

| キー | 既定値 |
|---|---|
| `enabled` | `true` |
| `phrase_max_chars` | `24` |
| `extra_phrases` | `[]` |
| `strict_phrases` | `false` |
| `weak_no_speech_prob` | `0.5` |
| `weak_avg_logprob` | `-0.8` |
| `no_speech_prob_max` | `0.85` |
| `avg_logprob_min` | `-1.5` |
| `compression_ratio_max` | `2.4` |
| `frame_rms_min` | `0.005` |
| `min_voiced_s` | `0.15` |
| `echo_guard` | `true` |
| `echo_tail_s` | `1.5` |
| `echo_similarity` | `0.6` |
| `echo_avg_logprob_min` | `-1.0` |
| `echo_min_overlap` | `0.5` |

## オーナー向け手順の事実確認

読み取りのみ。`uv tool install` などは実行していない。デーモンも再起動していない。コマンドは `install.sh` の実際の呼び出し（`uv tool install --force --python 3.12 "<name> @ <url>"`）を基にしていて、動作は未実行の確認なしの推定を含む。

**config.toml の場所**（`src/lalein/core/platform.py` の `config_dir`）:

- Linux: `~/.config/lalein/config.toml`
- macOS: `~/Library/Application Support/lalein/config.toml`（`_mac_support` の実装による）
- Windows: `%APPDATA%\lalein\config.toml`
- 0.5 より前の `zundamon-jarvis` ディレクトリしか無い場合は、そちらが使われる。

**このブランチのローカルを入れる**（sherpa extra 付き）:

```sh
uv tool install --force --python 3.12 "lalein[sherpa] @ file:///home/yosh/orca/workspaces/lalein-fix/lalein-integ"
```

- extra なしなら `lalein @ file://...`、または `uv tool install --force --python 3.12 /path/to/worktree`。
- `uv tool install` は既存を `--force` で入れ直す。extra は入れ直すたびに指定が要る。付けずに入れ直すと sherpa-onnx は外れる。
- 入れた後に反映するにはデーモンの再起動が要る（今回は実施していない）。

**元に戻す**（リリース版 v0.6.2、`install.sh` の `source_of` と同じ形式）:

```sh
uv tool install --force --python 3.12 "lalein @ https://github.com/dyoshyy/lalein/archive/refs/tags/v0.6.2.zip"
```

- 同じ結果は `install.sh` の再実行でも得られる（`ZJ_VERSION=v0.6.2` で版を固定できる）。
- 完全に外すなら `uv tool uninstall lalein`。
- ローカル版を入れる前に、`lalein --version` と `uv tool list` で今の版を控えておくと戻しやすい。
- `config.toml` の `stt_backend` を消す（または `"whisper"`）と、入れ直さなくても Whisper に戻る。
