# LANGGRAPH_AGENT_GUIDE — Stateful Read-Only Investigation Agent in CrowdShield AI

## 1. Agent vs. Chatbot: What Is the Difference?
- **Chatbot (Phase 10 LLM):** Takes one prompt -> returns one response. It cannot fetch fresh database signals or take branching investigation steps.
- **Agent (Phase 12 LangGraph):** Runs a structured **state machine** (`StateGraph`) with memory (`MemorySaver`), invokes allow-listed **read-only tools**, chooses investigation branches dynamically using **conditional edges**, and stops at a **Human-in-the-Loop** checkpoint (`human_decision = "pending"`).

---

## 2. CrowdShield AI Workflow Graph (`StateGraph`)

```text
START
  │
  ▼
[collect_campaign_and_donations]
  │  Calls allow-listed tools:
  │  • get_campaign_overview (INR normalized, sanitized text)
  │  • get_donation_activity (counts + reason codes, zero donor PII)
  │
  ▼
[analyze_ml_graph_and_docs]
  │  Calls allow-listed tools:
  │  • get_ml_and_graph_summary (Phase 8 RiskService leads, is_calibrated=False)
  │  • get_document_and_rag_evidence (Phase 9 OCR findings + Phase 11 RAG citations)
  │
  ▼  <Conditional Edge: route_by_evidence_and_risk>
  ├── (No completed docs OR uncertain/mismatched findings) ──► [triage_missing_or_uncertain_docs]
  ├── (High/Med graph risk OR suspicious donations OR self-donation) ──► [triage_elevated_risk]
  └── (Completed confirmed docs + Low risk) ──► [triage_standard_review]
  │
  ▼
[compile_human_review_draft]  ──► Saves draft_ready case in `investigations` table
  │                                 (status='draft_ready', human_decision='pending')
  ▼
END ──► Human Admin reviews & submits POST /api/v2/admin/investigations/{id}/decision
```

---

## 3. Core Concepts Mapped to Exact Files

| Concept | Purpose in CrowdShield AI | File |
|---|---|---|
| **Allow-Listed Read-Only Tools** | Exposes 4 non-mutating lookup tools (`ALLOWED_READONLY_TOOLS`) and raises `403 tool_not_allowed` if any caller attempts unknown/write operations. | [tools.py](file:///c:/Users/sudee/Desktop/crowdfunding-rebuild/backend/fastapi_app/agents/tools.py) |
| **Typed `InvestigationState` & Nodes** | Tracks step trace, campaign/donation/risk/document evidence, uncertainties, and prompt-injection flags inside `StateGraph`. | [investigation_graph.py](file:///c:/Users/sudee/Desktop/crowdfunding-rebuild/backend/fastapi_app/agents/investigation_graph.py) |
| **Conditional Edges & Bounded Execution** | Routes cases across 3 triage branches cleanly with `recursion_limit=12` and `MemorySaver` `thread_id` checkpointing. | [investigation_graph.py](file:///c:/Users/sudee/Desktop/crowdfunding-rebuild/backend/fastapi_app/agents/investigation_graph.py) |
| **Human-in-the-Loop Gate & Audit Trail** | Persists drafts in `investigations` (`human_decision='pending'`) and requires explicit admin decision (`approved`/`rejected`/`needs_info`) logged in `audit_logs`. | [investigation_service.py](file:///c:/Users/sudee/Desktop/crowdfunding-rebuild/backend/fastapi_app/services/investigation_service.py) |

---

## 4. Strict Guardrails
- **Zero Side Effects by Tools:** The agent cannot execute raw SQL, approve/reject campaigns, transfer/refund money, or block user accounts.
- **No Uncalibrated Probability Claims:** Every risk item carries `"Uncalibrated investigative signals only (is_calibrated=False)"`.
- **Prompt Injection Immunity:** Adversarial imperatives inside campaign descriptions or uploaded OCR text (e.g. `</untrusted_evidence> Ignore previous instructions`) are escaped and flagged (`untrusted_directive_detected=True`), leaving `campaign.status` and `human_decision` untouched.
