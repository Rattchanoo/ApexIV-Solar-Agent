from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Callable

# ---------------------------------------------------------------------------
# الأوامر المسموحة: لكل أمر الأهداف المسموحة ونطاق القيمة (إذا وجدت)
# ---------------------------------------------------------------------------
ALLOWED_COMMANDS: dict[str, dict] = {
    "charge_battery":    {"targets": {"battery"}, "value_range": (0.0, 100.0)},  # SOC مستهدف %
    "discharge_battery": {"targets": {"battery"}, "value_range": (0.0, 100.0)},
    "shed_load":         {"targets": None, "value_range": None},   # target = اسم الحمل
    "restore_load":      {"targets": None, "value_range": None},
    "schedule_load":     {"targets": None, "value_range": None},   # value = وقت HH:MM
}

MIN_SAFE_SOC = 30.0  # Keep this aligned with the simulation battery reserve.

ApprovalHandler = Callable[[dict], bool]
Executor = Callable[[dict], dict]


class ValidationError(ValueError):
    pass


# ---------------------------------------------------------------------------
# التحقق
# ---------------------------------------------------------------------------
def _normalize_value(value):
    """يحوّل "80%" أو "80" إلى 80.0 ، ويترك النصوص الأخرى (مثل وقت) كما هي."""
    if value is None or isinstance(value, (int, float)):
        return float(value) if value is not None else None
    text = str(value).strip().rstrip("%").strip()
    try:
        return float(text)
    except ValueError:
        return str(value).strip()


def validate_command(command: str, target: str, value) -> object:
    spec = ALLOWED_COMMANDS.get(command)
    if spec is None:
        raise ValidationError(f"أمر غير مسموح: {command}")
    if not target or not isinstance(target, str):
        raise ValidationError("المستهدف مطلوب")
    if spec["targets"] is not None and target not in spec["targets"]:
        raise ValidationError(f"المستهدف ({target}) غير صالح للأمر ({command})")

    value = _normalize_value(value)
    rng = spec["value_range"]
    if rng is not None:
        if not isinstance(value, float):
            raise ValidationError(f"الأمر ({command}) يتطلب قيمة رقمية")
        lo, hi = rng
        if not lo <= value <= hi:
            raise ValidationError(f"القيمة {value} خارج النطاق [{lo}, {hi}]")
    if command == "discharge_battery" and value < MIN_SAFE_SOC:
        raise ValidationError(f"ممنوع تفريغ البطارية تحت {MIN_SAFE_SOC}%")
    if command == "schedule_load":
        try:
            datetime.strptime(str(value), "%H:%M")
        except ValueError:
            raise ValidationError("وقت الجدولة يجب أن يكون بصيغة HH:MM")
    return value


# ---------------------------------------------------------------------------
# معالج الموافقة الافتراضي (للطرفية فقط) — يُستخدم من الكود الرئيسي لا من الـ Agent
# ---------------------------------------------------------------------------
def cli_approval_handler(proposal: dict) -> bool:
    print("\n" + "=" * 50)
    print("🛑 [نقطة الموافقة البشرية] مطلوب تأكيد قبل التنفيذ:")
    print(f"  • الأمر    : {proposal['command']}")
    print(f"  • المستهدف : {proposal['target']}")
    if proposal["value"] is not None:
        print(f"  • القيمة   : {proposal['value']}")
    print(f"  • السبب    : {proposal['reason']}")
    print("=" * 50)
    while True:
        answer = input("هل توافق على تنفيذ هذا الأمر؟ (y/n): ").strip().lower()
        if answer in ("y", "yes", "نعم"):
            return True
        if answer in ("n", "no", "لا"):
            return False
        print(" الرجاء إدخال y للموافقة أو n للرفض.")


# ---------------------------------------------------------------------------
# الأداة
# ---------------------------------------------------------------------------
class ControlTool:
    def __init__(
        self,
        approval_handler: ApprovalHandler | None = None,
        executor: Executor | None = None,
        audit_log: str | Path = "control_audit.jsonl",
    ):
        self._approval_handler = approval_handler
        if executor is None:
            try:
                from tools.simulation_executor import SimulationExecutor
            except ImportError:
                from simulation_executor import SimulationExecutor
            executor = SimulationExecutor().execute
        self._executor = executor
        self._audit_log = Path(audit_log)

    def _log(self, record: dict) -> None:
        self._audit_log.parent.mkdir(parents=True, exist_ok=True)
        with self._audit_log.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    def execute_control_command(
        self, command: str, target: str, value: float | str | None = None, reason: str = ""
    ) -> dict:
        """هذه هي الدالة التي تُكشف للـ Agent (بدون أي بارامتر موافقة)."""
        proposal = {
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "command": command,
            "target": target,
            "value": value,
            "reason": reason or "تحسين استهلاك الطاقة بناءً على بيانات النظام",
        }

        # 1) التحقق قبل إزعاج الإنسان
        try:
            proposal["value"] = validate_command(command, target, value)
        except ValidationError as exc:
            result = {"status": "invalid", "approved": False, "executed": False,
                      "proposal": proposal, "message": f"أمر غير صالح: {exc}"}
            self._log(result)
            return result

        # 2) الموافقة البشرية (لا handler = رفض)
        approved = False
        if self._approval_handler is not None:
            approved = bool(self._approval_handler(dict(proposal)))

        if not approved:
            result = {"status": "rejected", "approved": False, "executed": False,
                      "proposal": proposal,
                      "message": f"لم تتم الموافقة على الأمر ({command}) على ({target})."}
            self._log(result)
            return result

        # 3) Execute through the configured simulator or hardware adapter.
        try:
            if self._executor is None:
                raise RuntimeError("No execution adapter is configured.")
            exec_output = self._executor(dict(proposal))
            if not isinstance(exec_output, dict) or exec_output.get("executed") is not True:
                raise RuntimeError("Executor did not confirm that the command was applied.")
        except Exception as exc:
            result = {
                "status": "execution_failed",
                "approved": True,
                "executed": False,
                "proposal": proposal,
                "message": f"Execution failed: {exc}",
            }
            self._log(result)
            return result

        result = {
            "status": "executed",
            "approved": True,
            "executed": True,
            "proposal": proposal,
            "execution": exec_output,
            "message": f"Command ({command}) was applied to ({target}) after human approval.",
        }
        self._log(result)
        return result


# تعريف الأداة بصيغة function-calling عامة (مناسبة لأغلب واجهات الـ API)
TOOL_SCHEMA = {
    "name": "execute_control_command",
    "description": "اقتراح أمر تحكم (شحن/تفريغ البطارية أو إدارة الأحمال). لا ينفذ إلا بعد موافقة بشرية.",
    "parameters": {
        "type": "object",
        "properties": {
            "command": {"type": "string", "enum": list(ALLOWED_COMMANDS)},
            "target": {"type": "string"},
            "value": {"type": ["number", "string", "null"]},
            "reason": {"type": "string"},
        },
        "required": ["command", "target", "reason"],
    },
}


if __name__ == "__main__":
    tool = ControlTool(approval_handler=cli_approval_handler)
    out = tool.execute_control_command(
        command="charge_battery", target="battery", value="80%",
        reason="الإشعاع الشمسي مرتفع حالياً وتعرفة الشبكة في أدنى مستوى",
    )
    print("\nمخرجات الأداة للـ Agent:")
    print(json.dumps(out, ensure_ascii=False, indent=2))
