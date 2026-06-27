"""로컬 character preset 목록과 안전한 basename 검증을 제공한다."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from loguru import logger

from ..config_manager import read_yaml
from .errors import InvalidPresetError


@dataclass(frozen=True)
class RuntimePreset:
    """control API에 노출 가능한 안전한 preset metadata다."""

    name: str
    label: str
    model_hint: str | None


class RuntimePresetCatalog:
    """characters 디렉터리 안의 허용된 `.yaml` preset만 조회한다."""

    def __init__(self, config_alts_dir: str) -> None:
        self._characters_dir = Path(config_alts_dir)

    def list_presets(self) -> list[RuntimePreset]:
        """secret-bearing raw YAML 없이 표시용 metadata만 반환한다."""
        base_dir = self._resolve_characters_dir()
        presets: list[RuntimePreset] = []
        if not base_dir.exists():
            return presets

        for path in sorted(base_dir.iterdir(), key=lambda item: item.name):
            if not path.is_file() or path.suffix != ".yaml" or path.name.startswith("."):
                continue
            try:
                presets.append(self._preset_from_path(path))
            except Exception as exc:
                logger.warning(
                    f"Skipping unavailable runtime preset {path.name}: {type(exc).__name__}"
                )
        return presets

    def validate_preset_name(self, preset_name: str) -> str:
        """요청값이 characters 디렉터리의 실제 basename과 일치하는지 검증한다."""
        if not _is_safe_preset_basename(preset_name):
            raise InvalidPresetError("invalid preset name")

        base_dir = self._resolve_characters_dir()
        candidate = (base_dir / preset_name).resolve()
        try:
            candidate.relative_to(base_dir)
        except ValueError as exc:
            raise InvalidPresetError("preset escapes characters directory") from exc

        if not candidate.is_file():
            raise InvalidPresetError("preset not found")
        return preset_name

    def resolve_path(self, preset_name: str) -> Path:
        """검증된 preset basename을 canonical path로 변환한다."""
        safe_name = self.validate_preset_name(preset_name)
        return (self._resolve_characters_dir() / safe_name).resolve()

    def _resolve_characters_dir(self) -> Path:
        return self._characters_dir.resolve()

    def _preset_from_path(self, path: Path) -> RuntimePreset:
        config = read_yaml(str(path))
        character_config: dict[str, Any] = config.get("character_config", {}) or {}
        return RuntimePreset(
            name=path.name,
            label=character_config.get("conf_name") or path.stem,
            model_hint=character_config.get("live2d_model_name"),
        )


def _is_safe_preset_basename(value: str) -> bool:
    """경로 조작 가능성이 있는 이름을 basename 단계에서 먼저 거부한다."""
    if not value or "\x00" in value:
        return False
    if "/" in value or "\\" in value:
        return False
    if value != os.path.basename(value):
        return False
    if value.startswith(".") or ".." in value:
        return False
    return value.endswith(".yaml")
