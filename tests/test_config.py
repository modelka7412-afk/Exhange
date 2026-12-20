from io import BytesIO
from zipfile import ZipFile

import pytest

import config
from core.config_check import validate_config
from services import backup


def test_config_values(monkeypatch):
    monkeypatch.setattr(config, "ADMIN_IDS", [111, 222])
    monkeypatch.setattr(config, "XROCKET_API_URL", "https://x.invalid/")
    monkeypatch.setattr(config, "MINI_APP_URL", "")
    validate_config()
    assert config.XROCKET_API_URL == "https://x.invalid"
    assert config.ADMIN_IDS == [111, 222]


def test_required_fields_and_validation(monkeypatch):
    monkeypatch.setattr(config, "ADMIN_IDS", [])
    monkeypatch.setattr(config, "BOT_TOKEN", "")
    with pytest.raises(RuntimeError) as info:
        validate_config()
    assert all(s in str(info.value) for s in ("config.py", "BOT_TOKEN", "ADMIN_IDS"))
    assert config.XROCKET_TOKEN not in str(info.value)


def test_private_config_not_in_export(tmp_path, monkeypatch):
    monkeypatch.setattr(backup, "PROJECT_ROOT", str(tmp_path))
    for filename in ("config.py", "config.py.bak", "config.py~", ".config.py.swp", "config.pyc"):
        (tmp_path / filename).write_text("mock-private-key")
    (tmp_path / "main.py").write_text("import config")
    archive, _ = backup.build_project_archive()
    with ZipFile(BytesIO(archive)) as exported:
        assert "main.py" in exported.namelist()
        for name in exported.namelist():
            assert b"mock-private-key" not in exported.read(name)
