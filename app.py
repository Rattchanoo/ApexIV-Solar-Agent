from __future__ import annotations

import importlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _load_solar_agent() -> Any:
    try:
        return importlib.import_module("agent.solar_agent")
    except Exception:
        return None


solar_agent = _load_solar_agent()

st.set_page_config(
    page_title="ApexIV Solar Agent",
    page_icon="☀️",
    layout="wide",
)

NAVY = "#14213D"
TERRACOTTA = "#C85A32"
ALABASTER = "#F4F2EE"

st.markdown(
    f"""
    <style>
        header[data-testid="stHeader"],
        [data-testid="stHeader"],
        [data-testid="stToolbar"],
        [data-testid="stDecoration"] {{
            background-color: {NAVY} !important;
            color: {ALABASTER} !important;
        }}
        .stApp {{
            background-color: {ALABASTER};
            color: {NAVY};
        }}
        [data-testid="stSidebar"] {{
            background-color: {NAVY};
        }}
        [data-testid="stSidebar"] h1,
        [data-testid="stSidebar"] h2,
        [data-testid="stSidebar"] h3,
        [data-testid="stSidebar"] label,
        [data-testid="stSidebar"] p,
        [data-testid="stSidebar"] .stMarkdown {{
            color: {ALABASTER} !important;
        }}
        h1, h2, h3, .stMarkdown, .stText, label {{
            color: {NAVY};
        }}
        .stButton > button {{
            background-color: {NAVY};
            color: {ALABASTER} !important;
            border: 1px solid {NAVY};
            border-radius: 6px;
            font-weight: 600;
            opacity: 1 !important;
        }}
        .stButton > button:hover {{
            background-color: {TERRACOTTA};
            border-color: {TERRACOTTA};
            color: #FFFFFF !important;
        }}
        .apex-card {{
            background-color: #FFFFFF;
            border: 1px solid rgba(20, 33, 61, 0.14);
            border-left: 4px solid {TERRACOTTA};
            border-radius: 8px;
            padding: 18px;
            margin-top: 12px;
            margin-bottom: 16px;
        }}
        .hitl-box {{
            background-color: #FFFFFF;
            border: 1px solid {NAVY};
            border-left: 4px solid {NAVY};
            border-radius: 8px;
            padding: 16px;
            margin-top: 10px;
            margin-bottom: 16px;
        }}
    </style>
    """,
    unsafe_allow_html=True,
)

REGIONS: dict[str, str] = {
    "Amman (عمّان)": "amman",
    "Irbid (إربد)": "irbid",
    "Zarqa (الزرقاء)": "zarqa",
    "Aqaba (العقبة)": "aqaba",
    "Mafraq (المفرق)": "mafraq",
    "Karak (الكرك)": "karak",
    "Ma'an (معان)": "maan",
    "Tafilah (الطفيلة)": "tafilah",
    "Madaba (مادبا)": "madaba",
    "Jerash (جرش)": "jerash",
    "Ajloun (عجلون)": "ajloun",
    "Balqa (البلقاء)": "balqa",
}

SCENARIOS: dict[str, str] = {
    "Balanced Solar & Tariff Optimization": "موازنة التوليد الشمسي وحماية البطارية وكلفة الشبكة وجدولة الأحمال.",
    "Peak Tariff Cost Minimization": "تقليل السحب من الشبكة خلال ساعات الذروة مع حماية الأحمال الحرجة.",
    "Battery Reserve & Solar Priority": "إعطاء الأولوية للطاقة الشمسية والحفاظ على شحن البطارية.",
}

ENERGY_KEYWORDS = {
    "solar", "pv", "sun", "irradiance", "weather", "cloud", "rain",
    "temperature", "daylight", "night", "battery", "soc", "charge",
    "charging", "discharge", "discharging", "inverter", "backup",
    "load", "loads", "schedule", "shift", "pump", "cooling",
    "cold_storage", "lighting", "appliance", "kw", "kwh", "wh",
    "tariff", "rate", "cost", "price", "grid", "import", "export",
    "peak", "off-peak", "energy", "power", "شمسي", "شمس",
    "طاقة شمسية", "طقس", "غائم", "حرارة", "بطارية", "شحن",
    "تفريغ", "انفرتر", "عاكس", "أحمال", "حمل", "جدولة", "مضخة",
    "تبريد", "إضاءة", "ترحيل", "تعرفة", "كهرباء", "شبكة", "تكلفة",
    "سعر", "ذروة", "طاقة",
}

DEFAULT_GOAL = "Optimize solar energy usage, battery charging, and load costs over the next 12 hours."

if "plan_text" not in st.session_state:
    st.session_state.plan_text = ""
if "invoked_tools" not in st.session_state:
    st.session_state.invoked_tools = []
if "tool_errors" not in st.session_state:
    st.session_state.tool_errors = {}
if "agent_context" not in st.session_state:
    st.session_state.agent_context = {}
if "decision_status" not in st.session_state:
    st.session_state.decision_status = None
if "decision_output" not in st.session_state:
    st.session_state.decision_output = ""
if "status_msg" not in st.session_state:
    st.session_state.status_msg = ""


def _contains_energy_keywords(text: str) -> bool:
    normalized = re.sub(r"[^\w\s\u0600-\u06FF%-]", " ", text.lower())
    tokens = set(normalized.split())
    if tokens & ENERGY_KEYWORDS:
        return True
    return any(kw in normalized for kw in ENERGY_KEYWORDS)


def _append_control_audit(decision: str, goal: str, plan_text: str, proposed_cmds: list[dict[str, Any]]) -> None:
    data_dir = PROJECT_ROOT / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    audit_file = data_dir / "control_audit.jsonl"
    ts = datetime.now(timezone.utc).isoformat()
    entries = proposed_cmds if proposed_cmds else [{"command": "plan_review", "target": "system", "value": decision}]
    with audit_file.open("a", encoding="utf-8") as fh:
        for cmd in entries:
            record = {
                "timestamp": ts,
                "decision": decision,
                "goal": goal,
                "command": cmd.get("command", "plan_review"),
                "target": cmd.get("target", "system"),
                "value": cmd.get("value"),
                "reason": cmd.get("reason", f"UI decision: {decision}"),
                "plan_excerpt": plan_text[:300],
            }
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def _persist_decision(decision: str, output_text: str, executed_cmds: list[dict[str, Any]]) -> None:
    goal = st.session_state.get("active_goal", DEFAULT_GOAL)
    plan_text = st.session_state.get("plan_text", "")
    if solar_agent is not None and hasattr(solar_agent, "save_decision_log"):
        solar_agent.save_decision_log(
            goal=goal,
            decision=decision,
            plan=plan_text,
            output=output_text,
            executed_commands=executed_cmds,
        )
    else:
        data_dir = PROJECT_ROOT / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "goal": goal,
            "decision": decision,
            "plan": plan_text,
            "output": output_text,
            "executed_commands": executed_cmds,
        }
        (data_dir / "last_plan_decision.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    _append_control_audit(decision=decision, goal=goal, plan_text=plan_text, proposed_cmds=executed_cmds)


st.title("ApexIV Solar Agent")
st.write("أهلاً بك! هنا يمكنك تشغيل الوكيل ومراجعة الخطة والموافقة عليها قبل التنفيذ.")

with st.sidebar:
    st.subheader("إعدادات التشغيل")
    selected_region_label = st.selectbox("المنطقة / المحافظة", options=list(REGIONS.keys()), key="cfg_region")
    region_name = REGIONS[selected_region_label]
    hours = st.slider("أفق التوقع (ساعات)", min_value=6, max_value=24, value=12, step=1, key="cfg_hours")
    scenario_mode = st.radio(
        "نوع السيناريو",
        options=["سيناريو جاهز", "سيناريو مخصص"],
        horizontal=True,
        key="cfg_scenario_mode",
    )

    custom_scenario_text = ""
    selected_scenario = list(SCENARIOS.keys())[0]
    scenario_desc = SCENARIOS[selected_scenario]

    if scenario_mode == "سيناريو جاهز":
        selected_scenario = st.selectbox("السيناريو", options=list(SCENARIOS.keys()), key="cfg_scenario")
        scenario_desc = SCENARIOS[selected_scenario]
        st.write(scenario_desc)
    else:
        custom_scenario_text = st.text_area(
            "اكتب وصف الحالة أو السيناريو المطلوب للوكيل",
            placeholder="مثال: البطارية 15%، الجو غائم جزئياً، مضخة الري 8 كيلو واط، وبدنا أقل تكلفة من الشبكة خلال 12 ساعة...",
            height=110,
            key="cfg_custom_scenario",
        )

    goal_input = st.text_area("الهدف التشغيلي", value=DEFAULT_GOAL, height=90, key="cfg_goal")

col_gen, col_clear = st.columns([2, 1])

with col_gen:
    generate_clicked = st.button("تشغيل الوكيل وتوليد الخطة", key="btn_generate_plan")

with col_clear:
    if st.button("إعادة ضبط", key="btn_reset_state"):
        st.session_state.plan_text = ""
        st.session_state.invoked_tools = []
        st.session_state.tool_errors = {}
        st.session_state.agent_context = {}
        st.session_state.decision_status = None
        st.session_state.decision_output = ""
        st.session_state.status_msg = "تم مسح الحالة الحالية."

if generate_clicked:
    st.session_state.decision_status = None
    st.session_state.decision_output = ""

    if scenario_mode == "سيناريو مخصص":
        if not custom_scenario_text.strip():
            st.warning("يرجى إدخال وصف السيناريو المخصص قبل تشغيل الوكيل.")
            st.stop()
        has_energy_terms = _contains_energy_keywords(custom_scenario_text)
        if not has_energy_terms:
            st.session_state.plan_text = ""
            st.session_state.invoked_tools = []
            st.session_state.tool_errors = {}
            st.session_state.agent_context = {}
            st.session_state.decision_status = None
            st.session_state.decision_output = ""
            st.session_state.status_msg = (
                "المدخل المخصص لا يتعلق بالطاقة الشمسية أو البطاريات أو الأحمال أو التعرفة؛ "
                "يرجى إدخال شروط نظام طاقة صالحة."
            )
            st.rerun()
        combined_goal = (
            f"{goal_input.strip() or DEFAULT_GOAL} | "
            f"Custom User Scenario (case-insensitive, may include extra words): {custom_scenario_text.strip()} | "
            f"Keyword Pre-Check Match: {has_energy_terms}"
        )
    else:
        combined_goal = f"{goal_input.strip() or DEFAULT_GOAL} | Scenario: {selected_scenario} ({scenario_desc})"

    st.session_state.active_goal = combined_goal

    if solar_agent is not None and hasattr(solar_agent, "plan_for_ui"):
        try:
            with st.spinner("جاري تشغيل الوكيل وقراءة البيانات وتوليد الخطة..."):
                result = solar_agent.plan_for_ui(
                    goal=combined_goal,
                    region_name=region_name,
                    hours=int(hours),
                )
            st.session_state.plan_text = result.get("plan", "")
            st.session_state.invoked_tools = result.get("invoked_tools", [])
            st.session_state.tool_errors = result.get("tool_errors", {})
            st.session_state.agent_context = result.get("context", {})
            st.session_state.status_msg = "تم توليد الخطة من بيانات وأدوات الوكيل الفعلية."
        except Exception as exc:
            st.session_state.plan_text = ""
            st.session_state.invoked_tools = []
            st.session_state.tool_errors = {"agent_error": str(exc)}
            st.session_state.agent_context = {}
            st.session_state.status_msg = f"تعذّر تشغيل الوكيل: {exc}"
    else:
        st.session_state.plan_text = ""
        st.session_state.invoked_tools = []
        st.session_state.tool_errors = {"import_error": "agent.solar_agent أو plan_for_ui غير متوفر."}
        st.session_state.agent_context = {}
        st.session_state.status_msg = "تعذّر تحميل وحدة الوكيل."

if st.session_state.status_msg:
    st.info(st.session_state.status_msg)

if st.session_state.invoked_tools:
    st.caption("الأدوات التي تم استدعاؤها: " + ", ".join(st.session_state.invoked_tools))

if st.session_state.tool_errors:
    with st.expander("تفاصيل تنبيهات / أخطاء الأدوات"):
        st.json(st.session_state.tool_errors)

if st.session_state.plan_text:
    st.markdown('<div class="apex-card">', unsafe_allow_html=True)
    st.subheader("مخرجات الوكيل — الخطة التشغيلية")
    st.markdown(st.session_state.plan_text)
    st.markdown("</div>", unsafe_allow_html=True)

    st.markdown('<div class="hitl-box">', unsafe_allow_html=True)
    st.subheader("نقطة المراقبة والموافقة البشرية (HITL)")
    st.write("راجع الخطة والأوامر المقترحة ثم اختر اعتماد الخطة أو رفضها لتوثيق القرار.")

    proposed_cmds = st.session_state.agent_context.get("proposed_load_commands") or []
    if proposed_cmds:
        st.write("الأوامر المقترحة للتنفيذ:")
        st.json(proposed_cmds)
    else:
        st.write("لا توجد أوامر تحكم إضافية مقترحة؛ سيتم اعتماد أو رفض خطة التشغيل نفسها.")

    col_app, col_rej = st.columns(2)
    with col_app:
        if st.button("اعتماد الخطة", key="btn_approve_plan"):
            cmds_list = proposed_cmds if isinstance(proposed_cmds, list) else []
            summary_msg = "تم اعتماد الخطة من قِبل المستخدم وتسجيل القرار."
            _persist_decision(decision="approved", output_text=summary_msg, executed_cmds=cmds_list)
            st.session_state.decision_status = "approved"
            st.session_state.decision_output = summary_msg

    with col_rej:
        if st.button("رفض الخطة", key="btn_reject_plan"):
            reject_msg = "تم رفض الخطة ولم يتم اعتماد أي أوامر تنفيذ."
            _persist_decision(decision="rejected", output_text=reject_msg, executed_cmds=[])
            st.session_state.decision_status = "rejected"
            st.session_state.decision_output = reject_msg

    st.markdown("</div>", unsafe_allow_html=True)

if st.session_state.decision_status:
    st.subheader("سجل القرار الحالي")
    st.write(f"الحالة: **{st.session_state.decision_status}**")
    st.write(st.session_state.decision_output)