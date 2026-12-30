import sys
import types

import numpy as np

from lalein.voice import stt

REAL_FETCH_MISSING_MODEL = stt.fetch_missing_model  # before the autouse fixture replaces it


def test_make_transcriber_picks_backend(monkeypatch):
    class FakeLinux:
        pass

    class FakeMac:
        pass

    monkeypatch.setattr(stt, "device_transcriber", FakeLinux)
    monkeypatch.setattr(stt, "MlxTranscriber", FakeMac)
    assert isinstance(stt.make_transcriber("mac", backend="whisper"), FakeMac)
    assert isinstance(stt.make_transcriber("linux", backend="whisper"), FakeLinux)


def test_mlx_transcriber_calls_mlx_with_japanese(monkeypatch):
    calls = []

    def fake_transcribe(audio, **kw):
        calls.append((audio, kw))
        return {"text": " こんにちは "}

    monkeypatch.setitem(sys.modules, "mlx_whisper", types.SimpleNamespace(transcribe=fake_transcribe))
    t = stt.MlxTranscriber()
    out = t.transcribe(np.zeros(1600, np.float64))
    assert out == "こんにちは"
    audio, kw = calls[-1]
    assert audio.dtype == np.float32
    assert kw["language"] == "ja"
    assert kw["condition_on_previous_text"] is False
    assert kw["path_or_hf_repo"] == "mlx-community/whisper-large-v3-turbo"


# ---- Windows: cuBLAS/cuDNN DLL directories, CUDA or the CPU ----

def test_make_transcriber_on_linux_and_windows_goes_through_the_device_choice(monkeypatch):
    monkeypatch.setattr(stt, "device_transcriber", lambda: "chosen")
    assert stt.make_transcriber("windows", backend="whisper") == "chosen"
    assert stt.make_transcriber("linux", backend="whisper") == "chosen"


def _site(tmp_path, *pkgs):
    for pkg in pkgs:
        (tmp_path / "nvidia" / pkg / "bin").mkdir(parents=True)
    return str(tmp_path)


def test_cuda_dll_dirs_go_on_the_dll_path_and_in_front_of_path(tmp_path, monkeypatch):
    monkeypatch.setattr(stt, "_DLL_DIRS", [])
    site = _site(tmp_path, "cublas", "cudnn")
    (tmp_path / "nvidia" / "cuda_nvrtc" / "bin").mkdir(parents=True)  # not ours to add
    added = []
    env = {"PATH": "/windows/system32"}
    dirs = stt.add_cuda_dll_dirs(site, add_dll_directory=lambda d: added.append(d) or d, environ=env)
    want = [str(tmp_path / "nvidia" / "cublas" / "bin"), str(tmp_path / "nvidia" / "cudnn" / "bin")]
    assert dirs == want and added == want and stt._DLL_DIRS == want  # handles kept open
    assert env["PATH"].split(stt.os.pathsep) == want + ["/windows/system32"]
    stt.add_cuda_dll_dirs(site, add_dll_directory=lambda d: d, environ=env)
    assert env["PATH"].split(stt.os.pathsep) == want + ["/windows/system32"]  # not twice


def test_cuda_dll_dirs_without_the_nvidia_wheels_change_nothing(tmp_path):
    env = {"PATH": "x"}
    assert stt.add_cuda_dll_dirs(str(tmp_path), add_dll_directory=lambda d: 1 / 0, environ=env) == []
    assert env == {"PATH": "x"}
    only = _site(tmp_path, "cudnn")

    def refuses(d):
        raise OSError("not a directory")

    env = {}
    assert stt.add_cuda_dll_dirs(only, add_dll_directory=refuses, environ=env) == [
        str(tmp_path / "nvidia" / "cudnn" / "bin")]
    assert env["PATH"] == str(tmp_path / "nvidia" / "cudnn" / "bin")  # PATH still helps


class FakeWhisper:
    made: list = []

    def __init__(self, device, compute_type, fail=False, cpu_threads=0):
        self.device, self.compute_type, self.fail = device, compute_type, fail
        self.cpu_threads = cpu_threads
        FakeWhisper.made.append((device, compute_type))

    def transcribe(self, audio):
        assert audio.dtype == np.float32 and len(audio) == 16000
        if self.fail:
            raise RuntimeError("Library cublas64_12.dll is not found or cannot be loaded")
        return ""


def test_uses_cuda_when_it_runs(monkeypatch):
    FakeWhisper.made = []
    t = stt.device_transcriber(FakeWhisper, cuda_device_count=lambda: 1)
    assert (t.device, t.compute_type) == ("cuda", "float16")
    assert FakeWhisper.made == [("cuda", "float16")]


def test_falls_back_to_the_cpu(caplog):
    caplog.set_level("INFO", logger="lalein.voice.stt")
    FakeWhisper.made = []
    t = stt.device_transcriber(FakeWhisper, cuda_device_count=lambda: 0)
    assert (t.device, t.compute_type) == ("cpu", "int8") and FakeWhisper.made == [("cpu", "int8")]
    assert "no CUDA device" in caplog.text

    FakeWhisper.made = []

    def broken_cuda(device, compute_type, cpu_threads=0):
        return FakeWhisper(device, compute_type, fail=device == "cuda", cpu_threads=cpu_threads)

    t = stt.device_transcriber(broken_cuda, cuda_device_count=lambda: 1)
    assert (t.device, t.compute_type) == ("cpu", "int8")
    assert FakeWhisper.made == [("cuda", "float16"), ("cpu", "int8")]
    assert "cublas64_12.dll" in caplog.text

    def no_driver():
        raise RuntimeError("CUDA driver version is insufficient")

    t = stt.device_transcriber(FakeWhisper, cuda_device_count=no_driver)
    assert t.device == "cpu"


def test_the_cpu_gets_a_thread_per_physical_core_within_4_to_8():
    assert stt.cpu_threads(lambda: 16) == 8
    assert stt.cpu_threads(lambda: 12) == 6
    assert stt.cpu_threads(lambda: 64) == 8
    assert stt.cpu_threads(lambda: 4) == 4
    assert stt.cpu_threads(lambda: None) == 4
    FakeWhisper.made = []
    t = stt.device_transcriber(FakeWhisper, cuda_device_count=lambda: 0)
    assert t.cpu_threads == stt.cpu_threads()


def test_faster_whisper_transcriber_returns_segment_metrics(monkeypatch):
    import types as t

    segs = [t.SimpleNamespace(text=" こんにちは", no_speech_prob=0.1, avg_logprob=-0.3, compression_ratio=1.1)]
    model = t.SimpleNamespace(transcribe=lambda audio, **kw: (iter(segs), None))
    tr = stt.Transcriber.__new__(stt.Transcriber)
    tr._model = model
    d = tr.transcribe_detailed(np.zeros(1600, np.float32))
    assert (d.text, d.no_speech_prob, d.avg_logprob, d.compression_ratio) == ("こんにちは", 0.1, -0.3, 1.1)
    assert tr.transcribe(np.zeros(1600, np.float32)) == "こんにちは"


def test_mlx_transcriber_returns_segment_metrics(monkeypatch):
    result = {"text": " こんにちは ", "segments": [
        {"text": "こんにちは", "no_speech_prob": 0.2, "avg_logprob": -0.5, "compression_ratio": 1.3}]}
    monkeypatch.setitem(sys.modules, "mlx_whisper",
                        types.SimpleNamespace(transcribe=lambda audio, **kw: result))
    d = stt.MlxTranscriber().transcribe_detailed(np.zeros(1600, np.float32))
    assert (d.text, d.no_speech_prob, d.avg_logprob, d.compression_ratio) == ("こんにちは", 0.2, -0.5, 1.3)

# ---- sherpa-onnx backends (optional extra) ----

class FakeSherpa:
    def __init__(self, backend):
        FakeSherpa.made.append(backend)

    made: list = []


def test_make_transcriber_defaults_to_sensevoice_and_still_picks_whisper(monkeypatch):
    FakeSherpa.made = []
    monkeypatch.setattr(stt, "device_transcriber", lambda: "whisper")
    monkeypatch.setattr(stt, "SherpaTranscriber", FakeSherpa)
    assert isinstance(stt.make_transcriber("linux"), FakeSherpa)
    assert FakeSherpa.made == ["sensevoice"]
    FakeSherpa.made = []
    assert stt.make_transcriber("linux", backend="whisper") == "whisper"
    assert isinstance(stt.make_transcriber("linux", backend="reazonspeech"), FakeSherpa)
    assert FakeSherpa.made == ["reazonspeech"]


def test_missing_sherpa_onnx_falls_back_to_whisper(monkeypatch, caplog):
    def not_installed(backend):
        raise ImportError("No module named 'sherpa_onnx'")

    monkeypatch.setattr(stt, "device_transcriber", lambda: "whisper")
    monkeypatch.setattr(stt, "SherpaTranscriber", not_installed)
    assert stt.make_transcriber("linux", backend="sensevoice") == "whisper"
    assert "needs sherpa-onnx" in caplog.text


def test_sherpa_transcriber_pads_k2_and_returns_the_text(monkeypatch):
    seen = {}

    class Stream:
        def accept_waveform(self, rate, audio):
            seen["rate"], seen["audio"] = rate, audio

        result = types.SimpleNamespace(text=" はい ")

    class Rec:
        def create_stream(self):
            return Stream()

        def decode_stream(self, stream):
            pass

    rec = types.SimpleNamespace(OfflineRecognizer=types.SimpleNamespace(
        from_transducer=lambda **kw: Rec(), from_sense_voice=lambda **kw: Rec()))
    monkeypatch.setitem(sys.modules, "sherpa_onnx", rec)
    monkeypatch.setattr("huggingface_hub.hf_hub_download", lambda repo, f: f"/cache/{f}")
    k2 = stt.SherpaTranscriber("reazonspeech")
    assert k2.transcribe(np.ones(1600, np.float64)) == "はい"
    assert seen["rate"] == 16000 and seen["audio"].dtype == np.float32
    assert len(seen["audio"]) == 1600 + 2 * 8000
    sv = stt.SherpaTranscriber("sensevoice")
    sv.transcribe(np.ones(1600, np.float32))
    assert len(seen["audio"]) == 1600


def test_sherpa_failure_other_than_import_falls_back_to_whisper(monkeypatch, caplog):
    def offline(backend):
        raise OSError("cannot reach huggingface.co")

    monkeypatch.setattr(stt, "device_transcriber", lambda: "whisper")
    monkeypatch.setattr(stt, "SherpaTranscriber", offline)
    assert stt.make_transcriber("linux", backend="reazonspeech") == "whisper"
    assert "cannot reach huggingface.co" in caplog.text


def _sherpa_with(texts):
    seq = iter(texts)

    class Rec:
        def create_stream(self):
            return types.SimpleNamespace(accept_waveform=lambda rate, audio: None,
                                         result=types.SimpleNamespace(text=next(seq)))

        def decode_stream(self, stream):
            pass

    tr = stt.SherpaTranscriber.__new__(stt.SherpaTranscriber)
    tr._rec, tr._pad = Rec(), np.zeros(0, np.float32)
    return tr


def test_sherpa_transcribe_detailed_has_no_metrics():
    d = _sherpa_with([" はい "]).transcribe_detailed(np.ones(1600, np.float32))
    assert d == stt.Transcription("はい")
    assert d.no_speech_prob is d.avg_logprob is d.compression_ratio is None


def test_filter_works_on_sherpa_output_without_metrics():
    from lalein.core.config import SttFilterConfig
    from lalein.voice.stt_filter import SpeechTracker, SttFilter, filtered_transcribe

    tr = _sherpa_with(["ありがとうございました", "今日の天気を教えて", "今日の天気を教えて", "今日の天気を教えて"])
    tracker = SpeechTracker()
    drops: list[str] = []
    run = filtered_transcribe(tr, SttFilter(SttFilterConfig(), tracker), drops.append)
    voiced = np.full(16000, 0.1, np.float32)
    assert run(voiced) == "" and drops == ["phrase"]  # stock phrase, no metrics needed
    assert run(np.zeros(16000, np.float32)) == "" and drops[-1] == "too_quiet"
    assert run(voiced) == "今日の天気を教えて"  # no metrics and not speaking: kept
    tracker.started("今日の天気を教えてあげます")
    assert run(voiced) == "" and drops[-1] == "echo"


def test_a_cached_model_is_not_fetched():
    ran = []
    assert REAL_FETCH_MISSING_MODEL("sensevoice", run=lambda *a, **k: ran.append(a), cached=lambda b: True)
    assert ran == []


def test_a_missing_model_is_fetched_in_a_child_without_offline_mode(monkeypatch):
    import subprocess
    import types

    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    seen = {}
    state = {"cached": False}

    def run(argv, **kw):
        seen["argv"], seen["env"] = argv, kw["env"]
        state["cached"] = True
        return types.SimpleNamespace(returncode=0, stderr="")

    assert REAL_FETCH_MISSING_MODEL("sensevoice", run=run, cached=lambda b: state["cached"])
    assert "HF_HUB_OFFLINE" not in seen["env"]
    assert "backend='sensevoice'" in seen["argv"][-1]

    def fails(argv, **kw):
        return types.SimpleNamespace(returncode=1, stderr="ConnectionError: huggingface.co")

    assert not REAL_FETCH_MISSING_MODEL("sensevoice", run=fails, cached=lambda b: False)

    def hangs(argv, **kw):
        raise subprocess.TimeoutExpired(argv, 900)

    assert not REAL_FETCH_MISSING_MODEL("sensevoice", run=hangs, cached=lambda b: False)


def test_no_model_and_no_network_falls_back_to_whisper(monkeypatch, caplog):
    monkeypatch.setattr(stt, "fetch_missing_model", lambda backend: False)
    monkeypatch.setattr(stt, "SherpaTranscriber", lambda b: 1 / 0)
    monkeypatch.setattr(stt, "device_transcriber", lambda: "whisper")
    assert stt.make_transcriber("linux") == "whisper"
    assert "not downloaded" in caplog.text
