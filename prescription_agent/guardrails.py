import re
import functools
import inspect
from typing import Any, Dict, List
from prescription_agent.telemetry import logger

class ClinicalPolicyViolation(Exception):
    """Exception raised when a clinical or safety policy is violated."""
    def __init__(self, message: str, policy_name: str):
        super().__init__(message)
        self.policy_name = policy_name

class InputSanitizationGuardrail:
    """Guardrail to sanitize input parameters against injections or malformed data."""
    
    @staticmethod
    def validate(args: Dict[str, Any]) -> None:
        # Check all string values for SQL injection or command injection patterns
        injection_patterns = [
            r"'\s*or\s*'", r"\"\s*or\s*\"", r";", r"--", r"/\*", r"\*/", r"union\s+select"
        ]
        for key, val in args.items():
            if isinstance(val, str):
                for pattern in injection_patterns:
                    if re.search(pattern, val, re.IGNORECASE):
                        raise ClinicalPolicyViolation(
                            f"Input sanitization failed on parameter '{key}': potential injection pattern detected.",
                            "InputSanitizationGuardrail"
                        )

class FormatValidationGuardrail:
    """Guardrail to ensure strict format requirements on clinical IDs."""
    
    @staticmethod
    def validate(args: Dict[str, Any]) -> None:
        patient_id = args.get("patient_id")
        if patient_id and not patient_id.startswith("PAT-"):
            raise ClinicalPolicyViolation(
                f"Format validation failed: patient_id '{patient_id}' must start with 'PAT-'.",
                "FormatValidationGuardrail"
            )
        
        pharmacy_id = args.get("pharmacy_id")
        if pharmacy_id and not pharmacy_id.startswith("PHARM-"):
            raise ClinicalPolicyViolation(
                f"Format validation failed: pharmacy_id '{pharmacy_id}' must start with 'PHARM-'.",
                "FormatValidationGuardrail"
            )

class AllergySafetyGuardrail:
    """Guardrail to prevent prescribing medications the patient is allergic to."""
    
    @staticmethod
    def validate(args: Dict[str, Any], clinical_facts: List[str]) -> None:
        medication = args.get("medication")
        if not medication:
            return
            
        med_lower = medication.lower()
        for fact in clinical_facts:
            fact_lower = fact.lower()
            if "allergy" in fact_lower or "allergic" in fact_lower:
                # Check for penicillin specifically (most common demo allergy)
                if "penicillin" in fact_lower:
                    if any(p in med_lower for p in ["penicillin", "amoxicillin", "ampicillin"]):
                        raise ClinicalPolicyViolation(
                            f"CRITICAL SAFETY ALERT: Patient has a documented Penicillin allergy. "
                            f"Cannot prescribe/route {medication}.",
                            "AllergySafetyGuardrail"
                        )
                # General check: if the medication name (longer than 4 chars) matches a word in the allergy fact
                for word in fact_lower.replace(":", " ").replace("(", " ").replace(")", " ").split():
                    if len(word) > 4 and word in med_lower and word not in ["allergy", "allergic", "documented", "patient"]:
                        raise ClinicalPolicyViolation(
                            f"CRITICAL SAFETY ALERT: Patient has a documented allergy matching '{word}'. "
                            f"Cannot prescribe/route {medication}.",
                            "AllergySafetyGuardrail"
                        )

def guardrail_policy(tool_name: str):
    """Decorator to apply guardrails/policy checks before executing a tool."""
    def decorator(func):
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            # Combine positional and keyword arguments
            sig = inspect.signature(func)
            bound_args = sig.bind(*args, **kwargs)
            bound_args.apply_defaults()
            args_dict = dict(bound_args.arguments)
            
            # 1. Run Input Sanitization
            try:
                InputSanitizationGuardrail.validate(args_dict)
            except ClinicalPolicyViolation as e:
                logger.error(f"[Guardrail Failed] {e.policy_name}: {e}")
                return {"status": "error", "error": f"Policy Violation: {e}"}
                
            # 2. Run Format Validation
            try:
                FormatValidationGuardrail.validate(args_dict)
            except ClinicalPolicyViolation as e:
                logger.error(f"[Guardrail Failed] {e.policy_name}: {e}")
                return {"status": "error", "error": f"Policy Violation: {e}"}
                
            # 3. Run Allergy Check if patient_id is present
            patient_id = args_dict.get("patient_id")
            if patient_id:
                try:
                    # Dynamic import to avoid circular dependencies
                    from prescription_agent.agent import memory_store
                    # Search facts using the memory store
                    facts = await memory_store.search_facts(patient_id, "allergy")
                    facts_allergic = await memory_store.search_facts(patient_id, "allergic")
                    all_facts = list(set(facts + facts_allergic))
                    
                    if all_facts:
                        AllergySafetyGuardrail.validate(args_dict, all_facts)
                except ClinicalPolicyViolation as e:
                    logger.error(f"[Guardrail Failed] {e.policy_name}: {e}")
                    return {"status": "error", "error": f"Policy Violation: {e}"}
                except Exception as ex:
                    # Log any other unexpected exception but do not break the flow if it's not a violation
                    logger.warning(f"Error checking clinical memories for allergies: {ex}")
            
            # Execute original function
            if inspect.iscoroutinefunction(func):
                return await func(*args, **kwargs)
            else:
                return func(*args, **kwargs)
        return wrapper
    return decorator
