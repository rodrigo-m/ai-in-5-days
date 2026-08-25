#!/usr/bin/env python3
from __future__ import annotations
import asyncio
from typing import Any

# Import the agents, schemas, and tools we defined
from prescription_agent.agent import (
    epa_specialist,
    rx_coordinator,
    EPASpecialistInput,
    RxCoordinatorInput,
    query_bigquery_mcp,
    fetch_insurance_form_via_certiprescribe_api,
    scan_patient_chart_for_answers,
    submit_completed_epa_packet,
    route_to_pharmacy
)

async def simulate_hierarchical_delegation():
    """Simulates the parent-child hierarchical delegation pattern.
    
    This shows how the Rx Coordinator (Parent Agent):
    1. First queries BigQuery via MCP to determine formulary rules and PA requirements.
    2. Dynamically decides whether to delegate to the ePA Specialist sub-agent.
    """
    print("=" * 80)
    print("1. SIMULATION: HIERARCHICAL PARENT-CHILD DELEGATION (AgentTool Pattern)")
    print("=" * 80)
    
    # CASE A: Medication requires Prior Authorization (Ozempic)
    patient_id = "PAT-99221"
    medication = "Ozempic"
    pharmacy_id = "PHARM-WALGREENS-01"
    
    print(f"\n--- CASE A: Prescribe {medication} (Requires Prior Authorization) ---")
    print(f"User Request: Prescribe {medication} for Patient {patient_id} to Pharmacy {pharmacy_id}.\n")
    print(f"[Parent: Rx Coordinator] Analyzing request... Let's query clinical guidelines in BigQuery.")
    
    # Step 1: Query BigQuery via Managed MCP Server
    bq_result = query_bigquery_mcp(patient_id, medication)
    requires_pa = bq_result["requires_prior_authorization"]
    tier = bq_result["formulary_tier"]
    history = bq_result["prior_auth_history"]
    guidelines = bq_result["clinical_guidelines"]
    
    print(f"[Parent: Rx Coordinator] BigQuery Results:")
    print(f"  - Formulary Status: {tier}")
    print(f"  - History Check: {history}")
    print(f"  - Clinical Guidelines: {guidelines}")
    print(f"  - Action Required: Prior Authorization = {requires_pa}")
    
    # Step 2: Parent decides to delegate
    if requires_pa:
        print("\n[Parent: Rx Coordinator] Delegating ePA process to sub-agent 'ePA Specialist'...")
        
        # Sub-agent Step A: Fetch required form
        form_data = fetch_insurance_form_via_certiprescribe_api(patient_id, medication)
        required_fields = form_data["required_fields"]
        print(f"[Sub-Agent: ePA Specialist] ePA form fetched successfully. Required fields: {required_fields}")
        
        # Sub-agent Step B: Scan EHR chart for answers
        scan_results = scan_patient_chart_for_answers(patient_id, required_fields)
        answers = scan_results["extracted_answers"]
        print(f"[Sub-Agent: ePA Specialist] Chart scan completed. Clinical answers extracted:")
        for field, ans in answers.items():
            print(f"  - {field}: {ans}")
            
        # Sub-agent Step C: Submit completed ePA packet
        epa_result = submit_completed_epa_packet(patient_id, medication, answers)
        auth_id = epa_result["auth_id"]
        print(f"[Sub-Agent: ePA Specialist] ePA packet submitted to CertiPrescribe.")
        print(f"[Sub-Agent: ePA Specialist] Result: {epa_result['status']}! Auth ID: {auth_id}")
        
        # Step 3: Parent resumes and routes prescription
        print(f"\n[Parent: Rx Coordinator] Sub-agent returned Auth ID: {auth_id}")
        print(f"[Parent: Rx Coordinator] Appending Auth ID to final prescription...")
        
        delivery_result = route_to_pharmacy(
            patient_id=patient_id,
            medication=medication,
            auth_id=auth_id,
            pharmacy_id=pharmacy_id
        )
    else:
        # Bypassed
        delivery_result = route_to_pharmacy(
            patient_id=patient_id,
            medication=medication,
            auth_id="N/A",
            pharmacy_id=pharmacy_id
        )
        
    print("\n[Parent: Rx Coordinator] Process Complete!")
    print(f"Final Status: {delivery_result['status'].upper()}")
    print(f"Delivery ID: {delivery_result['delivery_id']}")
    print(f"Confirmation Message: {delivery_result['message']}")
    
    # CASE B: Medication does NOT require Prior Authorization (Metformin)
    patient_id_b = "PAT-11223"
    medication_b = "Metformin"
    pharmacy_id_b = "PHARM-CVS-02"
    
    print(f"\n--- CASE B: Prescribe {medication_b} (Direct Delivery - PA Bypassed) ---")
    print(f"User Request: Prescribe {medication_b} for Patient {patient_id_b} to Pharmacy {pharmacy_id_b}.\n")
    print(f"[Parent: Rx Coordinator] Analyzing request... Let's query clinical guidelines in BigQuery.")
    
    # Step 1: Query BigQuery via Managed MCP Server
    bq_result_b = query_bigquery_mcp(patient_id_b, medication_b)
    requires_pa_b = bq_result_b["requires_prior_authorization"]
    tier_b = bq_result_b["formulary_tier"]
    
    print(f"[Parent: Rx Coordinator] BigQuery Results:")
    print(f"  - Formulary Status: {tier_b}")
    print(f"  - Action Required: Prior Authorization = {requires_pa_b}")
    
    # Step 2: Parent decides to bypass sub-agent
    if not requires_pa_b:
        print("\n[Parent: Rx Coordinator] BigQuery confirms NO Prior Auth required. Bypassing ePA Specialist sub-agent...")
        print("[Parent: Rx Coordinator] Routing directly to pharmacy with default Auth ID...")
        
        delivery_result_b = route_to_pharmacy(
            patient_id=patient_id_b,
            medication=medication_b,
            auth_id="N/A",
            pharmacy_id=pharmacy_id_b
        )
        
    print("\n[Parent: Rx Coordinator] Process Complete!")
    print(f"Final Status: {delivery_result_b['status'].upper()}")
    print(f"Delivery ID: {delivery_result_b['delivery_id']}")
    print(f"Confirmation Message: {delivery_result_b['message']}")
    print("=" * 80)
    print()


def show_run_instructions():
    print("=" * 80)
    print("2. HOW TO RUN THE ACTUAL ADK AGENTS (With Real Gemini API / Vertex AI)")
    print("=" * 80)
    print("To run or deploy this agent in production, use the standard ADK CLI commands:")
    print()
    print("1. Authenticate with Google Cloud:")
    print("   gcloud auth login --update-adc")
    print()
    print("2. Set your Google Cloud Project in your .env file:")
    print("   GOOGLE_CLOUD_PROJECT=your-project-id")
    print()
    print("3. Provision your BigQuery Dataset & Tables (Optional):")
    print("   python3 prescription_agent/setup/setup_bigquery.py")
    print()
    print("4. Launch the local interactive ADK Dev Server:")
    print("   adk dev prescription_agent")
    print()
    print("5. Ask the Rx Coordinator to prescribe Ozempic or Metformin for a patient:")
    print("   - 'Please prescribe Ozempic for patient PAT-123 and send it to PHARM-8822.'")
    print("   - 'Please prescribe Metformin for patient PAT-456 and send it to PHARM-2211.'")
    print("=" * 80)


async def main():
    print("\n" + "*" * 80)
    print("   CLINICAL RX COORDINATOR SYSTEM DEMO & SIMULATOR")
    print("   Powered by Google Agent Development Kit (ADK) with BigQuery MCP")
    print("*" * 80 + "\n")
    
    await simulate_hierarchical_delegation()
    show_run_instructions()


if __name__ == "__main__":
    asyncio.run(main())
