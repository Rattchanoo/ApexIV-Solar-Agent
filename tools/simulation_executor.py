
from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parent.parent

SIMULATION_FILE = (
    PROJECT_ROOT / "data" / "simulated_30d_15m_loads_battery.json"
)

RUNTIME_STATE_FILE = (
    PROJECT_ROOT / "data" / "simulation_runtime_state.json"
)

MIN_SAFE_SOC = 30.0
MAX_SOC = 100.0


class SimulationExecutionError(RuntimeError):
    """Raised when a simulated control command cannot be applied."""


class SimulationExecutor:
    """Persisted, stateful executor for the simulated energy system."""

    def __init__(
        self,
        simulation_file: str | Path = SIMULATION_FILE,
        runtime_state_file: str | Path = RUNTIME_STATE_FILE,
    ) -> None:
        self.simulation_file = Path(simulation_file)
        self.runtime_state_file = Path(runtime_state_file)

    def _load_initial_state(self) -> dict[str, Any]:
        if not self.simulation_file.exists():
            raise FileNotFoundError(
                f"Simulation data not found: {self.simulation_file}"
            )

        data = json.loads(
            self.simulation_file.read_text(encoding="utf-8")
        )

        records = data.get("records") or []

        if not records:
            raise SimulationExecutionError(
                "Simulation data contains no records."
            )

        latest = records[-1]

        catalog = data.get("metadata", {}).get(
            "loads_catalog", []
        )

        active_loads = [
            item.strip()
            for item in str(
                latest.get("active_loads", "")
            ).split(",")
            if item.strip()
        ]

        loads = {}

        for item in catalog:
            load_id = item.get("load_id")

            if not load_id:
                continue

            is_active = load_id in active_loads

            loads[load_id] = {
                "name": item.get("name_ar", load_id),
                "power_kw": float(item.get("power_kw", 0.0)),
                "priority": item.get("priority", "unknown"),
                "active": is_active,
                "scheduled_start": None,
                "status": "running" if is_active else "off",
            }

        state = {
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_timestamp_utc": latest.get("timestamp_utc"),
            "battery_soc_pct": float(
                latest.get("battery_soc_pct", 0.0)
            ),
            "pv_generation_kw": float(
                latest.get("pv_generation_kw", 0.0)
            ),
            "battery_charge_kw": float(
                latest.get("battery_charge_kw", 0.0)
            ),
            "battery_discharge_kw": float(
                latest.get("battery_discharge_kw", 0.0)
            ),
            "grid_import_kw": float(
                latest.get("grid_import_kw", 0.0)
            ),
            "curtailed_pv_kw": float(
                latest.get("curtailed_pv_kw", 0.0)
            ),
            "loads": loads,
            "execution_history": [],
        }

        self._refresh_power_balance(state)

        return state

    def read_state(self) -> dict[str, Any]:
        if not self.runtime_state_file.exists():
            state = self._load_initial_state()
            self._write_state(state)
            return state

        return json.loads(
            self.runtime_state_file.read_text(encoding="utf-8")
        )

    def _write_state(self, state: dict[str, Any]) -> None:
        self.runtime_state_file.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        fd, temp_name = tempfile.mkstemp(
            prefix=f"{self.runtime_state_file.name}.",
            suffix=".tmp",
            dir=str(self.runtime_state_file.parent),
        )

        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(
                    state,
                    handle,
                    ensure_ascii=False,
                    indent=2,
                )

                handle.flush()
                os.fsync(handle.fileno())

            os.replace(temp_name, self.runtime_state_file)

        except Exception:
            try:
                os.unlink(temp_name)
            except FileNotFoundError:
                pass

            raise

    @staticmethod
    def _recalculate_load_kw(
        state: dict[str, Any],
    ) -> float:
        return round(
            sum(
                float(load.get("power_kw", 0.0))
                for load in state.get("loads", {}).values()
                if load.get("active")
            ),
            3,
        )

    def _refresh_power_balance(
        self,
        state: dict[str, Any],
    ) -> None:
        """Recalculate load, grid import, and curtailed solar power."""

        total_load = self._recalculate_load_kw(state)

        pv_generation = max(
            0.0,
            float(state.get("pv_generation_kw", 0.0)),
        )

        battery_charge = max(
            0.0,
            float(state.get("battery_charge_kw", 0.0)),
        )

        battery_discharge = max(
            0.0,
            float(state.get("battery_discharge_kw", 0.0)),
        )

        net_grid_demand = (
            total_load
            + battery_charge
            - pv_generation
            - battery_discharge
        )

        curtailed_pv = max(
            pv_generation - total_load - battery_charge,
            0.0,
        )

        state["total_active_load_kw"] = total_load
        state["grid_import_kw"] = round(
            max(net_grid_demand, 0.0),
            3,
        )
        state["curtailed_pv_kw"] = round(
            curtailed_pv,
            3,
        )

    @staticmethod
    def _validate_soc(value: Any) -> float:
        try:
            soc = float(value)
        except (TypeError, ValueError) as exc:
            raise SimulationExecutionError(
                "Battery SOC must be a numeric value."
            ) from exc

        if not MIN_SAFE_SOC <= soc <= MAX_SOC:
            raise SimulationExecutionError(
                f"Battery SOC must be between "
                f"{MIN_SAFE_SOC:.0f}% and {MAX_SOC:.0f}%."
            )

        return soc

    def execute(
        self,
        proposal: dict[str, Any],
    ) -> dict[str, Any]:

        command = proposal.get("command")
        target = proposal.get("target")
        value = proposal.get("value")

        state = self.read_state()

        if command in {
            "shed_load",
            "restore_load",
            "schedule_load",
        }:

            load = state.get("loads", {}).get(str(target))

            if load is None:
                raise SimulationExecutionError(
                    f"Unknown load: {target}"
                )

            if command == "shed_load":
                load["active"] = False
                load["status"] = "off"
                load["scheduled_start"] = None

            elif command == "restore_load":
                load["active"] = True
                load["status"] = "running"
                load["scheduled_start"] = None

            else:
                try:
                    datetime.strptime(str(value), "%H:%M")
                except ValueError as exc:
                    raise SimulationExecutionError(
                        "Scheduled time must use HH:MM format."
                    ) from exc

                load["scheduled_start"] = str(value)
                load["status"] = "scheduled"

        elif command == "charge_battery":
            state["battery_soc_pct"] = self._validate_soc(value)

        elif command == "discharge_battery":
            target_soc = self._validate_soc(value)

            if target_soc < MIN_SAFE_SOC:
                raise SimulationExecutionError(
                    f"Battery target cannot be below "
                    f"the {MIN_SAFE_SOC:.0f}% safety reserve."
                )

            state["battery_soc_pct"] = target_soc

        else:
            raise SimulationExecutionError(
                f"Unsupported command: {command}"
            )

        self._refresh_power_balance(state)

        execution = {
            "execution_id": (
                len(state.get("execution_history", [])) + 1
            ),
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "command": command,
            "target": target,
            "value": value,
            "executed": True,
        }

        state.setdefault("execution_history", []).append(
            execution
        )

        state["updated_at"] = execution["timestamp"]

        self._write_state(state)

        return {
            "executed": True,
            "execution_id": execution["execution_id"],
            "runtime_state_file": str(self.runtime_state_file),
            "updated_state": state,
        }


def read_simulation_runtime_state(
    runtime_state_file: str | Path = RUNTIME_STATE_FILE,
) -> dict[str, Any]:
    """Read the persisted state changed by approved simulation commands."""

    path = Path(runtime_state_file)

    if not path.exists():
        return SimulationExecutor(
            runtime_state_file=path
        ).read_state()

    return json.loads(
        path.read_text(encoding="utf-8")
    )


if __name__ == "__main__":
    print(
        json.dumps(
            read_simulation_runtime_state(),
            ensure_ascii=False,
            indent=2,
        )
    )
