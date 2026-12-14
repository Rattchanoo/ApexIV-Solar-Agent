
import json

import pytest

from tools.simulation_executor import (
    SimulationExecutor,
    SimulationExecutionError,
)


@pytest.fixture
def executor(tmp_path):
    simulation_file = tmp_path / "simulation.json"
    runtime_file = tmp_path / "runtime.json"

    simulation_data = {
        "metadata": {
            "loads_catalog": [
                {
                    "load_id": "cooling",
                    "power_kw": 6.5,
                    "priority": "critical",
                },
                {
                    "load_id": "pump",
                    "power_kw": 8.0,
                    "priority": "flexible",
                },
            ]
        },
        "records": [
            {
                "timestamp_utc": "2026-01-01T00:00:00+00:00",
                "battery_soc_pct": 65.0,
                "pv_generation_kw": 2.0,
                "battery_charge_kw": 0.0,
                "battery_discharge_kw": 0.0,
                "grid_import_kw": 4.5,
                "curtailed_pv_kw": 0.0,
                "active_loads": "cooling",
            }
        ],
    }

    simulation_file.write_text(
        json.dumps(simulation_data),
        encoding="utf-8",
    )

    return SimulationExecutor(
        simulation_file=simulation_file,
        runtime_state_file=runtime_file,
    )


def test_initial_power_balance(executor):
    state = executor.read_state()

    assert state["total_active_load_kw"] == 6.5
    assert state["grid_import_kw"] == 4.5
    assert state["curtailed_pv_kw"] == 0.0


def test_shedding_load_updates_grid_import(executor):
    result = executor.execute({
        "command": "shed_load",
        "target": "cooling",
        "value": None,
    })

    state = result["updated_state"]

    assert state["total_active_load_kw"] == 0.0
    assert state["grid_import_kw"] == 0.0
    assert state["curtailed_pv_kw"] == 2.0


def test_restoring_load_updates_power_balance(executor):
    executor.execute({
        "command": "shed_load",
        "target": "cooling",
        "value": None,
    })

    result = executor.execute({
        "command": "restore_load",
        "target": "cooling",
        "value": None,
    })

    state = result["updated_state"]

    assert state["total_active_load_kw"] == 6.5
    assert state["grid_import_kw"] == 4.5
    assert state["curtailed_pv_kw"] == 0.0


def test_scheduling_does_not_activate_load(executor):
    result = executor.execute({
        "command": "schedule_load",
        "target": "pump",
        "value": "11:30",
    })

    load = result["updated_state"]["loads"]["pump"]

    assert load["active"] is False
    assert load["status"] == "scheduled"
    assert load["scheduled_start"] == "11:30"


def test_invalid_battery_soc_is_rejected(executor):
    with pytest.raises(SimulationExecutionError):
        executor.execute({
            "command": "charge_battery",
            "target": "battery",
            "value": 110,
        })


def test_battery_safety_reserve_is_enforced(executor):
    with pytest.raises(SimulationExecutionError):
        executor.execute({
            "command": "discharge_battery",
            "target": "battery",
            "value": 25,
        })


def test_runtime_state_is_persisted(executor):
    executor.execute({
        "command": "shed_load",
        "target": "cooling",
        "value": None,
    })

    saved_state = json.loads(
        executor.runtime_state_file.read_text(
            encoding="utf-8"
        )
    )

    assert saved_state["loads"]["cooling"]["active"] is False
    assert len(saved_state["execution_history"]) == 1
