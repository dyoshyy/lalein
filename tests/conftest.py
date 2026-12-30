import pytest

from lalein.core import i18n, platform

_language = i18n.language


@pytest.fixture(autouse=True)
def _display_language_ja(monkeypatch):
    """The display language is Japanese in tests unless a test passes ``lang`` (or a config
    path to ``i18n.language``): neither the developer's OS nor their config.toml decides it."""
    monkeypatch.setattr(i18n, "language", lambda config_path=None: _language(config_path) if config_path else "ja")


@pytest.fixture(autouse=True)
def _an_nvidia_gpu(monkeypatch):
    """Tests see an NVIDIA GPU (the Linux build before the CPU one) unless they say otherwise:
    the developer's own GPU, or ``nvidia-smi``, decides nothing."""
    monkeypatch.setattr(platform, "has_nvidia_gpu", lambda run=None: True)
