import os
import tempfile
import json
import pytest
from tools.windows_task_scheduler import (
    build_schtasks_command,
    get_python_exe_path,
    get_runner_script_path
)
from tools.scheduled_backup_runner import (
    load_schedule_config,
    save_schedule_config,
    run_scheduled_backup
)

def test_build_schtasks_command_structure():
    cmd_info = build_schtasks_command(
        task_name="TOKOKU_Database_AutoBackup_Test",
        frequency="DAILY",
        time_str="02:30",
        run_level="HIGHEST"
    )

    assert cmd_info["task_name"] == "TOKOKU_Database_AutoBackup_Test"
    assert cmd_info["frequency"] == "DAILY"
    assert cmd_info["time"] == "02:30"
    assert cmd_info["run_level"] == "HIGHEST"
    assert "schtasks" in cmd_info["cli_args"]
    assert "/Create" in cmd_info["cli_args"]
    assert "/TN" in cmd_info["cli_args"]
    assert "/TR" in cmd_info["cli_args"]
    assert cmd_info["python_exe"] == get_python_exe_path()
    assert os.path.exists(cmd_info["python_exe"])

def test_schedule_config_lifecycle():
    cfg = load_schedule_config()
    assert "enabled" in cfg
    assert "frequency" in cfg
    assert "time" in cfg
    assert "destination_dir" in cfg
    assert "retention_enabled" in cfg

def test_scheduled_backup_runner_disabled_guard():
    # When enabled is False, runner exits with 0 without error
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_cfg_path = os.path.join(tmp_dir, "test_config.json")
        with open(tmp_cfg_path, "w") as f:
            json.dump({"enabled": False}, f)

        # Runner with disabled config
        from unittest.mock import patch
        with patch("tools.scheduled_backup_runner.CONFIG_PATH", tmp_cfg_path):
            code = run_scheduled_backup()
            assert code == 0
