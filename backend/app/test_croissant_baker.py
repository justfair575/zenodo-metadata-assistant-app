"""Teste de integração: gera um Croissant a partir de um CSV pequeno.

Requer ``mlcroissant`` e ``croissant-baker``; é ignorado se não existirem.
"""

import tempfile
from pathlib import Path

import pytest

pytest.importorskip("mlcroissant")
pytest.importorskip("croissant_baker")

from app.croissant_generator import build_croissant  # noqa: E402
from app.metadata_schema import ExtractedMetadata, MetadataField  # noqa: E402


def confirmed(value):
    return MetadataField(
        suggested_value=value,
        value=value,
        source="manual",
        evidence="Test",
        confidence=1,
        status="confirmed",
    )


def test_build_croissant_from_small_csv():
    metadata = ExtractedMetadata(
        title=confirmed("Iris dataset"),
        description=confirmed(
            "Dataset containing flower measurements and species."
        ),
        creators=confirmed([{
            "creator_type": "person",
            "name": "Test creator",
            "orcid_id": "0000-0002-1825-0097",
        }]),
        license=confirmed("MIT"),
        date_published=confirmed("2020-01-01"),
        dataset_type=confirmed("Tabular dataset"),
        data_modality=confirmed("Tabular"),
    )

    with tempfile.TemporaryDirectory() as temp_dir:
        directory = Path(temp_dir)
        csv_file = directory / "iris.csv"
        csv_file.write_text(
            "sepal_length,sepal_width,species\n"
            "5.1,3.5,setosa\n"
            "4.9,3.0,setosa\n"
            "6.2,3.4,versicolor\n",
            encoding="utf-8",
        )

        inspection = {
            "dataset": {
                "path": "iris.csv",
                "size": csv_file.stat().st_size,
                "format": ".csv",
                "encoding": "utf-8",
                "delimiter": ",",
                "number_of_records": 3,
                "number_of_columns": 3,
            }
        }

        result = build_croissant(
            dataset_directory=directory,
            dataset_relative_path="iris.csv",
            output_path=directory / "croissant.json",
            source_content_url=(
                "https://raw.githubusercontent.com/"
                "mwaskom/seaborn-data/master/iris.csv"
            ),
            repository_url="https://github.com/mwaskom/seaborn-data",
            metadata=metadata,
            inspection=inspection,
        )

        assert result["name"] == "Iris dataset"
        assert result["creator"][0]["identifier"] == "0000-0002-1825-0097"
        assert result["distribution"]
        assert (directory / "croissant.json").exists()
