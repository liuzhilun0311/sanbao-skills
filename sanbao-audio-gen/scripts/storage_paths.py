"""Host-independent user paths; no files are created during discovery."""

import os
from pathlib import Path


def config_root():
    base = os.environ.get("APPDATA") if os.name == "nt" else os.environ.get("XDG_CONFIG_HOME")
    fallback = Path.home() / ("AppData/Roaming" if os.name == "nt" else ".config")
    return (Path(base).expanduser() if base else fallback) / "sanbao-audio-gen"


def data_root():
    override = os.environ.get("VOICE_BRIDGE_DATA")
    if override:
        return Path(override).expanduser().resolve()
    base = os.environ.get("LOCALAPPDATA") if os.name == "nt" else os.environ.get("XDG_DATA_HOME")
    fallback = Path.home() / ("AppData/Local" if os.name == "nt" else ".local/share")
    return (Path(base).expanduser() if base else fallback) / "sanbao-audio-gen"
