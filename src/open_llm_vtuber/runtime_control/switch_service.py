"""기존 WebSocket switch와 HTTP bridge가 공유하는 runtime config switch service."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from loguru import logger

from ..config_manager import read_yaml, validate_config
from .preset_catalog import RuntimePresetCatalog


class RuntimeConfigSwitchService:
    """preset merge, config validation, runtime 재초기화, frontend 알림을 한곳에서 수행한다."""

    async def apply(
        self,
        *,
        context: Any,
        websocket: Any,
        preset_name: str,
        notify_errors: bool = True,
    ) -> None:
        """검증된 preset을 현재 session context에 적용하고 기존 frontend 메시지를 전송한다."""
        try:
            new_character_config_data = self._build_character_config(
                context=context,
                preset_name=preset_name,
            )
            new_config_data = context.config.model_dump(by_alias=True)
            new_config_data["character_config"] = new_character_config_data
            new_config = validate_config(new_config_data)

            await context.load_from_config(new_config)
            await self._notify_success(websocket, context, preset_name)
            logger.info(f"Configuration switched to {preset_name}")
        except Exception as exc:
            logger.error(
                f"Error switching configuration to {preset_name}: {type(exc).__name__}"
            )
            if notify_errors:
                await self._notify_error(websocket)
            raise

    def _build_character_config(self, *, context: Any, preset_name: str) -> dict:
        if preset_name == "conf.yaml":
            character_config = read_yaml("conf.yaml").get("character_config")
            if not character_config:
                raise ValueError("base character_config is missing")
            return character_config

        catalog = RuntimePresetCatalog(context.system_config.config_alts_dir)
        preset_path = catalog.resolve_path(preset_name)
        return self._merge_alt_character_config(context, preset_path)

    def _merge_alt_character_config(self, context: Any, preset_path: Path) -> dict:
        alt_config_data = read_yaml(str(preset_path)).get("character_config")
        if not alt_config_data:
            raise ValueError("preset character_config is missing")

        return deep_merge_dict(
            context.config.character_config.model_dump(),
            alt_config_data,
        )

    async def _notify_success(self, websocket: Any, context: Any, preset_name: str) -> None:
        await websocket.send_text(
            json.dumps(
                {
                    "type": "set-model-and-conf",
                    "model_info": context.live2d_model.model_info,
                    "conf_name": context.character_config.conf_name,
                    "conf_uid": context.character_config.conf_uid,
                }
            )
        )
        await websocket.send_text(
            json.dumps(
                {
                    "type": "config-switched",
                    "message": f"Switched to config: {preset_name}",
                }
            )
        )

    async def _notify_error(self, websocket: Any) -> None:
        await websocket.send_text(
            json.dumps(
                {
                    "type": "error",
                    "message": "Error switching configuration",
                }
            )
        )


def deep_merge_dict(dict1: dict, dict2: dict) -> dict:
    """기존 character 설정을 보존하면서 preset override만 재귀적으로 덮어쓴다."""
    result = dict1.copy()
    for key, value in dict2.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = deep_merge_dict(result[key], value)
        else:
            result[key] = value
    return result

