import pytest
from fastapi import HTTPException

from app.github_service import _inspect_json_records


def test_inspect_json_array_of_objects():
    result = _inspect_json_records(
        '[{"id": 1, "label": "cat"}, {"id": 2, "label": "dog"}]',
        ".json",
    )

    assert result["number_of_records"] == 2
    assert result["number_of_columns"] == 2
    assert result["columns"] == [
        {"name": "id", "inferred_type": "integer", "missing_values": 0},
        {"name": "label", "inferred_type": "string", "missing_values": 0},
    ]
    assert result["sample_rows"][0] == {"id": "1", "label": "cat"}


def test_inspect_json_wrapped_records_and_missing_values():
    result = _inspect_json_records(
        '{"metadata": {"source": "test"}, "records": [{"id": 1}, {"label": "dog"}]}',
        ".json",
    )

    assert result["number_of_records"] == 2
    assert result["number_of_columns"] == 2
    assert result["columns"][0]["missing_values"] == 1
    assert result["columns"][1]["missing_values"] == 1


def test_inspect_json_lines_accepts_scalar_records():
    result = _inspect_json_records('{"text": "hello"}\n42\n', ".jsonl")

    assert result["number_of_records"] == 2
    assert result["number_of_columns"] == 2
    assert result["sample_rows"] == [
        {"text": "hello"},
        {"value": "42"},
    ]


def test_inspect_invalid_json_raises_actionable_error():
    with pytest.raises(HTTPException) as error:
        _inspect_json_records('{"data": [}', ".json")

    assert error.value.status_code == 422


# ---------------------------------------------------------------------------
# CSV/TSV e inferência de tipos
# ---------------------------------------------------------------------------

from app.github_service import (  # noqa: E402
    _inspect_delimited_text,
    _inspect_text_lines,
    infer_column_type,
    raw_github_url,
)


def test_inspect_csv_detects_semicolon_and_missing_values():
    result = _inspect_delimited_text(
        "id;name;score\n1;Ana;3.5\n2;NA;4\n3;Rui;\n",
        ".csv",
    )

    assert result["delimiter"] == ";"
    assert result["number_of_records"] == 3
    columns = {c["name"]: c for c in result["columns"]}
    assert columns["id"]["inferred_type"] == "integer"
    assert columns["score"]["inferred_type"] == "number"
    assert columns["name"]["missing_values"] == 1
    assert columns["score"]["missing_values"] == 1


def test_inspect_csv_rejects_duplicate_columns():
    with pytest.raises(HTTPException) as error:
        _inspect_delimited_text("a,a\n1,2\n", ".csv")

    assert error.value.status_code == 422


def test_inspect_text_lines_ignores_blank_lines():
    result = _inspect_text_lines("one\n\ntwo\n")

    assert result["number_of_records"] == 2
    assert result["sample_rows"] == [{"text": "one"}, {"text": "two"}]


def test_infer_column_type_order():
    assert infer_column_type(["true", "False"]) == "boolean"
    assert infer_column_type(["1", "2"]) == "integer"
    assert infer_column_type(["1", "2.5"]) == "number"
    assert infer_column_type(["1", "x"]) == "string"
    assert infer_column_type(["", "NA"]) == "unknown"


def test_raw_github_url_quotes_each_part():
    assert raw_github_url("o", "r", "abc", "dir/a b.csv") == (
        "https://raw.githubusercontent.com/o/r/abc/dir/a%20b.csv"
    )
