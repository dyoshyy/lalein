import sys
import types

import numpy as np

from lalein.voice import stt


def test_make_transcriber_picks_backend(monkeypatch):
    class FakeLinux:
        pass

    class FakeMac:
        pass

    monkeypatch.setattr(stt, "Transcriber", FakeLinux)
    monkeypatch.setattr(stt, "MlxTranscriber", FakeMac)
    assert isinstance(stt.make_transcriber("mac"), FakeMac)
    assert isinstance(stt.make_transcriber("linux"), FakeLinux)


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

def test_make_transcriber_on_windows_goes_through_the_device_choice(monkeypatch):
    monkeypatch.setattr(stt, "windows_transcriber", lambda: "win")
    assert stt.make_transcriber("windows") == "win"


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

    def __init__(self, device, compute_type, fail=False):
        self.device, self.compute_type, self.fail = device, compute_type, fail
        FakeWhisper.made.append((device, compute_type))

    def transcribe(self, audio):
        assert audio.dtype == np.float32 and len(audio) == 16000
        if self.fail:
            raise RuntimeError("Library cublas64_12.dll is not found or cannot be loaded")
        return ""


def test_windows_uses_cuda_when_it_runs(monkeypatch):
    FakeWhisper.made = []
    t = stt.windows_transcriber(FakeWhisper, cuda_device_count=lambda: 1)
    assert (t.device, t.compute_type) == ("cuda", "float16")
    assert FakeWhisper.made == [("cuda", "float16")]


def test_windows_falls_back_to_the_cpu(caplog):
    caplog.set_level("INFO", logger="lalein.voice.stt")
    FakeWhisper.made = []
    t = stt.windows_transcriber(FakeWhisper, cuda_device_count=lambda: 0)
    assert (t.device, t.compute_type) == ("cpu", "int8") and FakeWhisper.made == [("cpu", "int8")]
    assert "no CUDA device" in caplog.text

    FakeWhisper.made = []

    def broken_cuda(device, compute_type):
        return FakeWhisper(device, compute_type, fail=device == "cuda")

    t = stt.windows_transcriber(broken_cuda, cuda_device_count=lambda: 1)
    assert (t.device, t.compute_type) == ("cpu", "int8")
    assert FakeWhisper.made == [("cuda", "float16"), ("cpu", "int8")]
    assert "cublas64_12.dll" in caplog.text

    def no_driver():
        raise RuntimeError("CUDA driver version is insufficient")

    t = stt.windows_transcriber(FakeWhisper, cuda_device_count=no_driver)
    assert t.device == "cpu"


def test_linux_keeps_cuda_without_asking(monkeypatch):
    made = []
    monkeypatch.setattr(stt, "Transcriber", lambda **kw: made.append(kw) or "t")
    monkeypatch.setattr(stt, "windows_transcriber", lambda: 1 / 0)
    assert stt.make_transcriber("linux") == "t" and made == [{}]  # Transcriber's cuda/float16


# ---- sherpa-onnx backends (optional extra) ----

class FakeSherpa:
    def __init__(self, backend):
        FakeSherpa.made.append(backend)

    made: list = []


def test_make_transcriber_defaults_to_whisper_and_picks_sherpa(monkeypatch):
    FakeSherpa.made = []
    monkeypatch.setattr(stt, "Transcriber", lambda **kw: "whisper")
    monkeypatch.setattr(stt, "SherpaTranscriber", FakeSherpa)
    assert stt.make_transcriber("linux") == "whisper"
    assert stt.make_transcriber("linux", backend="whisper") == "whisper"
    assert isinstance(stt.make_transcriber("linux", backend="reazonspeech"), FakeSherpa)
    assert FakeSherpa.made == ["reazonspeech"]


def test_missing_sherpa_extra_falls_back_to_whisper(monkeypatch, caplog):
    def not_installed(backend):
        raise ImportError("No module named 'sherpa_onnx'")

    monkeypatch.setattr(stt, "Transcriber", lambda **kw: "whisper")
    monkeypatch.setattr(stt, "SherpaTranscriber", not_installed)
    assert stt.make_transcriber("linux", backend="sensevoice") == "whisper"
    assert "lalein[sherpa]" in caplog.text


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

    monkeypatch.setattr(stt, "Transcriber", lambda **kw: "whisper")
    monkeypatch.setattr(stt, "SherpaTranscriber", offline)
    assert stt.make_transcriber("linux", backend="reazonspeech") == "whisper"
    assert "cannot reach huggingface.co" in caplog.text
