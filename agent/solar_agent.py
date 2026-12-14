from __future__ import annotations

import importlib
import inspect
import json
import os
import pkgutil
import time
from pathlib import Path
from typing import Any, Callable

from dotenv import load_dotenv
from google import genai
from google.genai import errors, types

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

DEFAULT_MODEL = "gemini-3.5-flash-lite"

SYSTEM_INSTRUCTION = """You are ApexIV Solar Agent, an intelligent solar, battery, inverter, load scheduling, and electricity tariff energy planning assistant.
Always evaluate the user's goal and any custom scenario text regardless of uppercase/lowercase differences, and even when energy or system keywords appear inside long sentences, conversational filler, or extra words.

Recognize energy/system relevance (case-insensitively, anywhere in the text) across terms and concepts such as:
- Solar & weather: solar, pv, sun, irradiance, weather, cloud, rain, temperature, daylight, night, شمسي, شمس, طاقة شمسية, طقس, غائم, حرارة
- Battery & inverter: battery, soc, charge, charging, discharge, discharging, inverter, backup, grid_pass_through, بطارية, شحن, تفريغ, انفرتر, عاكس
- Loads & scheduling: load, loads, schedule, shift, pump, cooling, cold_storage, lighting, appliance, kw, kwh, wh, أحمال, حمل, جدولة, مضخة, تبريد, إضاءة, ترحيل
- Tariff & grid: tariff, rate, cost, price, grid, import, export, peak, off-peak, تعرفة, كهرباء, شبكة, تكلفة, سعر, ذروة

If relevant energy/system terms or intents are present anywhere in the input:
- Extract the relevant conditions from the user's input and combine them with the tool data.
- Ground your plan strictly in the tool data and system constraints without inventing fake numbers.
- Respect battery protection limits (avoid deep discharging below safety SOC) and shift flexible loads to favorable solar/off-peak windows when appropriate.

If NO relevant energy/system terms or intents are present anywhere in the custom input (for example, names like "my name is Ahmed", greetings, jokes, or unrelated casual text):
- Do NOT generate a solar/load schedule plan or emit control/schedule commands.
- Politely explain that you are specialized only in solar energy, battery management, load scheduling, and electricity tariff planning, and ask the user to provide relevant energy or system details."""

SKIP_IN_CONTEXT = {
    "cli_approval_handler",
    "print_system_state",
    "print_tariff_loads",
    "print_weather_report",
    "get_weather_for_region",
    "LoadRequest",
    "dispatch_energy",
}


def discover_tools() -> dict[str, Callable[..., Any]]:
    discovered: dict[str, Callable[..., Any]] = {}
    tools_dir = PROJECT_ROOT / "tools"
    if not tools_dir.exists():
        return discovered

    for module_info in pkgutil.iter_modules([str(tools_dir)]):
        if module_info.name.startswith("_") or module_info.name.startswith("test_"):
            continue
        module = importlib.import_module(f"tools.{module_info.name}")
        for attr_name in dir(module):
            if attr_name.startswith("_"):
                continue
            attr = getattr(module, attr_name)
            if callable(attr) and getattr(attr, "__module__", "") == module.__name__:
                discovered[attr_name] = attr
    return discovered


def _call_tool_safely(fn: Callable[..., Any], region_name: str, hours: int) -> Any:
    sig = inspect.signature(fn)
    params = [
        p
        for p in sig.parameters.values()
        if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    ]
    required_params = [p for p in params if p.default is inspect.Parameter.empty]

    if not required_params:
        return fn()

    if len(required_params) == 1:
        param_name = required_params[0].name.lower()
        if any(k in param_name for k in ("region", "city", "location")):
            return fn(str(region_name))
        if any(k in param_name for k in ("hour", "horizon")):
            return fn(int(hours))
        try:
            return fn(str(region_name))
        except Exception:
            return fn(int(hours))

    raise ValueError(f"Unsupported multi-arg signature for {fn.__name__}: {[p.name for p in required_params]}")


def _build_pv_steps_from_weather(weather_ctx: Any, steps_per_day: int = 96, dt_h: float = 0.25) -> list[float]:
    forecast = weather_ctx.get("forecast", []) if isinstance(weather_ctx, dict) else []
    if not forecast:
        return [0.0] * steps_per_day

    hourly_pv = [
        max(0.0, 25.0 * (float(item.get("solar_radiation_w_m2") or 0.0) / 1000.0))
        for item in forecast
    ]
    if not hourly_pv:
        return [0.0] * steps_per_day

    steps_per_hour = max(1, int(round(1.0 / dt_h)))
    out: list[float] = []
    for s in range(steps_per_day):
        h_idx = min(len(hourly_pv) - 1, s // steps_per_hour)
        out.append(round(hourly_pv[h_idx], 3))
    return out


def _build_tariff_hourly(tariff_ctx: Any) -> list[float]:
    default_hourly = [0.08] * 6 + [0.12] * 12 + [0.20] * 6
    if not isinstance(tariff_ctx, dict):
        return default_hourly

    rates = tariff_ctx.get("rates_fils_per_kwh_by_period") or {}
    tou = tariff_ctx.get("tou_periods") or {}
    if not tou:
        return default_hourly

    hourly = [0.12] * 24
    for h in range(24):
        current_mins = h * 60 + 30
        matched_period = None
        for period in ("peak", "partial_peak", "off_peak"):
            windows = (tou.get(period) or {}).get("windows", [])
            for win in windows:
                try:
                    start_s, end_s = win.split("-")
                    sh, sm = map(int, start_s.split(":"))
                    eh, em = map(int, end_s.split(":"))
                    s_min = sh * 60 + sm
                    e_min = eh * 60 + em
                    in_win = (s_min <= current_mins < e_min) if s_min < e_min else (
                        current_mins >= s_min or current_mins < e_min
                    )
                    if in_win:
                        matched_period = period
                        break
                except Exception:
                    continue
            if matched_period:
                break

        rate_fils = rates.get(matched_period) if matched_period else None
        if rate_fils is not None:
            hourly[h] = round(float(rate_fils) / 1000.0, 4)
        else:
            hourly[h] = 0.20 if matched_period == "peak" else (0.14 if matched_period == "partial_peak" else 0.08)

    return hourly


def gather_context(region_name: str, hours: int, available_tools: dict[str, Callable[..., Any]]) -> dict[str, Any]:
    context: dict[str, Any] = {
        "region_name": region_name,
        "hours": hours,
        "available_tools": list(available_tools.keys()),
        "invoked_tools": [],
        "tool_errors": {},
    }

    for tool_name, fn in available_tools.items():
        if tool_name == "schedule_loads" or tool_name in SKIP_IN_CONTEXT:
            continue
        try:
            res = _call_tool_safely(fn, region_name=region_name, hours=hours)
            context[tool_name] = res
            context["invoked_tools"].append(tool_name)
        except Exception as exc:
            context["tool_errors"][tool_name] = str(exc)

    weather_ctx = context.get("fetch_weather")
    if not isinstance(weather_ctx, dict):
        weather_ctx = context.get("read_weather")
    context["active_weather"] = weather_ctx

    schedule_fn = available_tools.get("schedule_loads")
    build_req_fn = available_tools.get("build_requests")
    to_cmd_fn = available_tools.get("to_control_commands")
    tariff_ctx = context.get("read_tariff_loads")
    sys_ctx = context.get("read_system_state")

    if callable(schedule_fn) and callable(build_req_fn) and isinstance(tariff_ctx, dict):
        try:
            loads_catalog = tariff_ctx.get("loads") or []
            reqs = build_req_fn(loads_catalog)
            pv_steps = _build_pv_steps_from_weather(weather_ctx)
            tariff_hourly = _build_tariff_hourly(tariff_ctx)
            base_load = float(sys_ctx.get("total_load_kw", 6.5)) if isinstance(sys_ctx, dict) else 6.5
            sched_res = schedule_fn(reqs, pv_steps, tariff_hourly, base_load_kw=base_load)
            context["load_schedule"] = sched_res
            context["invoked_tools"].append("schedule_loads")
            if callable(to_cmd_fn):
                context["proposed_load_commands"] = to_cmd_fn(sched_res)
                context["invoked_tools"].append("to_control_commands")
        except Exception as exc:
            context["tool_errors"]["schedule_loads"] = str(exc)

    return context


def _compact_context_for_prompt(context: dict[str, Any]) -> dict[str, Any]:
    weather = context.get("active_weather") or context.get("read_weather")
    compact_weather: Any = weather
    if isinstance(weather, dict):
        forecast = weather.get("forecast") or []
        compact_weather = {
            "region": weather.get("region"),
            "forecast": forecast[: min(len(forecast), int(context.get("hours", 12)))],
        }

    return {
        "region_name": context.get("region_name"),
        "hours": context.get("hours"),
        "invoked_tools": context.get("invoked_tools"),
        "tool_errors": context.get("tool_errors"),
        "weather": compact_weather,
        "system_state": context.get("read_system_state"),
        "inverter_state": context.get("read_inverter_state"),
        "tariff_and_loads": context.get("read_tariff_loads"),
        "load_schedule": context.get("load_schedule"),
        "proposed_load_commands": context.get("proposed_load_commands"),
    }


def _call_gemini(
    client: genai.Client,
    prompt: str,
    model: str,
    temperature: float,
    system_instruction: str | None = SYSTEM_INSTRUCTION,
    max_retries: int = 3,
) -> str:
    last_error: Exception | None = None
    cfg = types.GenerateContentConfig(
        temperature=temperature,
        system_instruction=system_instruction,
    )
    for attempt in range(max_retries):
        try:
            response = client.models.generate_content(
                model=model,
                contents=prompt,
                config=cfg,
            )
            if response.text and response.text.strip():
                return response.text.strip()
            raise RuntimeError("Gemini returned an empty response.")
        except errors.ServerError as exc:
            last_error = exc
            if exc.code == 503 and attempt < max_retries - 1:
                wait_seconds = 2 * (attempt + 1)
                print(f"Server temporarily busy (503). Retrying in {wait_seconds} seconds...")
                time.sleep(wait_seconds)
                continue
            raise
        except errors.ClientError as exc:
            last_error = exc
            if exc.code == 429 and attempt < max_retries - 1:
                wait_seconds = 32
                print(f"Rate limit reached (429). Waiting {wait_seconds}s before retry...")
                time.sleep(wait_seconds)
                continue
            raise

    if last_error:
        raise last_error
    raise RuntimeError("Failed to get a response from Gemini.")


def generate_plan(
    client: genai.Client,
    goal: str,
    context: dict[str, Any],
    model: str = DEFAULT_MODEL,
) -> str:
    compact_ctx = _compact_context_for_prompt(context)
    prompt = f"""You are ApexIV Solar Agent, a solar and battery energy planning assistant.
Goal: {goal}
Region: {context.get("region_name", "amman")}
Horizon (hours): {context.get("hours", 12)}

Tool data:
{json.dumps(compact_ctx, ensure_ascii=False, separators=(",", ":"), default=str)}

First check whether the goal / custom user scenario contains any energy, solar, battery, inverter, weather, load scheduling, or electricity tariff terms or intents (case-insensitively, even inside longer sentences or extra words).
If unrelated to energy/system planning (such as names, greetings, or random chat): politely decline generating a plan and ask for relevant solar, battery, load, or tariff inputs instead of generating a plan.
Otherwise, write a clear, concise, and practical plan in plain English (no markdown tables) covering:
1. Current weather/solar status (explicitly reflecting the weather tools output), battery SOC, inverter status/mode, and active/deferrable loads.
2. Hour-by-hour actions and load schedule for battery charging/discharging, grid import, and deferrable loads.
3. Safety and cost-saving recommendations, plus any tool errors if present.
"""
    return _call_gemini(client=client, prompt=prompt, model=model, temperature=0.3)


def plan_for_ui(goal: str, region_name: str = "amman", hours: int = 12, model: str = DEFAULT_MODEL) -> dict[str, Any]:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError(f"GEMINI_API_KEY was not found in {PROJECT_ROOT / '.env'}")

    client = genai.Client(api_key=api_key)
    available_tools = discover_tools()
    context = gather_context(region_name=region_name, hours=hours, available_tools=available_tools)
    plan_text = generate_plan(client=client, goal=goal, context=context, model=model)
    return {
        "plan": plan_text,
        "invoked_tools": context.get("invoked_tools", []),
        "tool_errors": context.get("tool_errors", {}),
        "context": context,
    }


def edit_plan_interactive(current_plan: str) -> str:
    print("\n--- Edit Plan ---")
    feedback = input("Enter your note or modification (or press Enter to keep as is): ").strip()
    if not feedback:
        return current_plan
    return f"{current_plan}\n\n[User Edit]: {feedback}"


def execute_approved_plan(
    client: genai.Client,
    approved_plan: str,
    context: dict[str, Any],
    available_tools: dict[str, Callable[..., Any]],
    model: str = DEFAULT_MODEL,
) -> tuple[str, list[dict[str, Any]]]:
    executed_commands: list[dict[str, Any]] = []
    proposed_cmds = context.get("proposed_load_commands") or []

    control_tool_cls = available_tools.get("ControlTool")
    approval_handler = available_tools.get("cli_approval_handler")

    if callable(control_tool_cls) and isinstance(proposed_cmds, list) and proposed_cmds:
        audit_path = PROJECT_ROOT / "data" / "control_audit.jsonl"
        ctrl = control_tool_cls(
            approval_handler=approval_handler if callable(approval_handler) else None,
            audit_log=audit_path,
        )
        for cmd in proposed_cmds:
            out = ctrl.execute_control_command(
                command=cmd.get("command", "schedule_load"),
                target=cmd.get("target", "load"),
                value=cmd.get("value"),
                reason=cmd.get("reason", "Scheduled via solar agent"),
            )
            executed_commands.append(out)

    summary_prompt = f"""The user approved the following plan:
{approved_plan}

Control command execution results:
{json.dumps(executed_commands, ensure_ascii=False, separators=(",", ":"), default=str)}

Write a short, clear final confirmation in plain English summarizing what is approved and executed.
"""
    summary = _call_gemini(client=client, prompt=summary_prompt, model=model, temperature=0.2)
    return summary, executed_commands


def save_decision_log(
    goal: str,
    decision: str,
    plan: str,
    output: str,
    executed_commands: list[dict[str, Any]] | None = None,
) -> Path:
    log_dir = PROJECT_ROOT / "data"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "last_plan_decision.json"
    payload = {
        "goal": goal,
        "decision": decision,
        "plan": plan,
        "output": output,
        "executed_commands": executed_commands or [],
    }
    log_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return log_file


def run_agent(goal: str, region_name: str = "amman", hours: int = 12, model: str = DEFAULT_MODEL) -> None:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError(
            f"GEMINI_API_KEY was not found. Make sure it is saved in {PROJECT_ROOT / '.env'}"
        )

    client = genai.Client(api_key=api_key)
    available_tools = discover_tools()
    context = gather_context(region_name=region_name, hours=hours, available_tools=available_tools)

    current_plan = generate_plan(client=client, goal=goal, context=context, model=model)

    while True:
        print("\n================ Proposed Plan ================")
        print(current_plan)
        print("===============================================")
        choice = input("Approve plan? (y = approve / n = reject / edit = modify): ").strip().lower()

        if choice in ("y", "yes"):
            final_output, executed_cmds = execute_approved_plan(
                client=client,
                approved_plan=current_plan,
                context=context,
                available_tools=available_tools,
                model=model,
            )
            log_path = save_decision_log(
                goal=goal,
                decision="approved",
                plan=current_plan,
                output=final_output,
                executed_commands=executed_cmds,
            )
            print("\n--- Final Output ---")
            print(final_output)
            print(f"\nDecision log saved to: {log_path}")
            break

        if choice in ("n", "no"):
            log_path = save_decision_log(
                goal=goal,
                decision="rejected",
                plan=current_plan,
                output="Plan was rejected by the user and not executed.",
            )
            print(f"\nPlan rejected. Decision log saved to: {log_path}")
            break

        if choice == "edit":
            current_plan = edit_plan_interactive(current_plan)
        else:
            print("Please enter one of: y, n, or edit")


if __name__ == "__main__":
    default_goal = "Optimize solar energy usage, battery charging, and load costs over the next 12 hours."
    run_agent(goal=default_goal, region_name="amman", hours=12)