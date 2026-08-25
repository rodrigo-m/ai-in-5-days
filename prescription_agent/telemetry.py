import json
import logging
import re
from typing import Any
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, ConsoleSpanExporter

# ---------------------------------------------------------------------------
# 1. PII and PHI Redaction Utility
# ---------------------------------------------------------------------------
# Regex patterns for common PII
PII_PATTERNS = {
    "PATIENT_ID": re.compile(r"\bPAT-\d+\b", re.IGNORECASE),
    "SSN": re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    "EMAIL": re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b"),
    "PHONE": re.compile(r"\b(?:\+?1[-. ]?)?\(?\d{3}\)?[-. ]?\d{3}[-. ]?\d{4}\b"),
}

# Sensitive keys that should always have their values redacted or masked
SENSITIVE_KEYS = {
    "patient_id",
    "ssn",
    "email",
    "phone",
    "clinical_notes",
    "chart_notes",
    "answers",
    "extracted_answers"
}

def scrub_pii(data: Any) -> Any:
    """Recursively redacts PII/PHI from dictionaries, lists, and strings."""
    if isinstance(data, str):
        scrubbed = data
        for pii_type, pattern in PII_PATTERNS.items():
            scrubbed = pattern.sub(f"[{pii_type}_REDACTED]", scrubbed)
        return scrubbed
    elif isinstance(data, dict):
        cleaned_dict = {}
        for k, v in data.items():
            # If the key itself is explicitly sensitive, redact/mask its value or process it
            if str(k).lower() in SENSITIVE_KEYS:
                if isinstance(v, str):
                    if str(k).lower() == "patient_id":
                        cleaned_dict[k] = "[PATIENT_ID_REDACTED]"
                    else:
                        cleaned_dict[k] = scrub_pii(v)
                elif isinstance(v, dict) or isinstance(v, list):
                    cleaned_dict[k] = scrub_pii(v)
                else:
                    cleaned_dict[k] = "[REDACTED]"
            else:
                cleaned_dict[k] = scrub_pii(v)
        return cleaned_dict
    elif isinstance(data, list):
        return [scrub_pii(item) for item in data]
    else:
        return data

# ---------------------------------------------------------------------------
# 2. Structured JSON Logging Setup
# ---------------------------------------------------------------------------
class TraceContextFilter(logging.Filter):
    """Filters/injects OpenTelemetry trace_id and span_id into log records."""
    def filter(self, record):
        span = trace.get_current_span()
        if span and span.get_span_context().is_valid:
            record.trace_id = format(span.get_span_context().trace_id, "032x")
            record.span_id = format(span.get_span_context().span_id, "16x")
        else:
            record.trace_id = "0" * 32
            record.span_id = "0" * 16
        return True

class JsonFormatter(logging.Formatter):
    """Formats log records as structured JSON, applying PII redaction."""
    def format(self, record: logging.LogRecord) -> str:
        log_record: dict[str, Any] = {
            "timestamp": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "filename": record.filename,
            "lineno": record.lineno,
            "trace_id": getattr(record, "trace_id", "0" * 32),
            "span_id": getattr(record, "span_id", "0" * 16),
        }
        
        # Inject standard intent/outcome fields if they exist
        if hasattr(record, "log_type"):
            log_record["log_type"] = record.log_type
        if hasattr(record, "intent_action"):
            log_record["intent_action"] = record.intent_action
        if hasattr(record, "intent_args"):
            log_record["intent_args"] = record.intent_args
        if hasattr(record, "outcome_status"):
            log_record["outcome_status"] = record.outcome_status
        if hasattr(record, "outcome_data"):
            log_record["outcome_data"] = record.outcome_data
            
        # Extract any extra custom fields if present in record's __dict__
        for key, value in record.__dict__.items():
            if key not in logging.LogRecord(None, None, "", 0, "", (), None).__dict__ and key not in ["trace_id", "span_id", "log_type", "intent_action", "intent_args", "outcome_status", "outcome_data"]:
                log_record[key] = value

        # Recursively redact PII from all dictionary keys/values
        redacted_record = scrub_pii(log_record)
        return json.dumps(redacted_record)

def setup_telemetry(logger_name: str = "prescription_agent") -> logging.Logger:
    """Configures JSON logging and OpenTelemetry tracing."""
    logger = logging.getLogger(logger_name)
    logger.setLevel(logging.INFO)
    
    # Avoid duplicate handlers
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
        logger.addFilter(TraceContextFilter())
        logger.propagate = False
        
    # Configure OpenTelemetry
    provider = TracerProvider()
    processor = SimpleSpanProcessor(ConsoleSpanExporter())
    provider.add_span_processor(processor)
    trace.set_tracer_provider(provider)
    
    return logger

# Initialize standard global logger
logger = setup_telemetry()
tracer = trace.get_tracer("prescription_agent")

# ---------------------------------------------------------------------------
# 3. Systematic Intent vs. Outcome Logging Helpers
# ---------------------------------------------------------------------------
def log_intent(action: str, parameters: dict[str, Any]):
    """Logs the intent of an operation with input parameters."""
    logger.info(
        f"INTENT: {action}",
        extra={
            "log_type": "intent",
            "intent_action": action,
            "intent_args": parameters,
        }
    )

def log_outcome(action: str, status: str, outcome_data: dict[str, Any]):
    """Logs the outcome/result of an operation."""
    logger.info(
        f"OUTCOME: {action} - Status: {status}",
        extra={
            "log_type": "outcome",
            "intent_action": action,
            "outcome_status": status,
            "outcome_data": outcome_data,
        }
    )
