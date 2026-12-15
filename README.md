# ☀️ Apexiv Solar Agent — Solar Energy Optimization & Management Agent

> **Submitted for RoboCraft V2.0.0 — Phase Two (Working Prototype / MVP)**  
> **Organized by:** IEEE RAS Student Branch – Faculty of Information Technology, Jadara University (part of Innovate Jadara Conference 2026)

---

## 🔗 Quick Links
* **Live Application:** [Apexiv Solar Agent on Streamlit](https://apexiv-solar-agent-nucadtbkwycbng8rfkf2pa.streamlit.app/)
* **Prototype Status:** Working MVP featuring autonomous goal decomposition, real external tool invocations, and a Human-in-the-Loop (HITL) approval checkpoint.

---

## 💡 Overview
**Apexiv Solar Agent** is an autonomous AI agent designed to analyze, manage, and optimize solar energy performance by geographic region. It receives a user goal, breaks it down into actionable steps, invokes real external tools to process regional/energy data and run simulations, and pauses at a **Human-in-the-Loop (HITL)** checkpoint so a human reviewer can inspect and approve proposed actions before execution.

---

## 🏗️ Repository Structure

```text
├── agent/              # Core agent logic, goal planning, and execution flow
├── data/               # Datasets used for analysis and simulation (open / synthetic data compliant with competition rules)
├── tools/              # Real external tools for simulation execution, data retrieval, and state updates
├── app.py              # Interactive Streamlit UI (including region selection, keyword filtering, and HITL controls)
├── requirements.txt    # Python dependencies required to run the project
└── README.md           # Setup guide, usage instructions, and test scenarios
