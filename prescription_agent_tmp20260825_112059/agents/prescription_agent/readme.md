# Clinical Rx Coordinator (ePA) & BigQuery MCP Agent

This directory contains an educational example demonstrating how to build, orchestrate, and simulate clinical rx coordinator agents using the **Google Agent Development Kit (ADK)** and **Model Context Protocol (MCP)**. It implements an ePA (Electronic Prior Authorization) routing system utilizing a managed BigQuery MCP server and aligned data models.

---

## 🗺️ System Structure

### 1. Hierarchical Architecture (Parent-Child Topology)

This diagram shows the static organizational hierarchy where the parent (`rx_coordinator`) registers the sub-agent (`epa_specialist`) as a tool via ADK's `AgentTool` wrapper:

![Hierarchical Architecture Diagram](media/prescription_agent_structure.png)

## 🏗️ Architectural Overview

The agent system is built using two cooperating agents, each specialized in a specific domain of the prescription cycle:

### 1. Rx Coordinator (Parent Agent)
- **Role**: Coordinates the overall medication prescription process.
- **Responsibility**: Inspects requests, queries clinical registries and formulary guidelines in BigQuery via a managed BigQuery MCP server, determines if prior authorization (ePA) is required, delegates authorizations to the `epa_specialist` sub-agent when needed, and routes the final clean prescription.
- **Allowed Tools**:
  - `AgentTool(epa_specialist)` (Allows delegating complex prior authorization tasks to the sub-agent)
  - `query_bigquery_mcp` (Queries clinical databases on Google Cloud BigQuery via MCP)
  - `route_to_pharmacy` (Sends the final prescription to CertiPrescribe)

### 2. ePA Specialist (Sub-Agent)
- **Role**: A highly specialized administrative health-tech assistant.
- **Responsibility**: Obtans matching prior authorization approval forms, extracts clinical variables directly from the patient's Electronic Health Record (EHR) chart, compiles the ePA packet, and returns the approved Auth ID.
- **Allowed Tools**:
  - `fetch_insurance_form_via_certiprescribe_api`
  - `scan_patient_chart_for_answers`
  - `submit_completed_epa_packet`

---

## 🗄️ BigQuery Setup & Managed MCP Server

This agent includes a complete setup directory (`setup/`) containing standard BigQuery SQL DDL and a helper setup script to initialize clinical data tables on Google Cloud BigQuery:

- **SQL Schema Script**: [prescription_agent/setup/bigquery_setup.sql](file:///Users/rodrigomm/source-agy/ai-in-5-days/prescription_agent/setup/bigquery_setup.sql)
  - Creates a dataset `clinical_ops_dataset` (if run live) and defines two tables:
    1. `formulary_rules`: stores rules, coverage tiers, PA necessity, and preferred alternatives for drugs.
    2. `prior_auth_history`: logs previous prior-authorization statuses and denial details.
  - Seeds sample records for patients and medications (e.g. `Ozempic`, `Metformin`, `Wegovy`).
- **Python Setup Utility**: [prescription_agent/setup/setup_bigquery.py](file:///Users/rodrigomm/source-agy/ai-in-5-days/prescription_agent/setup/setup_bigquery.py)
  - Uses the official `google-cloud-bigquery` library to programmatically create the dataset and tables on GCP using the credentials in your environment.

### Tool: `query_bigquery_mcp`
When integrated with a managed BigQuery MCP server, the `rx_coordinator` executes specific database queries to extract formulary guidelines and historical prior-authorization records. In the simulation, this tool retrieves rules indicating whether the selected medication requires prior authorization. For example:
- **Ozempic**: Requires step-therapy and prior authorization; triggers the `epa_specialist` sub-agent.
- **Metformin**: Approved as a Tier 1 Preferred Generic; bypasses prior-authorization steps entirely and routes directly to the pharmacy.

---

## 📋 The Rationale Behind Classes, Input, and Output Schemas

In ADK, defining explicit Pydantic `BaseModel` classes for every agent's `input_schema` and `output_schema` is a core design standard rather than an optional setting. This design decision serves several crucial purposes:

### 1. Sub-Agent Parameter Validation & Safety Guarantees
When delegating complex tasks to child agents via `AgentTool(sub_agent)`, the parent agent relies on the sub-agent's `input_schema` to guarantee parameter-binding safety:
- The parent LLM is structurally constrained (via JSON Schema or Gemini Structured Outputs) to populate exactly the fields expected by the child (e.g., `patient_id`, `medication`, and `pharmacy_id`).
- This prevents parameters from being lost, misspelled, or hallucinated during delegation.

### 2. Guardrails Against LLM Hallucinations
Clinical transactions require strict schema adherence. By assigning Pydantic schemas to agents:
- The underlying LLM is structurally constrained (via JSON Schema or Gemini Structured Outputs) to return data matching the class definition exactly.
- This prevents the LLM from fabricating field names, omitting key data (like the crucial `auth_id`), or returning unstructured conversational text.

### 3. Separation of Concerns & Safety
- **Encapsulation**: The `ePA Specialist` does not need to know how to route prescriptions to a pharmacy or manage delivery state. It only requires fields pertaining to authorization.
- **Reduced Context Load**: Giving each agent isolated inputs and outputs reduces the context window size, ensuring faster inference speeds and higher accuracy in tool utilization.

---

## 🏃 How to Run the System

### Run the Simulation (Mock Mode)
To run a complete console trace demonstrating BigQuery MCP lookup, conditional bypasses, and hierarchical delegation, run:
```bash
PYTHONPATH=. .venv/bin/python3 prescription_agent/demo.py
```

### Run with Live LLMs (Production Mode)
To launch the interactive ADK developer environment running real LLMs:
1. Verify `google-adk` is installed.
2. Authenticate with Google Cloud:
   ```bash
   gcloud auth login --update-adc
   ```
3. Set your target project in a `.env` file:
   ```bash
   GOOGLE_CLOUD_PROJECT=your-google-cloud-project-id
   ```
4. Start the ADK local dev server:
   ```bash
   adk dev prescription_agent
   ```
