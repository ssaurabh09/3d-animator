"""Load config/settings.yaml + .env and resolve per-OS paths. No hardcoded machine paths elsewhere."""

from __future__ import annotations

import os
import re
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from . import exitcodes
from .exitcodes import StageError

GPU_BACKENDS = ("", "opengl", "vulkan", "metal")  # Blender --gpu-backend values

REPO_ROOT = Path(__file__).resolve().parent.parent
SETTINGS_FILE = REPO_ROOT / "config" / "settings.yaml"
ENV_FILE = REPO_ROOT / ".env"


def _load_dotenv(path: Path) -> dict[str, str]:
    """Minimal KEY=VALUE parser: blank lines, # comments, `export KEY=...`, quotes and inline ` # comments`."""
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        val = val.strip()
        if val[:1] in ("'", '"'):
            end = val.find(val[0], 1)
            val = val[1:end] if end > 0 else val[1:]
        else:
            val = re.split(r"\s+#", val, maxsplit=1)[0].strip()
        values[key.strip()] = val
    return values


def _platform_key() -> str:
    if sys.platform == "darwin":
        return "darwin"
    if sys.platform.startswith("linux"):
        return "linux"
    raise RuntimeError(f"Unsupported platform: {sys.platform}")


@dataclass
class Settings:
    raw: dict[str, Any]
    env: dict[str, str] = field(default_factory=dict)

    # -- helpers -------------------------------------------------------------
    def _getenv(self, key: str) -> str | None:
        return os.environ.get(key) or self.env.get(key) or None

    def _path(self, value: str | os.PathLike) -> Path:
        p = Path(value).expanduser()
        return p if p.is_absolute() else (REPO_ROOT / p)

    def _binary(self, name: str, env_key: str) -> Path:
        override = self._getenv(env_key)
        if override:
            if "/" not in override and os.sep not in override:  # bare name such as FFMPEG_BIN=ffmpeg: use PATH
                found = shutil.which(override)
                return Path(found) if found else Path(override)
            return self._path(override)
        configured = self.raw["binaries"][name].get(_platform_key())
        if configured:
            p = self._path(configured)
            if p.exists():
                return p
        found = shutil.which(name)
        if found:
            return Path(found)
        # Return the configured path even if missing so error messages are explicit.
        return self._path(configured or name)

    def _under(self, key: str, base_key: str, base: Path) -> Path:
        """paths.<key>, moved along with ASSETS_DIR/WORKSPACE_DIR when it sits under the default base."""
        value = Path(self.raw["paths"][key]).expanduser()
        default_base = Path(self.raw["paths"][base_key]).expanduser()
        if not value.is_absolute() and not default_base.is_absolute() and value.is_relative_to(default_base):
            return base / value.relative_to(default_base)
        return self._path(value)

    # -- binaries ------------------------------------------------------------
    @property
    def blender_bin(self) -> Path:
        return self._binary("blender", "BLENDER_BIN")

    @property
    def ffmpeg_bin(self) -> Path:
        return self._binary("ffmpeg", "FFMPEG_BIN")

    @property
    def ffprobe_bin(self) -> Path:
        return self._binary("ffprobe", "FFPROBE_BIN")

    @property
    def blender_required_version(self) -> tuple[int, int]:
        major, minor = self.section("blender").get("required_version", [5, 2])[:2]
        return int(major), int(minor)

    @property
    def blender_gpu_backend(self) -> str:
        """'' (Blender's default) or a --gpu-backend value; BLENDER_GPU_BACKEND overrides settings.yaml."""
        value = (self._getenv("BLENDER_GPU_BACKEND") or self.section("blender").get("gpu_backend") or "").strip()
        if value not in GPU_BACKENDS:
            raise StageError(f"BLENDER_GPU_BACKEND / blender.gpu_backend is {value!r}; use one of "
                             f"{', '.join(b for b in GPU_BACKENDS if b)} or leave it empty", exitcodes.CONFIG)
        return value

    # -- directories ---------------------------------------------------------
    @property
    def assets_dir(self) -> Path:
        return self._path(self._getenv("ASSETS_DIR") or self.raw["paths"]["assets_dir"])

    @property
    def workspace_dir(self) -> Path:
        return self._path(self._getenv("WORKSPACE_DIR") or self.raw["paths"]["workspace_dir"])

    @property
    def output_dir(self) -> Path:
        override = self._getenv("OUTPUT_DIR")
        return self._path(override) if override else self._under("output_dir", "workspace_dir", self.workspace_dir)

    @property
    def fonts_dir(self) -> Path:
        return self._under("fonts_dir", "assets_dir", self.assets_dir)

    @property
    def incoming_dir(self) -> Path:
        return self._under("incoming_dir", "assets_dir", self.assets_dir)

    @property
    def jobs_dir(self) -> Path:
        return self.workspace_dir / "jobs"

    # -- sections ------------------------------------------------------------
    def format_profile(self, profile_id: str) -> dict[str, Any]:
        profiles = self.raw["format_profiles"]
        if profile_id not in profiles:
            raise KeyError(f"Unknown format profile {profile_id!r}; known: {sorted(profiles)}")
        return dict(profiles[profile_id], id=profile_id)

    def render_preset(self, preset_id: str) -> dict[str, Any]:
        return dict(self.raw["render_presets"][preset_id], id=preset_id)

    def section(self, name: str) -> dict[str, Any]:
        return dict(self.raw.get(name, {}))


def load_settings(settings_file: Path = SETTINGS_FILE, env_file: Path = ENV_FILE) -> Settings:
    try:
        raw = yaml.safe_load(settings_file.read_text(encoding="utf-8"))
        env = _load_dotenv(env_file)
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        raise StageError(f"Cannot read settings: {exc}", exitcodes.CONFIG) from exc
    if not isinstance(raw, dict):
        raise StageError(f"{settings_file} is not a YAML mapping", exitcodes.CONFIG)
    return Settings(raw=raw, env=env)
