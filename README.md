# ☀️ ApexIV Solar Agent — Solar Energy Optimization \& Management Agent

> \*\*Submitted for RoboCraft V2.0.0 — Phase Two (Working Prototype / MVP)\*\*  
> \*\*Organized by:\*\* IEEE RAS Student Branch – Faculty of Information Technology, Jadara University (part of Innovate Jadara Conference 2026)

\---

## 🔗 Quick Links

* **Live Application:** [Apexiv Solar Agent on Streamlit](https://apexiv-solar-agent-nucadtbkwycbng8rfkf2pa.streamlit.app/)
* **Prototype Status:** Working MVP featuring autonomous goal decomposition, real external tool invocations, and a Human-in-the-Loop (HITL) approval checkpoint.

\---

## 💡 Overview

**Apexiv Solar Agent** is an autonomous AI agent designed to analyze, manage, and optimize solar energy performance by geographic region. It receives a user goal, breaks it down into actionable steps, invokes real external tools to process regional/energy data and run simulations, and pauses at a **Human-in-the-Loop (HITL)** checkpoint so a human reviewer can inspect and approve proposed actions before execution.

\---

## 🏗️ Repository Structure

```text
├── agent/              # Core agent logic, goal planning, and execution flow
├── data/               # Mostly open/official reference datasets plus Python-simulated load \& battery files
├── tools/              # Real external tools (e.g., fetch\_weather.py, simulate\_loads\_battery.py, state updates)
├── app.py              # Interactive Streamlit UI (region selection, energy keyword filtering, and HITL controls)
├── requirements.txt    # Python dependencies required to run the project
└── README.md           # Setup guide, usage instructions, test scenarios, and data sources statement
```

🧪 Reviewer Guide: Golden Test Case \& Sample Inputs

Judges and reviewers are encouraged to start with the **Golden Test Case** below to verify the full end-to-end agent workflow.

### ✅ Recommended Golden Test Case

* **Region Selector:** Choose a target region from the Streamlit sidebar (e.g., `Irbid / Northern Jordan` or any available region option).
* **Sample Goal / Prompt:**

> \*"Analyze expected solar generation efficiency in the selected region over the next 24 hours, propose a panel angle and load-balancing adjustment plan to maximize output and reduce losses, and prepare the state report for execution."\*

#### End-to-End Execution Flow

1. **Autonomous Step Breakdown:** The agent decomposes the goal into sub-steps (inspect region \& energy context -> run simulation tool -> evaluate output/losses -> formulate recommended adjustment).
2. **Real External Tool Calls:** The agent invokes real tools under `tools/` to fetch weather/solar data and run simulations rather than relying on hardcoded mock outputs.
3. **Human-in-the-Loop (HITL) Checkpoint:** The agent pauses before finalizing execution and presents the proposed decision summary and expected impact, waiting for explicit human **Approve** or **Reject/Modify** action.
4. **Verifiable Action \& State Update:** Upon approval, the agent executes the action and updates the dashboard state reporting outside the chat message alone.

\---

### 🔄 Additional Test Inputs (For Fast-Track Verification)

|Scenario|Suggested Input|Expected Agent Behavior|
|-|-|-|
|**Scenario 1: Weather \& Dust Drop**|*"Expected solar irradiance is dropping today with increased dust levels. What adjustment do you recommend to minimize generation loss?"*|Re-evaluates efficiency under updated conditions, proposes a mitigation/adjustment action, and pauses at HITL for approval.|
|**Scenario 2: Keyword Filtering**|Use the energy keyword filter and search for *"battery storage \& peak load"*|Filters relevant energy context for the selected region and generates a targeted recommendation.|
|**Scenario 3: Unexpected / Edge Input**|Enter an off-topic prompt or incomplete parameters|Handles the unexpected input gracefully without crashing and guides the user back to valid solar operations.|

\---

## 📊 Data Sources Statement

Most of the project data relies on open and official reference sources, complemented by a synthetic simulation dataset generated via Python. **No real personal data of identifiable individuals is used anywhere in the project.**

|Data Category|Classification|Source / Files|Details \& Privacy|
|-|-|-|-|
|Weather \& Solar Irradiance|Official Open Data|Open-Meteo API<br>`tools/fetch\_weather.py`|Solar irradiance, cloud cover, and temperature for Jordan. No personal data.|
|Tariff \& Emissions|Official / Reference Data|EMRC, MEMR, JEPCO, Ember (2024), IRENA<br>`data/jordan\_tou\_tariff.json`|Time-of-Use (ToU) periods and emission factor (`0.53` kg CO2e/kWh). No personal data.|
|Loads, Battery \& Generation|Simulated / Synthetic Data|Python Simulator<br>`tools/simulate\_loads\_battery.py`<br>`data/simulated\_30d\_15m\_loads\_battery.json`<br>`data/simulated\_30d\_15m\_loads\_battery.csv`|30-day simulation at 15-minute intervals (2,880 readings) covering irrigation, cooling, lighting, and battery (`20–30 kW`). Fully synthetic; no personal data.|

\---

## 👥 Team \& Competition Info

* **Team:** Apexiv Team
* **Competition:** RoboCraft V2.0.0 — AI Agents \& Automation Track
* **Host:** IEEE RAS Student Chapter – Faculty of Information Technology, Jadara University

