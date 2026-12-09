from app.github_service import metadata_candidate_score
from app.metadata_extractor import extract_structured_document_metadata
from app.ollama_service import build_prompt


def test_metadata_candidate_score_includes_root_configuration_and_named_documents():
    assert metadata_candidate_score({"path": "metadata.yaml"}) is not None
    assert metadata_candidate_score({"path": "citation.bib"}) is not None
    assert metadata_candidate_score({"path": "docs/data_dictionary.md"}) is not None
    assert metadata_candidate_score({"path": "src/main.py"}) is None


def test_structured_metadata_collects_matches_from_every_read_file():
    repository = {
        "metadata_files": [
            {
                "path": "citation.cff",
                "status": "read",
                "content": "title: First dataset\nauthors:\n  - name: Ana Example\n",
            },
            {
                "path": "dataset.json",
                "status": "read",
                "content": (
                    '{"description":"A second source description",'
                    '"keywords":["climate","weather"],'
                    '"license":"CC-BY-4.0"}'
                ),
            },
        ],
    }

    matches = extract_structured_document_metadata(
        repository,
        all_matches=True,
    )

    assert {item["source"] for item in matches} == {
        "citation.cff",
        "dataset.json",
    }
    assert {item["field"] for item in matches} >= {
        "title",
        "description",
        "keywords",
        "license",
        "creators",
    }


def test_datacite_xml_contributes_creator_and_title_evidence():
    repository = {
        "metadata_files": [{
            "path": "docs/datacite.xml",
            "status": "read",
            "content": (
                '<resource xmlns="https://datacite.org/schema/kernel-4">'
                '<creators><creator><creatorName>Ana Example</creatorName></creator></creators>'
                '<titles><title>Climate observations</title></titles>'
                '<publicationYear>2024</publicationYear>'
                '</resource>'
            ),
        }],
    }

    metadata = extract_structured_document_metadata(repository)

    assert metadata["title"][0] == "Climate observations"
    assert metadata["date_published"][0] == "2024"
    assert metadata["creators"][0][0]["name"] == "Ana Example"


def test_prompt_represents_all_read_sources_without_stopping_at_first_large_file():
    source_files = [
        {"path": f"docs/metadata-{index}.md", "status": "read", "content": "x" * 2_000}
        for index in range(40)
    ]

    prompt = build_prompt({"metadata_files": source_files})

    assert all(f"metadata-{index}.md" in prompt for index in range(40))
