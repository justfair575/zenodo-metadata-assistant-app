"""Quality checks for tabular datasets used by the metadata workflow."""

from collections import Counter
from typing import Any


def assess_dataset_quality(dataset: dict[str, Any]) -> dict[str, Any]:
    """Return actionable issues; only structural problems block app usage."""
    errors: list[str] = []
    warnings: list[str] = []
    columns = dataset.get("columns") or []
    rows = dataset.get("sample_rows") or []

    if not columns:
        errors.append("O dataset não tem colunas identificáveis.")
    if dataset.get("number_of_records", 0) <= 0:
        errors.append("O dataset não contém registos de dados.")

    names = [str(column.get("name", "")).strip() for column in columns]
    if any(not name for name in names):
        errors.append("Existem colunas sem nome.")
    duplicates = [name for name, count in Counter(names).items() if name and count > 1]
    if duplicates:
        errors.append("Existem nomes de colunas duplicados: " + ", ".join(duplicates) + ".")

    row_count = dataset.get("number_of_records", 0)
    for column in columns:
        missing = column.get("missing_values", 0)
        if row_count and missing == row_count:
            warnings.append(f'A coluna "{column.get("name", "")}" não tem valores preenchidos.')
        elif row_count and missing / row_count >= 0.5:
            warnings.append(f'A coluna "{column.get("name", "")}" tem pelo menos 50% de valores em falta.')

    if not rows and row_count:
        warnings.append("Não foi possível gerar uma amostra dos registos.")

    return {"valid": not errors, "errors": errors, "warnings": warnings}
