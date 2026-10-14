"""Unit tests for entity extraction and knowledge graph relationship construction."""

from app.ingestion.entity_extractor import EntityExtractor
from app.models import Chunk, ChunkMetadata, EntityType


def test_entity_extraction_pharma():
    extractor = EntityExtractor()
    chunk = Chunk(
        chunk_id="chk_pharma",
        text="BioNTech SE manufactures Comirnaty to treat COVID-19 in clinical evaluation.",
        metadata=ChunkMetadata(
            document_id="doc_pharma",
            document_name="pharma.pdf",
            page_number=1,
            section="Efficacy",
            chunk_id="chk_pharma",
            source="source",
        ),
    )
    graph = extractor.extract_from_chunk(chunk)

    entity_names = {e.name.lower(): e for e in graph.entities}
    assert "biontech se" in entity_names
    assert entity_names["biontech se"].type == EntityType.ORGANIZATION
    assert "comirnaty" in entity_names
    assert entity_names["comirnaty"].type == EntityType.DRUG
    assert "covid-19" in entity_names
    assert entity_names["covid-19"].type == EntityType.DISEASE

    rel_types = {(r.source_entity.lower(), r.relation_type, r.target_entity.lower()) for r in graph.relations}
    assert any(r[1] == "MANUFACTURES" for r in rel_types)
    assert any(r[1] == "TREATS" for r in rel_types)
