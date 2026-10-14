"""Generates realistic synthetic sample PDF documents for Legal, Pharma, and Technical domains.

Generates standard valid PDF binary files with page breaks, headings, tables, and content.
"""

from pathlib import Path


def create_minimal_pdf(pages_text: list[str]) -> bytes:
    """Generates a valid, multi-page PDF document without requiring external libraries."""
    objects = []
    # Object 1: Catalog
    # Object 2: Pages
    # For each page:
    #   Object: Page
    #   Object: Content stream
    # Object: Font

    page_count = len(pages_text)
    # IDs:
    # 1: Catalog
    # 2: Pages
    # 3: Font
    # Then for page i in 0..page_count-1:
    #   Page obj id: 4 + 2*i
    #   Content obj id: 5 + 2*i

    catalog_id = 1
    pages_root_id = 2
    font_id = 3

    page_obj_ids = [4 + 2 * i for i in range(page_count)]
    content_obj_ids = [5 + 2 * i for i in range(page_count)]

    # Catalog
    objects.append((catalog_id, f"<< /Type /Catalog /Pages {pages_root_id} 0 R >>".encode("utf-8")))

    # Pages root
    kids_str = " ".join(f"{pid} 0 R" for pid in page_obj_ids)
    objects.append((pages_root_id, f"<< /Type /Pages /Kids [{kids_str}] /Count {page_count} >>".encode("utf-8")))

    # Font
    objects.append((font_id, b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"))

    # Pages and contents
    for i, p_text in enumerate(pages_text):
        p_obj_id = page_obj_ids[i]
        c_obj_id = content_obj_ids[i]

        page_dict = (
            f"<< /Type /Page /Parent {pages_root_id} 0 R "
            f"/MediaBox [0 0 612 792] "
            f"/Contents {c_obj_id} 0 R "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> >>"
        ).encode("utf-8")
        objects.append((p_obj_id, page_dict))

        # Format stream with BT /F1 12 Tf ... ET
        # Escape parenthesis
        lines = p_text.split("\n")
        stream_cmds = ["BT", "/F1 10 Tf", "50 740 Td", "14 TL"]
        for line in lines:
            safe_line = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            stream_cmds.append(f"({safe_line}) '")
        stream_cmds.append("ET")

        stream_data = "\n".join(stream_cmds).encode("utf-8")
        content_obj = (
            f"<< /Length {len(stream_data)} >>\nstream\n".encode("utf-8")
            + stream_data
            + b"\nendstream"
        )
        objects.append((c_obj_id, content_obj))

    # Sort objects by id
    objects.sort(key=lambda x: x[0])

    # Assemble PDF with xref table
    pdf_out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []

    for obj_id, obj_bytes in objects:
        offsets.append(len(pdf_out))
        pdf_out.extend(f"{obj_id} 0 obj\n".encode("utf-8"))
        pdf_out.extend(obj_bytes)
        pdf_out.extend(b"\nendobj\n")

    xref_offset = len(pdf_out)
    pdf_out.extend(f"xref\n0 {len(objects) + 1}\n".encode("utf-8"))
    pdf_out.extend(b"0000000000 65535 f \n")
    for off in offsets:
        pdf_out.extend(f"{off:010d} 00000 n \n".encode("utf-8"))

    trailer = (
        f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
        f"startxref\n{xref_offset}\n%%EOF\n"
    ).encode("utf-8")
    pdf_out.extend(trailer)

    return bytes(pdf_out)


def generate_all_samples():
    sample_dir = Path("sample_data")
    sample_dir.mkdir(parents=True, exist_ok=True)

    # 1. Legal Contract (2 pages)
    legal_p1 = """MASTER SERVICES AGREEMENT
Effective Date: January 15, 2025
Parties: Apex Enterprise Solutions Inc. (Provider) and Meridian Health Systems LLC (Client).

SECTION 1.0 - SCOPE OF SERVICES
Provider shall deliver cloud-native infrastructure automation, distributed data ingestion pipelines,
and retrieval-augmented generation systems as detailed in subsequent Statements of Work (SOW).

SECTION 2.0 - COMPENSATION AND PAYMENT
Client agrees to remit payment within 45 days of receipt of undisputed monthly invoices.
Late balances shall accrue interest at 1.5% per month.

SECTION 3.0 - CONFIDENTIALITY AND DATA PROTECTION
Each party agrees to maintain proprietary confidential information in strict confidence.
Provider agrees to redact all Personally Identifiable Information (PII) before vector indexing.
Contact Legal Counsel: Attorney Robert Vance, email: rvance@meridianhealth.com, phone: 555-432-8765."""

    legal_p2 = """SECTION 4.0 - TERM AND TERMINATION
Section 4.1: The initial term shall be twenty-four (24) months from the Effective Date.
Section 4.2 - Termination: Either party may terminate the Master Services Agreement without cause
by providing at least 30 days prior written notice to the other party.
Section 4.3: Immediate termination applies upon material breach uncured after 15 business days.

SECTION 8.0 - LIMITATION OF LIABILITY
The total aggregate liability for indemnification and breach of warranty under this Agreement
shall not exceed $1,000,000 or the total fees paid by Client in the prior 12 months.
Neither party shall be liable for indirect, punitive, or consequential damages.

SECTION 9.0 - GOVERNING LAW AND ARBITRATION
This Agreement is governed by the laws of the State of Delaware. Any dispute shall be settled
via binding arbitration administered in Wilmington, Delaware."""

    legal_pdf = create_minimal_pdf([legal_p1, legal_p2])
    (sample_dir / "master_services_agreement.pdf").write_bytes(legal_pdf)

    # 2. Pharmaceutical Report (2 pages)
    pharma_p1 = """CLINICAL TRIAL STUDY REPORT: COMIRNATY
Investigational Product: BNT162b2 mRNA Vaccine
Lead Sponsor: BioNTech SE in collaboration with Pfizer Inc.
Protocol Number: C4591001 | Phase 3 Multicenter Evaluation

SECTION 1.0 - STUDY OBJECTIVES AND DESIGN
A randomized, observer-blind, placebo-controlled trial evaluating safety and efficacy across 43,448 participants.
Participants received two 30-microgram doses administered 21 days apart.

SECTION 2.0 - PRIMARY EFFICACY ENDPOINT
Comirnaty demonstrated 95% efficacy against COVID-19 in participants receiving two 30-microgram doses
administered 21 days apart. Efficacy was consistent across age, gender, race, and body mass index categories.
Among participants with prior evidence of SARS-CoV-2 infection, protection was similarly demonstrated."""

    pharma_p2 = """SECTION 3.0 - SAFETY AND STORAGE
Section 3.1 - Adverse Events: The most common adverse events included fatigue, headache, and injection site pain.
Severe reactions were rare, with fever observed in fewer than 10% of second-dose recipients.
Section 3.2 - Storage Conditions: The product must be stored at ultra-cold temperatures between -80°C and -60°C.
Once thawed, undiluted vials may be stored at refrigerated temperatures (2°C to 8°C) for up to 1 month.

SECTION 4.0 - REGULATORY COMPLIANCE
Conducted in compliance with Good Clinical Practice (GCP) guidelines and FDA 21 CFR Part 11."""

    pharma_pdf = create_minimal_pdf([pharma_p1, pharma_p2])
    (sample_dir / "clinical_trial_report_comirnaty.pdf").write_bytes(pharma_pdf)

    # 3. Technical Architecture Spec (2 pages)
    tech_p1 = """DISTRIBUTED RAG PLATFORM ARCHITECTURE SPECIFICATION
Document Version: 2.4 | Cloud Engineering Team

SECTION 1.0 - HIGH-LEVEL ARCHITECTURE
The platform provides asynchronous, scalable document ingestion and hybrid retrieval.
Raw documents are uploaded via FastAPI to Amazon S3 storage and registered in DynamoDB with QUEUED status.

SECTION 2.0 - DYNAMODB STATE MACHINE
The state machine governs document lifecycle using optimistic locking:
The document transitions through QUEUED, PROCESSING, DONE, and FAILED states, with support for
RETRYING and DELETING using optimistic locking.
Duplicate ingestion attempts are detected idempotently, preventing redundant processing."""

    tech_p2 = """SECTION 3.0 - WORKER QUEUE & RETRY POLICY
Workers run as stateless containers on AWS ECS Fargate, polling messages from an Amazon SQS queue.
Workers apply exponential backoff starting at 2 seconds up to 30 seconds for failed tasks,
and automatically route poisoned messages to the Dead-Letter Queue (DLQ) after 3 retries.

SECTION 4.0 - HYBRID RETRIEVAL AND RERANKING
Hybrid retrieval fuses dense vector similarity from Pinecone (weight 0.5),
lexical keyword matching via Okapi BM25 (weight 0.3), and multi-hop graph relations from Neo4j (weight 0.2).
Top candidates are filtered and re-scored using contextual cross-encoders before Bedrock LLM generation."""

    tech_pdf = create_minimal_pdf([tech_p1, tech_p2])
    (sample_dir / "system_architecture_spec.pdf").write_bytes(tech_pdf)

    print("Successfully generated all sample PDFs in sample_data/")


if __name__ == "__main__":
    generate_all_samples()
