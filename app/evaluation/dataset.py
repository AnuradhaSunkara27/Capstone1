"""Golden evaluation dataset spanning Legal, Pharmaceutical, and Technical domains."""

from typing import List
from app.models import ExpectedSource, GoldenTestCase

GOLDEN_EVALUATION_DATASET: List[GoldenTestCase] = [
    # --- Legal Contract Domain ---
    GoldenTestCase(
        id="legal_01",
        domain="legal",
        question="What is the notice period required for termination without cause under the Master Services Agreement?",
        expected_answer="Either party may terminate the Master Services Agreement without cause by providing at least 30 days prior written notice.",
        expected_sources=[
            ExpectedSource(document_name="master_services_agreement.pdf", page_number=2, section="Section 4.2 - Termination"),
        ],
        expected_entities=["Master Services Agreement", "Notice Period", "Termination"],
    ),
    GoldenTestCase(
        id="legal_02",
        domain="legal",
        question="What is the aggregate liability cap specified for indemnification claims under the contract?",
        expected_answer="The total aggregate liability for indemnification and breach of warranty shall not exceed $1,000,000 or the total fees paid in the prior 12 months.",
        expected_sources=[
            ExpectedSource(document_name="master_services_agreement.pdf", page_number=2, section="Section 8 - Limitation of Liability"),
        ],
        expected_entities=["Indemnification", "Limitation of Liability", "$1,000,000"],
    ),

    # --- Pharmaceutical Domain ---
    GoldenTestCase(
        id="pharma_01",
        domain="pharma",
        question="What were the reported primary efficacy results and dose regimen for Comirnaty in the Phase 3 clinical trial?",
        expected_answer="Comirnaty demonstrated 95% efficacy against COVID-19 in participants receiving two 30-microgram doses administered 21 days apart.",
        expected_sources=[
            ExpectedSource(document_name="clinical_trial_report_comirnaty.pdf", page_number=1, section="Primary Efficacy Endpoint"),
        ],
        expected_entities=["Comirnaty", "COVID-19", "Phase 3", "30-microgram"],
    ),
    GoldenTestCase(
        id="pharma_02",
        domain="pharma",
        question="What common adverse events and storage temperature requirements are documented for BNT162b2?",
        expected_answer="The most common adverse events included fatigue, headache, and injection site pain. The product must be stored at ultra-cold temperatures between -80°C and -60°C.",
        expected_sources=[
            ExpectedSource(document_name="clinical_trial_report_comirnaty.pdf", page_number=2, section="Safety and Storage"),
        ],
        expected_entities=["BNT162b2", "Adverse Events", "Storage"],
    ),

    # --- Technical Architecture Domain ---
    GoldenTestCase(
        id="tech_01",
        domain="tech",
        question="How does the distributed ingestion worker handle message retry backoff and poison pills?",
        expected_answer="Workers apply exponential backoff starting at 2 seconds up to 30 seconds for failed tasks, and automatically route poisoned messages to the Dead-Letter Queue (DLQ) after 3 retries.",
        expected_sources=[
            ExpectedSource(document_name="system_architecture_spec.pdf", page_number=2, section="Worker Queue & Retry Policy"),
        ],
        expected_entities=["ECS Fargate", "DLQ", "Exponential Backoff", "SQS"],
    ),
    GoldenTestCase(
        id="tech_02",
        domain="tech",
        question="What state transitions does the DynamoDB state machine support for document lifecycle management?",
        expected_answer="The document transitions through QUEUED, PROCESSING, DONE, and FAILED states, with support for RETRYING and DELETING using optimistic locking.",
        expected_sources=[
            ExpectedSource(document_name="system_architecture_spec.pdf", page_number=1, section="DynamoDB State Machine"),
        ],
        expected_entities=["DynamoDB", "DocumentState", "QUEUED", "PROCESSING", "DONE"],
    ),
]


def get_evaluation_dataset() -> List[GoldenTestCase]:
    return GOLDEN_EVALUATION_DATASET
