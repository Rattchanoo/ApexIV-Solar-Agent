import json
from datetime import datetime


def execute_control_command(
    command: str,
    target: str,
    value: float | str | None = None,
    reason: str = "",
    human_approved: bool | None = None,
) -> dict:
    """
    أداة التحكم وتنفيذ الأوامر مع نقطة الموافقة البشرية (Human-in-the-loop).
    """
    proposal = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "command": command,
        "target": target,
        "value": value,
        "reason": reason or "تحسين استهلاك الطاقة بناءً على بيانات النظام",
    }

    if human_approved is None:
        print("\n" + "=" * 50)
        print("🛑 [نقطة الموافقة البشرية] مطلوب تأكيد قبل التنفيذ:")
        print(f"  • الأمر       : {proposal['command']}")
        print(f"  • المستهدف    : {proposal['target']}")
        if value is not None:
            print(f"  • القيمة      : {proposal['value']}")
        print(f"  • السبب       : {proposal['reason']}")
        print("=" * 50)

        while True:
            answer = input("هل توافق على تنفيذ هذا الأمر؟ (y/n): ").strip().lower()
            if answer in ("y", "yes", "نعم"):
                human_approved = True
                break
            if answer in ("n", "no", "لا"):
                human_approved = False
                break
            print( الرجاء إدخال y للموافقة أو n للرفض.")

    if not human_approved:
        return {
            "status": "rejected",
            "approved": False,
            "executed": False,
            "proposal": proposal,
            "message": f"تم رفض الأمر ({command}) على ({target}) من قِبل المستخدم.",
        }

    return {
        "status": "executed",
        "approved": True,
        "executed": True,
        "proposal": proposal,
        "message": f"تم تنفيذ الأمر ({command}) على ({target}) بنجاح بعد الموافقة البشرية.",
    }


if __name__ == "__main__":
    test_result = execute_control_command(
        command="charge_battery",
        target="battery",
        value="80%",
        reason="الإشعاع الشمسي مرتفع حالياً وتعرفة الشبكة في أدنى مستوى",
    )
    print("\nمخرجات الأداة للـ Agent:")
    print(json.dumps(test_result, ensure_ascii=False, indent=2))
