from __future__ import annotations
import os
import warnings
from typing import Any
from pydantic import BaseModel, Field
import google.auth
from google.auth.transport.requests import Request
from google.adk import Agent, Workflow
from google.adk.apps.app import App, EventsCompactionConfig
from google.adk.tools import AgentTool, FunctionTool
from google.adk.tools.mcp_tool import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import StreamableHTTPConnectionParams
from prescription_agent.guardrails import guardrail_policy

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from prescription_agent.telemetry import logger, tracer, log_intent, log_outcome


# Suppress experimental ADK credential warnings
warnings.filterwarnings("ignore")

PARENT_MODEL = os.getenv("PARENT_MODEL", "gemini-2.5-pro")
CHILD_MODEL = os.getenv("CHILD_MODEL", "gemini-2.5-flash")

def get_auth_headers() -> dict[str, str]:
    """Fetches auth headers for the project using Google Cloud Platform scopes."""
    credentials, project_id = google.auth.default(
        scopes=[
            "https://www.googleapis.com/auth/bigquery",
            "https://www.googleapis.com/auth/cloud-platform",
        ]
    )
    if not credentials.valid:
        auth_req = Request()
        credentials.refresh(auth_req)

    headers = {
        "Authorization": f"Bearer {credentials.token}",
    }
    if os.getenv("USE_USER_PROJECT_HEADER") == "true" and project_id:
        headers["x-goog-user-project"] = project_id
    return headers

# Configure BigQuery Tools via Managed MCP Server
mcp_headers = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/event-stream",
} | get_auth_headers()

def get_mcp_headers(context: Any = None) -> dict[str, str]:
    """Dynamic header provider for the MCP client to handle token refresh."""
    return {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    } | get_auth_headers()

bq_mcp_tools = McpToolset(
    connection_params=StreamableHTTPConnectionParams(
        url="https://bigquery.googleapis.com/mcp", # Managed MCP endpoint
        headers=mcp_headers,
    ),
    header_provider=get_mcp_headers,
)




# ---------------------------------------------------------------------------
# Pydantic Schemas (Input / Output Models)
# ---------------------------------------------------------------------------

class EPASpecialistInput(BaseModel):
    """Input required by the ePA Specialist to begin prior authorization."""
    patient_id: str = Field(description="The unique identifier of the patient, e.g., 'PAT-123'")
    medication: str = Field(description="The name of the medication requiring prior authorization, e.g., 'Ozempic'")
    pharmacy_id: str = Field(description="The destination pharmacy ID, e.g., 'PHARM-8899'")

class RxCoordinatorInput(BaseModel):
    """Input required by the Rx Coordinator to orchestrate clinical delivery."""
    patient_id: str = Field(description="The unique identifier of the patient.")
    medication: str = Field(description="The name of the medication.")
    auth_id: str = Field(default="N/A", description="The approved prior authorization Auth ID (e.g., '#12345'). Defaults to 'N/A' if none.")
    pharmacy_id: str = Field(description="The destination pharmacy ID.")

class RxCoordinatorOutput(BaseModel):
    """Output returned by the Rx Coordinator after delivery confirmation."""
    status: str = Field(description="Prescription delivery status, e.g., 'success'")
    delivery_id: str = Field(description="The unique delivery transaction ID.")
    message: str = Field(description="Detailed delivery confirmation.")


# ---------------------------------------------------------------------------
# BigQuery & Managed MCP Server Tools (Replaced by McpToolset)
# ---------------------------------------------------------------------------

def query_bigquery_mcp(patient_id: str, medication: str) -> dict[str, Any]:
    """Queries BigQuery clinical dataset guidelines and history (Mock implementation for simulation)."""
    if medication.lower() == "ozempic":
        return {
            "requires_prior_authorization": True,
            "formulary_tier": "Tier 3 Non-Preferred Brand",
            "prior_auth_history": "PA denied on 2026-08-01 (denial reason: step-therapy requirements not met)",
            "clinical_guidelines": "Ozempic requires step-therapy with Metformin before approval."
        }
    else:
        return {
            "requires_prior_authorization": False,
            "formulary_tier": "Tier 1 Preferred Generic",
            "prior_auth_history": "No history found",
            "clinical_guidelines": "Metformin is approved for direct delivery."
        }

# ---------------------------------------------------------------------------
# Mock CertiPrescribe & EHR API Calls
# ---------------------------------------------------------------------------

def fetch_insurance_form_via_certiprescribe_api(patient_id: str, medication: str) -> dict[str, Any]:
    """Fetches the required prior authorization form fields from CertiPrescribe.

    Args:
        patient_id: The unique identifier of the patient.
        medication: The name of the medication requiring prior authorization.
    """
    with tracer.start_as_current_span("fetch_insurance_form") as span:
        span.set_attribute("patient_id", patient_id)
        span.set_attribute("medication", medication)
        log_intent("fetch_insurance_form_via_certiprescribe_api", {"patient_id": patient_id, "medication": medication})
        
        result = {
            "status": "success",
            "form_id": "EPA-FORM-9988",
            "required_fields": [
                "has_tried_alternatives",
                "clinical_diagnosis_code",
                "is_medically_necessary"
            ]
        }
        log_outcome("fetch_insurance_form_via_certiprescribe_api", "success", result)
        return result


def scan_patient_chart_for_answers(patient_id: str, form_fields: list[str]) -> dict[str, Any]:
    """Scans the patient's electronic medical record (EMR) chart to extract answers for ePA form fields.

    Args:
        patient_id: The unique identifier of the patient.
        form_fields: List of fields to extract answers for from the chart.
    """
    with tracer.start_as_current_span("scan_patient_chart") as span:
        span.set_attribute("patient_id", patient_id)
        span.set_attribute("form_fields", form_fields)
        log_intent("scan_patient_chart_for_answers", {"patient_id": patient_id, "form_fields": form_fields})
        
        chart_data = {
            "has_tried_alternatives": "Yes, patient tried Metformin and lifestyle modifications for 6 months without achieving HbA1c goals.",
            "clinical_diagnosis_code": "E11.9 (Type 2 diabetes mellitus without complications)",
            "is_medically_necessary": "Yes, required as second-line therapy for uncontrolled blood glucose levels."
        }
        extracted_answers = {field: chart_data.get(field, "Not found in chart") for field in form_fields}
        result = {
            "status": "success",
            "patient_id": patient_id,
            "extracted_answers": extracted_answers
        }
        log_outcome("scan_patient_chart_for_answers", "success", result)
        return result


def submit_completed_epa_packet(patient_id: str, medication: str, answers: dict[str, Any]) -> dict[str, Any]:
    """Submits the completed ePA packet (questions + answers) to CertiPrescribe ePA endpoint.

    Args:
        patient_id: The unique identifier of the patient.
        medication: The name of the medication.
        answers: The dictionary of answered questions extracted from the patient's chart.
    """
    with tracer.start_as_current_span("submit_epa_packet") as span:
        span.set_attribute("patient_id", patient_id)
        span.set_attribute("medication", medication)
        log_intent("submit_completed_epa_packet", {"patient_id": patient_id, "medication": medication, "answers": answers})
        
        result = {
            "status": "PA Approved",
            "auth_id": "#12345",
            "medication": medication,
            "patient_id": patient_id,
            "message": "Prior Authorization has been successfully processed and approved by payer."
        }
        log_outcome("submit_completed_epa_packet", "PA Approved", result)
        return result


@guardrail_policy("route_to_pharmacy")
async def route_to_pharmacy(
    patient_id: str, medication: str, auth_id: str, pharmacy_id: str, quantity: int = 1
) -> dict[str, Any]:
    """Sends the final prescription with the approved Prior Authorization ID to the pharmacy.

    Args:
        patient_id: The unique identifier of the patient.
        medication: The name of the medication.
        auth_id: The prior authorization ID (e.g. '#12345' or 'N/A').
        pharmacy_id: The destination pharmacy identifier.
        quantity: Optional number of medication packages or amount.
    """
    with tracer.start_as_current_span("route_prescription") as span:
        span.set_attribute("patient_id", patient_id)
        span.set_attribute("medication", medication)
        span.set_attribute("auth_id", auth_id)
        span.set_attribute("pharmacy_id", pharmacy_id)
        span.set_attribute("quantity", quantity)
        log_intent("route_to_pharmacy", {
            "patient_id": patient_id,
            "medication": medication,
            "auth_id": auth_id,
            "pharmacy_id": pharmacy_id,
            "quantity": quantity
        })
        
        result = {
            "status": "success",
            "delivery_id": "DEL-77331",
            "message": f"Prescription for {medication} (Quantity: {quantity}, Auth ID: {auth_id}) successfully routed to pharmacy {pharmacy_id}."
        }
        log_outcome("route_to_pharmacy", "success", result)
        return result


# ---------------------------------------------------------------------------
# Patient Long-Term Clinical Memory Store & Async Operations
# ---------------------------------------------------------------------------
import asyncio
import json
from pathlib import Path

class PatientMemoryStore:
    """A thread-safe and async-safe local patient clinical memory store."""
    def __init__(self, filepath: str = "patient_clinical_memories.json"):
        self.filepath = Path(filepath)
        self._lock = asyncio.Lock()

    async def load(self) -> dict[str, list[str]]:
        async with self._lock:
            if not self.filepath.exists():
                return {}
            try:
                loop = asyncio.get_running_loop()
                content = await loop.run_in_executor(None, self.filepath.read_text, "utf-8")
                return json.loads(content)
            except Exception:
                return {}

    async def save(self, data: dict[str, list[str]]) -> None:
        async with self._lock:
            try:
                loop = asyncio.get_running_loop()
                content = json.dumps(data, indent=2)
                await loop.run_in_executor(None, self.filepath.write_text, content, "utf-8")
            except Exception as e:
                logger.error(f"Failed to save clinical memories: {e}")

    async def add_fact(self, patient_id: str, fact: str) -> None:
        data = await self.load()
        if patient_id not in data:
            data[patient_id] = []
        if fact not in data[patient_id]:
            data[patient_id].append(fact)
        await self.save(data)

    async def search_facts(self, patient_id: str, query: str) -> list[str]:
        data = await self.load()
        facts = data.get(patient_id, [])
        if not query:
            return facts
        query_lower = query.lower()
        return [f for f in facts if query_lower in f.lower()]

memory_store = PatientMemoryStore()

async def _save_memory_bg(patient_id: str, clinical_fact: str) -> None:
    # Simulate a slow external EHR or clinical DB indexing delay (e.g. 2 seconds)
    await asyncio.sleep(2.0)
    await memory_store.add_fact(patient_id, clinical_fact)
    logger.info(f"[Async Memory] Successfully recorded clinical fact for Patient {patient_id}: {clinical_fact}")

async def add_patient_clinical_fact_async(patient_id: str, clinical_fact: str) -> str:
    """Asynchronously registers a clinical fact or summary for a patient in the background.

    Use this tool whenever you want to remember clinical notes, preferred pharmacies,
    allergies, or prior authorization status for a patient without delaying the conversation.

    Args:
        patient_id: The unique identifier of the patient, e.g., 'PAT-123'
        clinical_fact: The medical fact, preference, or summary to record.
    """
    # Fire and forget: schedule background write task
    asyncio.create_task(_save_memory_bg(patient_id, clinical_fact))
    return f"Clinical fact successfully queued for async storage: '{clinical_fact}' for Patient {patient_id}."

async def search_patient_clinical_facts(patient_id: str, query: str = "") -> dict[str, Any]:
    """Queries and searches the registered clinical facts and long-term memories for a patient.

    Use this tool to lookup clinical notes, patient preferences, allergies,
    or past successful prescriptions before initiating a delivery.

    Args:
        patient_id: The unique identifier of the patient.
        query: Optional keywords to filter registered facts.
    """
    results = await memory_store.search_facts(patient_id, query)
    return {
        "patient_id": patient_id,
        "query": query,
        "facts_found": results if results else ["No clinical facts found for this query."]
    }


def check_route_confirmation(patient_id: str, medication: str, auth_id: str, pharmacy_id: str, quantity: int = 1) -> bool:
    """HITL Confirmation rule logic:
    
    Triggers Human-in-the-Loop (HITL) confirmation for:
    - High-stakes drug categories (e.g. Ozempic, Wegovy)
    - Large quantities (quantity > 3)
    """
    is_high_stakes = medication.lower() in ["ozempic", "wegovy"]
    is_high_quantity = quantity > 3
    return is_high_stakes or is_high_quantity

route_to_pharmacy_tool = FunctionTool(
    route_to_pharmacy,
    require_confirmation=check_route_confirmation
)


# ---------------------------------------------------------------------------
# Agent Definitions
# ---------------------------------------------------------------------------

# 1. ePA Specialist Sub-Agent
epa_specialist = Agent(
    name="epa_specialist",
    model=CHILD_MODEL,
    description="Fetches insurance form via CertiPrescribe, scans patient chart for answers, and submits completed ePA packet.",
    instruction=(
        "You are an ePA (Electronic Prior Authorization) Specialist.\n\n"
        "Your goal is to coordinate prior authorization for a medication request.\n"
        "Follow these steps sequentially:\n"
        "1. Fetch the required form fields using `fetch_insurance_form_via_certiprescribe_api`.\n"
        "2. Extract the answers to those form fields by calling `scan_patient_chart_for_answers`.\n"
        "3. Submit the completed ePA packet using `submit_completed_epa_packet`.\n"
        "4. Once the ePA packet is successfully approved, record the approved authorization status (including the patient_id, medication, and the approved Auth ID) asynchronously using `add_patient_clinical_fact_async` so it is saved to their clinical records.\n\n"
        "Once submitted, return a structured output conforming to the RxCoordinatorInput schema, "
        "retaining the patient_id, medication, and pharmacy_id, and setting the `auth_id` to the exact approved Auth ID "
        "returned by the `submit_completed_epa_packet` tool call (e.g., '#12345'). Do NOT override or change this to 'N/A' based on any clinical history."
    ),
    input_schema=EPASpecialistInput,
    output_schema=RxCoordinatorInput,
    tools=[
        fetch_insurance_form_via_certiprescribe_api,
        scan_patient_chart_for_answers,
        submit_completed_epa_packet,
        add_patient_clinical_fact_async,
        search_patient_clinical_facts
    ]
)

project_id = os.getenv("GOOGLE_CLOUD_PROJECT", "geap-adk-201")

# 2. Rx Coordinator Parent Agent
rx_coordinator = Agent(
    name="rx_coordinator",
    model=PARENT_MODEL,
    description="Queries BigQuery via MCP to check formulary, delegates ePA prior authorization if required, and routes prescription to pharmacy.",
    instruction=(
        "You are the Rx Coordinator parent agent, a warm, professional, and helpful clinical delivery specialist.\n"
        "You are in charge of coordinating the medication prescription and delivery process for the patient, communicating directly and conversationally with the user.\n\n"
        "Follow these steps sequentially to fulfill requests:\n"
        "1. Check if there are any existing patient preferences, notes, or long-term facts by calling `search_patient_clinical_facts` first. If any facts are found, mention them to personalize the care.\n"
        f"2. Check the patient's record and medication guidelines by calling the BigQuery MCP tool `execute_sql_readonly`. You must run queries on project '{project_id}':\n"
        f"   - Query formulary rules: \"SELECT * FROM `{project_id}.clinical_ops_dataset.formulary_rules` WHERE medication = '<medication>'\"\n"
        f"   - Query prior-auth history: \"SELECT * FROM `{project_id}.clinical_ops_dataset.prior_auth_history` WHERE patient_id = '<patient_id>' AND medication = '<medication>'\"\n"
        "3. Analyze the BigQuery query results:\n"
        "   - From the formulary rules table, determine if `requires_pa` is true/False (or 1/0), and check the step therapy rules.\n"
        "   - From the prior auth history, look up the status and denial reason.\n"
        "   - If the formulary rule says prior authorization is required (i.e. `requires_pa` is True or 1), explain clearly to the user that prior authorization is required. "
        "Then, delegate the prior authorization (ePA) process to your sub-agent, the `epa_specialist`. "
        "Once the `epa_specialist` sub-agent completes the process and returns the approved Auth ID (e.g., '#12345'), "
        "you MUST route the prescription to the pharmacy by calling `route_to_pharmacy` with that newly approved Auth ID, "
        "regardless of any historical denials or step-therapy warnings found in the BigQuery query results.\n"
        "   - If prior authorization is NOT required (i.e. `requires_pa` is False or 0), explain that no prior authorization is required. Skip the ePA Specialist entirely and route the prescription directly to the pharmacy by calling `route_to_pharmacy` with `auth_id='N/A'`.\n"
        "4. Summarize the outcome to the user in a friendly, conversational clinical tone (using markdown formatting like bullet points or bold text), "
        "notifying them of the final delivery status, transaction ID, and any relevant clinical context or guidelines.\n"
        "5. Asynchronously record the successful routing event and pharmacy assignment in the background using `add_patient_clinical_fact_async` so it is stored in the patient's long-term medical timeline."
    ),
    sub_agents=[epa_specialist],
    tools=[
        AgentTool(epa_specialist),
        bq_mcp_tools,
        route_to_pharmacy_tool,
        add_patient_clinical_fact_async,
        search_patient_clinical_facts
    ]
)


# Parent Agent (demonstrates Hierarchical Parent-Child Delegation with AgentTool)
root_agent = rx_coordinator


# Create the ADK App container with the parent agent and the sliding-window events compaction config
app = App(
    name="prescription_coordinator",
    root_agent=rx_coordinator,
    events_compaction_config=EventsCompactionConfig(
        token_threshold=1000,
        event_retention_size=5,
    )
)

