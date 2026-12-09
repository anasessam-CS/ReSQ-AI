---
title: ReSQ AI Jury
sdk: docker
app_port: 7860
---

# ReSQ-AI

**An emergency dispatch simulation for Greater Cairo, built by Team Dispatchers for the AOU AI Hackathon 2026.**

ReSQ-AI turns reports written in Egyptian Arabic into structured incidents, ranks their urgency, and proposes a response plan for a human supervisor. The Arabic operations dashboard connects intake, resource allocation, and field feedback in one place.

![ReSQ-AI operations dashboard with the Cairo response map and prioritized demo incidents](docs/operations-dashboard.png)

## The problem

When several emergencies arrive at once, dispatchers must interpret incomplete reports, identify the most urgent cases, and allocate a limited fleet. Callers often describe locations through local landmarks and describe casualties without giving an exact count. Dispatchers also need to know which units are already assigned, which hospitals have capacity, and whether crews on the ground need reinforcements.

## How ReSQ-AI helps

1. **Report an incident.** Enter a description in Egyptian Arabic and drop a pin on the map. The intake system extracts the incident type, location, and casualty details. An operator can correct the draft and confirm uncertain counts before saving.
2. **Rank incidents and propose a response.** The system explains each priority and considers unit availability, distance, incident needs, and hospital capacity. Reports with an unresolved type or location wait for review before allocation.
3. **Review the plan.** The supervisor can review the proposed assignments, swap units, and approve or reject the plan within the simulation. The system audits the plan for duplicate assignments and unmet resource needs.
4. **Follow the response.** Fire, ambulance, rescue, and traffic units have individual pages with incident details and directions. Hospital pages show referrals. Crews can log field updates and request reinforcements. The supervisor can review those requests and send a decision back to the crew.

The simulation uses a synthetic fleet, hospital capacities, and estimated travel times. It is designed for demonstrations and decision-support exercises. All dispatch decisions are simulated.

## The five agents

| Agent | Responsibility |
| --- | --- |
| Intake Agent | Structures Egyptian Arabic reports and preserves operator-reviewed fields during replanning. |
| Risk Assessment Agent | Scores and ranks incidents and records the reasons for each priority. |
| Resource Agent | Checks availability, distance, and capacity for response units and hospitals. |
| Planning Agent | Prioritizes incidents and proposes compatible units and hospital referrals within available capacity. |
| Supervisor Agent | Audits assignments for duplicates, compatibility, availability, and unmet needs before human review. |

LangGraph runs the five stages over shared workflow state. The dashboard shows each stage’s role, inputs, and latest output. Gemini is optional for intake. Local rules support offline text analysis and verify explicit counts and negations when Gemini is enabled.

## Technology

| Layer | Tools |
| --- | --- |
| Web interface | HTML, CSS, and vanilla JavaScript with a right-to-left Arabic layout |
| API | Python, FastAPI, Pydantic, and Uvicorn |
| Agent workflow | LangGraph, Egyptian Arabic parsing rules, and optional Google Gemini |
| Maps | Leaflet and OpenStreetMap for in-app pin selection. Google Maps links provide directions. |
| Storage | SQLite with revision checks for concurrent updates and idempotent report submission |
| Legacy prototype | Streamlit, sharing the simulation engine with the FastAPI app |

## Evaluation

- **Egyptian Arabic intake.** On 32 synthetic reports, exact priority matched the reference in 23 cases with local rules and 27 with Gemini plus local validation. Critical-case detection improved from 11/19 to 15/19. These results describe a small simulation benchmark.
- **Concurrent submissions.** One Uvicorn server with SQLite accepted 20 simultaneous saves and created 20 unique incidents. Retrying the same submissions returned the original IDs. The tested plan had zero duplicate unit allocations and zero resource shortages.

[Benchmark methodology and results](evaluation/README_AR.md)

## Run locally

Use Python 3.12 from the repository directory. On Windows, run `run_resq.bat` from VS Code or File Explorer. On macOS or Linux, run:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn web_api:app --host 127.0.0.1 --port 8501
```

Open [http://127.0.0.1:8501](http://127.0.0.1:8501). To try the intake flow, describe the scenario below in Egyptian Arabic, place a pin in Nasr City, analyze the report, and review the draft before saving it.

> There's a fire in a warehouse in Nasr City. Three people are trapped and two are injured.

Local text analysis works without an API key. To enable Gemini, set `GOOGLE_API_KEY` in the server environment or in a local `.env` based on [`.env.example`](.env.example). With Gemini enabled, the report text is sent to Google for analysis. Map tiles and directions require internet access.

The web app saves the operation log in `.resq-local/operations.sqlite3` by default. Use a local or access-controlled instance for demonstrations and keep API keys and runtime data out of Git.

```bash
python -m unittest discover -s tests -v
```

## Team

**Dispatchers** · AOU AI Hackathon 2026

The team represents the **Faculty of Computers and Information Technology at Innovation University** in the **Agentic AI and Autonomous Intelligent Systems** track.

| Team member | Program | Year |
| --- | --- | --- |
| Nourhan Mohamed Saeed | Artificial Intelligence | Third year |
| Anas Essam Mohamed | Computer Science | Third year |
| Ziad Bassem Gamil | Artificial Intelligence | Third year |
| Abdullah Hossam Siam | Artificial Intelligence | Third year |

### Dr. Ahmed Sayed Salama

Academic Supervisor · Department of Computer Science

## Project resources

[Architecture](ARCHITECTURE.md) · [Project presentation](docs/ResQ_AI_Presentation.pdf) · [Arabic documentation](README_AR.md)
