from __future__ import annotations

import json
import re
from dataclasses import dataclass

from .domain import CompareOptions, MatchOptions


@dataclass(frozen=True)
class AppearanceOptions:
    theme: str = "light"
    accent: str = "#245edb"
    font_size: int = 11
    minimap_visible: bool = True

    def __post_init__(self):
        if self.theme not in ("light", "dark", "system"):
            raise ValueError("未知的主题")
        if not isinstance(self.accent, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", self.accent):
            raise ValueError("请选择有效的主题颜色")
        if type(self.font_size) is not int or not 8 <= self.font_size <= 24:
            raise ValueError("正文字号必须在 8 至 24 之间")
        if type(self.minimap_visible) is not bool:
            raise ValueError("缩略图设置必须为布尔值")


@dataclass(frozen=True)
class SettingsSnapshot:
    matching: MatchOptions = MatchOptions()
    comparison: CompareOptions = CompareOptions()
    appearance: AppearanceOptions = AppearanceOptions()
    preserve_manual: bool = True
    threshold: int = 85
    auto_match_import: bool = True


def load_appearance(settings) -> AppearanceOptions:
    try:
        values = json.loads(settings.value("appearance", "{}"))
        # Migrate the existing difference-window preference on first use.
        if "minimap_visible" not in values:
            values["minimap_visible"] = settings.value("minimap_visible", True, type=bool)
        return AppearanceOptions(**values)
    except (ValueError, TypeError, KeyError):
        return AppearanceOptions()
