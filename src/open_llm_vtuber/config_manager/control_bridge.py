# config_manager/control_bridge.py
from typing import ClassVar, Dict

from pydantic import Field

from .i18n import Description, I18nMixin


class ControlBridgeConfig(I18nMixin):
    """로컬 런타임 제어 브리지의 non-secret 설정이다."""

    enabled: bool = Field(False, alias="enabled")
    allowed_origin: str = Field(
        "http://127.0.0.1:5173",
        alias="allowed_origin",
    )

    DESCRIPTIONS: ClassVar[Dict[str, Description]] = {
        "enabled": Description(
            en="Enable local runtime control bridge",
            zh="启用本地运行时控制桥",
        ),
        "allowed_origin": Description(
            en="Exact browser origin allowed to call the control bridge",
            zh="允许调用控制桥的精确浏览器来源",
        ),
    }

