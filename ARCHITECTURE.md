# ResQ AI architecture

Citizen report (Egyptian Arabic) → Draft extraction → Operator review → Intake Agent → Risk Assessment Agent → Resource Agent → Planning Agent → Supervisor Agent → Human approval/edit/reject.

The standalone web client uses HTML, CSS, JavaScript, and Leaflet. FastAPI serves the client and validates report drafts, persistence, resource changes, and supervisor decisions on the same origin. The web client and the existing Streamlit adapter share the engine and revision-checked SQLite operation store.

The five specialist nodes share one workflow state through LangGraph when installed. A sequential fallback runs the same nodes for local testing when LangGraph is not installed.

- Intake: Egyptian Arabic rules with optional Gemini extraction. Exact counts and explicit negation from the text take precedence over model estimates. The intake node preserves operator-reviewed fields during replanning.
- Risk: deterministic, explainable score and Critical/High/Medium/Low priority.
- Resource: synthetic fleet and hospital availability, capacities, and Cairo distance checks.
- Planning: priority-first allocation, then nearest available compatible unit; ambulance capacity is modelled as two patients per unit; hospital beds are reserved without exceeding the demo capacity. Unclassified reports and reports without a known Cairo area wait for review.
- Supervisor: independently audits duplicate unit IDs, existence, availability, type compatibility, and unmet needs.
- Human decision: edits are re-audited; approval/rejection is logged. It never triggers real dispatch.

All fleet coordinates, hospital capacities and ETA estimates are synthetic demonstration data. This is not a live emergency response system.
