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
from prescription_agent.telemetry import logger, tracer, log_intent, log_outcome

async def simulate_hierarchical_delegation():
    """Simulates the parent-child hierarchical delegation pattern.
    
    This shows how the Rx Coordinator (Parent Agent):
    1. First queries BigQuery via MCP to determine formulary rules and PA requirements.
    2. Dynamically decides whether to delegate to the ePA Specialist sub-agent.
    """
    logger.info("Starting Simulation: Hierarchical Parent-Child Delegation with OpenTelemetry Tracing")
    
    # CASE A: Medication requires Prior Authorization (Ozempic)
    patient_id = "PAT-99221"
    medication = "Ozempic"
    pharmacy_id = "PHARM-WALGREENS-01"
    
    # We open a root span for the Case A transaction
    with tracer.start_as_current_span("prescription_transaction_case_a") as root_span:
        root_span.set_attribute("patient_id", patient_id)
        root_span.set_attribute("medication", medication)
        root_span.set_attribute("pharmacy_id", pharmacy_id)
        
        logger.info(f"CASE A REQUEST: Prescribe {medication} for Patient {patient_id} to Pharmacy {pharmacy_id}")
        logger.info("[Parent: Rx Coordinator] Analyzing request... Let's query clinical guidelines in BigQuery.")
        
        # Step 1: Query BigQuery via Managed MCP Server (simulated)
        with tracer.start_as_current_span("query_bigquery_mcp_operation") as bq_span:
            log_intent("query_bigquery_mcp", {"patient_id": patient_id, "medication": medication})
            bq_result = query_bigquery_mcp(patient_id, medication)
            log_outcome("query_bigquery_mcp", "success", bq_result)
            
        requires_pa = bq_result["requires_prior_authorization"]
        tier = bq_result["formulary_tier"]
        history = bq_result["prior_auth_history"]
        guidelines = bq_result["clinical_guidelines"]
        
        logger.info(f"[Parent: Rx Coordinator] Action Required Decision: Prior Authorization needed = {requires_pa}")
        
        # Step 2: Parent decides to delegate
        if requires_pa:
            logger.info("[Parent: Rx Coordinator] Delegating ePA process to sub-agent 'ePA Specialist'...")
            
            # Sub-agent Step A: Fetch required form
            form_data = fetch_insurance_form_via_certiprescribe_api(patient_id, medication)
            required_fields = form_data["required_fields"]
            
            # Sub-agent Step B: Scan EHR chart for answers
            scan_results = scan_patient_chart_for_answers(patient_id, required_fields)
            answers = scan_results["extracted_answers"]
                
            # Sub-agent Step C: Submit completed ePA packet
            epa_result = submit_completed_epa_packet(patient_id, medication, answers)
            auth_id = epa_result["auth_id"]
            
            # Step 3: Parent resumes and routes prescription
            logger.info(f"[Parent: Rx Coordinator] Sub-agent returned Auth ID: {auth_id}")
            logger.info("[Parent: Rx Coordinator] Appending Auth ID to final prescription...")
            
            delivery_result = await route_to_pharmacy(
                patient_id=patient_id,
                medication=medication,
                auth_id=auth_id,
                pharmacy_id=pharmacy_id
            )
        else:
            # Bypassed
            delivery_result = await route_to_pharmacy(
                patient_id=patient_id,
                medication=medication,
                auth_id="N/A",
                pharmacy_id=pharmacy_id
            )
            
        logger.info("CASE A Process Complete!")
        logger.info(f"Final Status: {delivery_result['status'].upper()} - Delivery ID: {delivery_result['delivery_id']}")
        logger.info(f"Confirmation Message: {delivery_result['message']}")
    
    # CASE B: Medication does NOT require Prior Authorization (Metformin)
    patient_id_b = "PAT-11223"
    medication_b = "Metformin"
    pharmacy_id_b = "PHARM-CVS-02"
    
    # We open a root span for the Case B transaction
    with tracer.start_as_current_span("prescription_transaction_case_b") as root_span_b:
        root_span_b.set_attribute("patient_id", patient_id_b)
        root_span_b.set_attribute("medication", medication_b)
        root_span_b.set_attribute("pharmacy_id", pharmacy_id_b)
        
        logger.info(f"CASE B REQUEST: Prescribe {medication_b} for Patient {patient_id_b} to Pharmacy {pharmacy_id_b}")
        logger.info("[Parent: Rx Coordinator] Analyzing request... Let's query clinical guidelines in BigQuery.")
        
        # Step 1: Query BigQuery via Managed MCP Server
        with tracer.start_as_current_span("query_bigquery_mcp_operation_b") as bq_span_b:
            log_intent("query_bigquery_mcp", {"patient_id": patient_id_b, "medication": medication_b})
            bq_result_b = query_bigquery_mcp(patient_id_b, medication_b)
            log_outcome("query_bigquery_mcp", "success", bq_result_b)
            
        requires_pa_b = bq_result_b["requires_prior_authorization"]
        tier_b = bq_result_b["formulary_tier"]
        
        logger.info(f"[Parent: Rx Coordinator] Action Required Decision: Prior Authorization needed = {requires_pa_b}")
        
        # Step 2: Parent decides to bypass sub-agent
        if not requires_pa_b:
            logger.info("[Parent: Rx Coordinator] BigQuery confirms NO Prior Auth required. Bypassing ePA Specialist sub-agent...")
            logger.info("[Parent: Rx Coordinator] Routing directly to pharmacy with default Auth ID...")
            
            delivery_result_b = await route_to_pharmacy(
                patient_id=patient_id_b,
                medication=medication_b,
                auth_id="N/A",
                pharmacy_id=pharmacy_id_b
            )
            
        logger.info("CASE B Process Complete!")
        logger.info(f"Final Status: {delivery_result_b['status'].upper()} - Delivery ID: {delivery_result_b['delivery_id']}")
        logger.info(f"Confirmation Message: {delivery_result_b['message']}")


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
