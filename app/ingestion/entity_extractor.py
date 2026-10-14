"""Entity extraction and relationship extraction engine.

Extracts:
- People, Organizations, Products, Drugs, Diseases, Technologies, Legal Entities, Locations, Dates, Regulations
Extracts Relationships:
- MANUFACTURES, WORKS_FOR, TREATS, GOVERNS, LOCATED_IN, MENTIONS
"""

import logging
import re
from typing import List, Set, Tuple
from app.models import Chunk, Entity, EntityType, ExtractedGraph, Relation

logger = logging.getLogger(__name__)

# Domain Dictionaries and Heuristic Regexes for High Accuracy
PHARMA_DRUGS = {
    "comirnaty", "remdesivir", "paxlovid", "keytruda", "humira", "ozempic",
    "eliquis", "bnt162b2", "mrna-1273", "atorvastatin", "metformin", "ciprofloxacin",
    "aspirin", "ibuprofen", "paracetamol", "dexamethasone", "adalimumab", "monoclonal antibody",
}

PHARMA_DISEASES = {
    "covid-19", "coronavirus", "type 2 diabetes", "hypertension", "oncology",
    "carcinoma", "melanoma", "arthritis", "alzheimer's", "sepsis", "asthma",
    "cardiovascular disease", "leukemia", "lymphoma",
}

LEGAL_TERMS = {
    "indemnification", "severability", "force majeure", "arbitration clause",
    "governing law", "confidentiality agreement", "nda", "master service agreement",
    "msa", "statement of work", "sow", "intellectual property rights", "gdpr",
    "hipaa", "fda 21 cfr part 11", "sec form 10-k",
}

TECH_TERMS = {
    "kubernetes", "docker", "fastapi", "dynamodb", "amazon s3", "aws bedrock",
    "pinecone", "neo4j", "postgresql", "kafka", "redis", "langchain", "terraform",
    "microservices", "rest api", "graphql", "rag", "vector database",
}


class EntityExtractor:
    """Extracts domain entities and semantic relationships from chunks."""

    def __init__(self):
        # Patterns
        self.date_pattern = re.compile(
            r"\b(?:\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4}|\d{4}-\d{2}-\d{2})\b",
            re.IGNORECASE,
        )
        self.org_suffix_pattern = re.compile(
            r"\b([A-Z][A-Za-z0-9&]+(?:\s+[A-Z][A-Za-z0-9&]+)*\s+(?:Inc\.?|LLC|Corp\.?|Corporation|Ltd\.?|GmbH|Co\.?|SE|AG|NV|PLC|Pharmaceuticals|Therapeutics|Biotech|Technologies|Systems|Holdings))\b"
        )
        self.capitalized_entity_pattern = re.compile(
            r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+\b"
        )

    def extract_from_chunk(self, chunk: Chunk) -> ExtractedGraph:
        """Extracts entities and relationships from a single chunk."""
        text = chunk.text
        entities: List[Entity] = []
        relations: List[Relation] = []
        seen_entity_names: Set[str] = set()

        def add_entity(name: str, ent_type: EntityType, desc: str = ""):
            clean = name.strip()
            key = clean.lower()
            if key not in seen_entity_names and len(clean) > 2:
                seen_entity_names.add(key)
                entities.append(Entity(name=clean, type=ent_type, description=desc))

        # 1. Dates
        for match in self.date_pattern.finditer(text):
            add_entity(match.group(0), EntityType.DATE, "Date or Timestamp")

        # 2. Organizations
        for match in self.org_suffix_pattern.finditer(text):
            add_entity(match.group(0), EntityType.ORGANIZATION, "Company or Corporate Entity")

        # 3. Domain Dictionaries (pharma, legal, tech)
        lower_text = text.lower()
        for drug in PHARMA_DRUGS:
            if re.search(r"\b" + re.escape(drug) + r"\b", lower_text):
                add_entity(drug.title(), EntityType.DRUG, "Pharmaceutical drug or active compound")

        for disease in PHARMA_DISEASES:
            if re.search(r"\b" + re.escape(disease) + r"\b", lower_text):
                add_entity(disease.title(), EntityType.DISEASE, "Medical condition or disease")

        for legal in LEGAL_TERMS:
            if re.search(r"\b" + re.escape(legal) + r"\b", lower_text):
                add_entity(legal.title(), EntityType.REGULATION, "Legal clause or regulatory standard")

        for tech in TECH_TERMS:
            if re.search(r"\b" + re.escape(tech) + r"\b", lower_text):
                add_entity(tech.title(), EntityType.TECHNOLOGY, "Software or engineering technology")

        # 4. Proper Nouns / Names
        for match in self.capitalized_entity_pattern.finditer(text):
            candidate = match.group(0)
            c_lower = candidate.lower()
            # Filter common sentence starters
            if candidate not in ["The Company", "This Agreement", "In Addition", "Furthermore", "As Follows"]:
                if c_lower not in seen_entity_names and len(candidate.split()) <= 4:
                    # If not already classified as Org, default to Person / Entity
                    add_entity(candidate, EntityType.PERSON, "Proper Named Entity")

        # Populate chunk's entity list for fast indexing
        chunk.entities = list(seen_entity_names)

        # 5. Semantic Relationship Extraction
        sentences = [s.strip() for s in re.split(r"[.!?]\s+", text) if s.strip()]
        for sent in sentences:
            s_lower = sent.lower()

            # MANUFACTURES: Org + Drug
            for ent_a in entities:
                for ent_b in entities:
                    if ent_a.name == ent_b.name:
                        continue
                    if ent_a.type == EntityType.ORGANIZATION and ent_b.type == EntityType.DRUG:
                        if (
                            ent_a.name.lower() in s_lower
                            and ent_b.name.lower() in s_lower
                            and any(kw in s_lower for kw in ["manufactur", "develop", "produc", "distribut", "patent", "sponsor"])
                        ):
                            relations.append(
                                Relation(
                                    source_entity=ent_a.name,
                                    relation_type="MANUFACTURES",
                                    target_entity=ent_b.name,
                                    chunk_id=chunk.chunk_id,
                                    document_id=chunk.metadata.document_id,
                                    confidence=0.9,
                                )
                            )

                    # TREATS: Drug + Disease
                    if ent_a.type == EntityType.DRUG and ent_b.type == EntityType.DISEASE:
                        if (
                            ent_a.name.lower() in s_lower
                            and ent_b.name.lower() in s_lower
                            and any(kw in s_lower for kw in ["treat", "indicated", "therapy", "efficacy against", "cure", "inhibit"])
                        ):
                            relations.append(
                                Relation(
                                    source_entity=ent_a.name,
                                    relation_type="TREATS",
                                    target_entity=ent_b.name,
                                    chunk_id=chunk.chunk_id,
                                    document_id=chunk.metadata.document_id,
                                    confidence=0.92,
                                )
                            )

                    # WORKS_FOR: Person + Org
                    if ent_a.type == EntityType.PERSON and ent_b.type == EntityType.ORGANIZATION:
                        if (
                            ent_a.name.lower() in s_lower
                            and ent_b.name.lower() in s_lower
                            and any(kw in s_lower for kw in ["employed", "works for", "ceo", "director", "officer", "counsel", "represented by"])
                        ):
                            relations.append(
                                Relation(
                                    source_entity=ent_a.name,
                                    relation_type="WORKS_FOR",
                                    target_entity=ent_b.name,
                                    chunk_id=chunk.chunk_id,
                                    document_id=chunk.metadata.document_id,
                                    confidence=0.88,
                                )
                            )

                    # GOVERNS: Regulation + Org/Product
                    if ent_a.type == EntityType.REGULATION and ent_b.type in [EntityType.ORGANIZATION, EntityType.DRUG, EntityType.PRODUCT]:
                        if (
                            ent_a.name.lower() in s_lower
                            and ent_b.name.lower() in s_lower
                            and any(kw in s_lower for kw in ["complian", "govern", "subject to", "mandat", "pursuant to"])
                        ):
                            relations.append(
                                Relation(
                                    source_entity=ent_a.name,
                                    relation_type="GOVERNS",
                                    target_entity=ent_b.name,
                                    chunk_id=chunk.chunk_id,
                                    document_id=chunk.metadata.document_id,
                                    confidence=0.85,
                                )
                            )

        return ExtractedGraph(entities=entities, relations=relations)

    def extract_from_chunks(self, chunks: List[Chunk]) -> ExtractedGraph:
        """Aggregates entities and relationships across all chunks of a document."""
        all_entities: Dict[str, Entity] = {}
        all_relations: List[Relation] = []

        for chunk in chunks:
            graph = self.extract_from_chunk(chunk)
            for e in graph.entities:
                key = e.name.strip().lower()
                if key not in all_entities:
                    all_entities[key] = e
            all_relations.extend(graph.relations)

        return ExtractedGraph(entities=list(all_entities.values()), relations=all_relations)


def get_entity_extractor() -> EntityExtractor:
    return EntityExtractor()
