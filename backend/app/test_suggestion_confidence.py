from app.metadata_extractor import apply_deterministic_metadata
from app.metadata_schema import ExtractedMetadata, MetadataField
from app.ollama_service import SYSTEM_PROMPT, apply_language_suggestion_from_evidence


def test_name_only_language_recommendation_keeps_low_confidence():
    metadata = ExtractedMetadata(
        language=MetadataField(
            suggested_value=["English"],
            source="repository_and_dataset_name",
            evidence="The selected filename includes the explicit term english.",
            confidence=0.92,
        )
    )

    apply_language_suggestion_from_evidence(metadata)

    assert metadata.language.suggested_value == ["English"]
    assert metadata.language.confidence == 0.60


def test_prompt_requests_cautious_recommendations_but_protects_factual_fields():
    assert "Do not suppress a useful, evidence-based recommendation" in SYSTEM_PROMPT
    assert "creator identity, dataset license and publication date strictly" in SYSTEM_PROMPT
    assert "0.35-0.54" in SYSTEM_PROMPT


def test_prompt_allows_grounded_generated_titles_descriptions_and_filename_language():
    assert "A generated title is encouraged" in SYSTEM_PROMPT
    assert "Generated wording is encouraged" in SYSTEM_PROMPT
    assert "An explicit language field in metadata" in SYSTEM_PROMPT
    assert "selected dataset filename" in SYSTEM_PROMPT
    assert "Recommend useful domain keywords even when the exact words are not" in SYSTEM_PROMPT
    assert "lower confidence when the association is indirect" in SYSTEM_PROMPT


def test_repository_readme_paragraph_is_not_used_as_selected_dataset_description():
    metadata = ExtractedMetadata()
    repository = {
        "metadata_files": [{
            "path": "README.md",
            "status": "read",
            "content": "# Project\nTools and notes for the research group.\n",
        }],
    }

    apply_deterministic_metadata(
        metadata,
        repository,
        {"path": "data/observations.csv", "format": ".csv"},
    )

    assert metadata.description.suggested_value is None
