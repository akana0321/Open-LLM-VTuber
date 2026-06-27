import pytest

from src.open_llm_vtuber.runtime_control.errors import InvalidPresetError
from src.open_llm_vtuber.runtime_control.preset_catalog import RuntimePresetCatalog


def test_lists_safe_yaml_metadata_only(tmp_path):
    (tmp_path / "luna.yaml").write_text(
        """
character_config:
  conf_name: Luna
  live2d_model_name: luna_model
  agent_config:
    llm_configs:
      openai_compatible_llm:
        llm_api_key: should-not-leak
""".strip(),
        encoding="utf-8",
    )
    (tmp_path / ".hidden.yaml").write_text("character_config: {}", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("nope", encoding="utf-8")

    presets = RuntimePresetCatalog(str(tmp_path)).list_presets()

    assert len(presets) == 1
    assert presets[0].name == "luna.yaml"
    assert presets[0].label == "Luna"
    assert presets[0].model_hint == "luna_model"
    assert "should-not-leak" not in repr(presets[0])


@pytest.mark.parametrize(
    "preset_name",
    [
        "../luna.yaml",
        "nested/luna.yaml",
        "nested\\luna.yaml",
        ".hidden.yaml",
        "luna.yml",
        "luna.yaml\x00",
    ],
)
def test_rejects_unsafe_preset_names(tmp_path, preset_name):
    catalog = RuntimePresetCatalog(str(tmp_path))

    with pytest.raises(InvalidPresetError):
        catalog.validate_preset_name(preset_name)

