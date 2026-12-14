import json

from tools.control_approval import ControlTool
from tools.simulation_executor import SimulationExecutor


def _simulation_file(tmp_path):
    path = tmp_path / "simulation.json"
    path.write_text(
        json.dumps(
            {
                "metadata": {
                    "loads_catalog": [
                        {"load_id": "irrigation_pump", "name_ar": "Irrigation", "power_kw": 8.0, "priority": "flexible"},
                        {"load_id": "cold_storage_cooling", "name_ar": "Cooling", "power_kw": 6.5, "priority": "critical"},
                    ]
                },
                "records": [
                    {
                        "timestamp_utc": "2026-01-01T00:00:00+00:00",
                        "battery_soc_pct": 65.0,
                        "pv_generation_kw": 2.0,
                        "grid_import_kw": 4.5,
                        "active_loads": "cold_storage_cooling",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    return path


def test_approved_schedule_command_changes_persisted_runtime_state(tmp_path):
    runtime_file = tmp_path / "runtime.json"
    executor = SimulationExecutor(
        simulation_file=_simulation_file(tmp_path),
        runtime_state_file=runtime_file,
    )
    tool = ControlTool(
        approval_handler=lambda proposal: True,
        executor=executor.execute,
        audit_log=tmp_path / "audit.jsonl",
    )

    result = tool.execute_control_command(
        command="schedule_load",
        target="irrigation_pump",
        value="11:30",
        reason="Use the solar production window.",
    )

    assert result["status"] == "executed"
    assert result["executed"] is True
    saved_state = json.loads(runtime_file.read_text(encoding="utf-8"))
    assert saved_state["loads"]["irrigation_pump"]["scheduled_start"] == "11:30"
    assert saved_state["loads"]["irrigation_pump"]["status"] == "scheduled"
    assert len(saved_state["execution_history"]) == 1


def test_rejected_command_does_not_change_runtime_state(tmp_path):
    runtime_file = tmp_path / "runtime.json"
    executor = SimulationExecutor(
        simulation_file=_simulation_file(tmp_path),
        runtime_state_file=runtime_file,
    )
    tool = ControlTool(
        approval_handler=lambda proposal: False,
        executor=executor.execute,
        audit_log=tmp_path / "audit.jsonl",
    )

    result = tool.execute_control_command(
        command="restore_load",
        target="irrigation_pump",
        reason="Test rejection.",
    )

    assert result["status"] == "rejected"
    assert result["executed"] is False
    assert not runtime_file.exists()


def test_battery_discharge_respects_simulation_safety_reserve(tmp_path):
    tool = ControlTool(
        approval_handler=lambda proposal: True,
        executor=lambda proposal: {"executed": True},
        audit_log=tmp_path / "audit.jsonl",
    )

    result = tool.execute_control_command(
        command="discharge_battery",
        target="battery",
        value=25,
        reason="This should be blocked.",
    )

    assert result["status"] == "invalid"
    assert result["executed"] is False


def test_system_state_reads_back_applied_runtime_changes(tmp_path, monkeypatch):
    from tools import read_system_state

    simulation_path = _simulation_file(tmp_path)
    runtime_path = tmp_path / "runtime.json"
    executor = SimulationExecutor(
        simulation_file=simulation_path,
        runtime_state_file=runtime_path,
    )
    executor.execute(
        {
            "command": "shed_load",
            "target": "cold_storage_cooling",
            "value": None,
        }
    )

    monkeypatch.setattr(read_system_state, "DATA_FILE", simulation_path)
    monkeypatch.setattr(read_system_state, "RUNTIME_STATE_FILE", runtime_path)
    state = read_system_state.read_system_state()

    assert state["active_loads"] == ""
    assert state["total_load_kw"] == 0.0
    assert state["runtime_state_updated_at"] is not None
