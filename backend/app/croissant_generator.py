"""Geração do ficheiro Croissant (JSON-LD) a partir dos metadados confirmados.

O Croissant Baker gera a estrutura técnica (ficheiros, campos, SHA-256) e
este módulo acrescenta os valores confirmados pelo utilizador. O resultado é
validado com mlcroissant antes de ser devolvido.
"""

import json
import hashlib
import re
from pathlib import Path
from typing import Any

import mlcroissant as mlc

from fastapi import HTTPException

from croissant_baker.metadata_generator import MetadataGenerator

from app.metadata_schema import (
    CreatorIdentity,
    ExtractedMetadata,
    MetadataField,
    REQUIRED_FIELDS,
)
from app.metadata_validation import is_empty


def resolve_dataset_path(directory: str | Path, relative_path: str) -> Path:
    """Resolve ``relative_path`` dentro de ``directory`` (anti path-traversal).

    Rejeita caminhos absolutos, unidades Windows, ``..`` e barras invertidas,
    e confirma que o caminho final continua dentro da pasta indicada.
    """

    directory = Path(directory).resolve()
    path = Path(relative_path)

    if (
            path.is_absolute()
            or path.drive
            or ".." in path.parts
            or "\\" in relative_path
    ):
        raise HTTPException(
            status_code=422,
            detail="Caminho do dataset inválido.",
        )

    resolved = (directory / path).resolve()

    try:
        resolved.relative_to(directory)

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail="Caminho do dataset fora da pasta temporária.",
        ) from exc

    return resolved


def get_confirmed_value(
        metadata: ExtractedMetadata,
        field_name: str,
) -> Any:

    field = getattr(metadata, field_name)

    if not isinstance(field, MetadataField):
        raise HTTPException(
            status_code=422,
            detail=f"Formato inválido no campo '{field_name}'.",
        )

    if field.status != "confirmed" or is_empty(field.value):
        raise HTTPException(
            status_code=422,
            detail=(
                f"O campo '{field_name}' tem de estar confirmado "
                "e conter um valor."
            ),
        )

    return field.value


def get_optional_confirmed_value(
        metadata: ExtractedMetadata,
        field_name: str,
) -> Any | None:

    field = getattr(metadata, field_name)

    if (
            isinstance(field, MetadataField)
            and field.status == "confirmed"
            and not is_empty(field.value)
    ):
        return field.value

    return None


def normalize_creators(value: Any) -> list[dict[str, str]]:
    """
    Normaliza os criadores confirmados.

    Aceita CreatorIdentity (a representação usada pelo schema atual)
    e dicionários. Cada criador confirmado tem de indicar explicitamente
    person/organization e o identificador correspondente.
    """

    if isinstance(value, str):
        value = [value]

    if not isinstance(value, list) or not value:
        raise HTTPException(
            status_code=422,
            detail="É necessário indicar pelo menos um criador.",
        )

    creators: list[dict[str, str]] = []

    for index, creator in enumerate(value, start=1):

        if isinstance(creator, CreatorIdentity):
            creator_data = creator.model_dump(exclude_none=True)

        elif isinstance(creator, dict):
            creator_data = {
                str(key): item
                for key, item in creator.items()
                if item is not None
            }

        else:
            raise HTTPException(
                status_code=422,
                detail=f"O criador {index} tem um formato inválido.",
            )

        name = creator_data.get("name")
        creator_type = creator_data.get("creator_type")
        orcid_id = creator_data.get("orcid_id")
        ror_id = creator_data.get("ror_id")

        if not isinstance(name, str) or not name.strip():
            raise HTTPException(
                status_code=422,
                detail=f"O criador {index} tem de possuir um nome.",
            )

        if creator_type == "person":

            if not orcid_id or ror_id:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"O criador {index} é uma pessoa e necessita "
                        "de ORCID, sem ROR."
                    ),
                )

        elif creator_type == "organization":

            if not ror_id or orcid_id:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"O criador {index} é uma organização e necessita "
                        "de ROR, sem ORCID."
                    ),
                )

        else:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"O criador {index} tem de indicar creator_type "
                    "como 'person' ou 'organization'."
                ),
            )

        normalized = {
            "creator_type": creator_type,
            "name": name.strip(),
        }

        if creator_type == "person":
            normalized["orcid_id"] = str(orcid_id).strip()

        else:
            normalized["ror_id"] = str(ror_id).strip()

        creators.append(normalized)

    return creators


def build_croissant_creators(
        creators: list[dict[str, str]],
) -> list[dict[str, str]]:
    """Constrói entidades schema.org Person/Organization com ORCID/ROR."""

    result: list[dict[str, str]] = []

    for creator in creators:

        if creator["creator_type"] == "organization":

            result.append({
                "@type": "sc:Organization",
                "name": creator["name"],
                "identifier": creator["ror_id"],
            })

        else:

            result.append({
                "@type": "sc:Person",
                "name": creator["name"],
                "identifier": creator["orcid_id"],
            })

    return result


def normalize_string_list(value: Any) -> list[str]:

    if isinstance(value, str):
        value = [value]

    if not isinstance(value, list):
        raise HTTPException(
            status_code=422,
            detail="O valor tem de ser texto ou uma lista de textos.",
        )

    return [
        str(item).strip()
        for item in value
        if str(item).strip()
    ]


def add_property(
        metadata: dict,
        name: str,
        value: Any,
) -> None:

    if is_empty(value):
        return

    properties = metadata.setdefault("additionalProperty", [])

    properties.append({
        "@type": "PropertyValue",
        "name": name,
        "value": value,
    })


def build_croissant(
        dataset_directory: str | Path,
        dataset_relative_path: str,
        output_path: str | Path,
        source_content_url: str,
        repository_url: str,
        metadata: ExtractedMetadata,
        inspection: dict,
        source_file_bytes: bytes | None = None,
) -> dict:
    """
    Gera Croissant com Croissant Baker e valida o documento final.

    dataset_directory:
        Diretório local temporário que contém o dataset.

    dataset_relative_path:
        Caminho do ficheiro relativamente ao diretório temporário.

    output_path:
        Caminho onde será guardado o croissant.json.

    source_content_url:
        URL do ficheiro no commit específico do GitHub.

    repository_url:
        URL do repositório GitHub.

    metadata:
        Metadados da aplicação, com estados de confirmação.

    inspection:
        Resultado de inspect_dataset_in_repository().
    """

    # 1. Validar os sete campos obrigatórios.

    values = {
        field_name: get_confirmed_value(metadata, field_name)
        for field_name in REQUIRED_FIELDS
    }

    # 2. Validar o ficheiro local.

    dataset_directory = Path(dataset_directory).resolve()
    output_path = Path(output_path).resolve()

    relative_path = Path(dataset_relative_path)
    local_dataset = resolve_dataset_path(
        dataset_directory,
        dataset_relative_path,
    )

    if not local_dataset.is_file():
        raise HTTPException(
            status_code=404,
            detail="O ficheiro local do dataset não foi encontrado.",
        )

    # 3. Obter informação técnica da inspeção.

    dataset_info = inspection.get("dataset", {})

    dataset_format = dataset_info.get("format")

    if dataset_format not in {".csv", ".tsv", ".xlsx", ".xls"}:
        raise HTTPException(
            status_code=422,
            detail="São suportados CSV, TSV, XLSX e XLS.",
        )

    if dataset_info.get("path") is None:
        raise HTTPException(
            status_code=422,
            detail="A inspeção não identifica o caminho do dataset.",
        )

    # 4. Preparar os dados confirmados para o Baker.

    creators = normalize_creators(values["creators"])

    keywords = get_optional_confirmed_value(
        metadata,
        "keywords",
    )

    language = get_optional_confirmed_value(
        metadata,
        "language",
    )

    date_published = str(
        values["date_published"]
    ).strip()

    # 5. Criar o MetadataGenerator.

    # O Baker recebe apenas os nomes. As entidades tipadas e os
    # identificadores ORCID/ROR são acrescentados ao JSON-LD final.

    baker_creators = [
        {"name": creator["name"]}
        for creator in creators
    ]

    generator = MetadataGenerator(
        dataset_path=str(dataset_directory),
        name=str(values["title"]),
        description=str(values["description"]),
        url=repository_url,
        license=str(values["license"]),
        date_published=date_published,
        creators=baker_creators,
        keywords=(
            normalize_string_list(keywords)
            if keywords
            else None
        ),
        in_language=(
            normalize_string_list(language)
            if language
            else None
        ),
        count_csv_rows=True,
        includes=[relative_path.as_posix()],
    )

    # 6. Gerar e guardar o documento inicial.
    # A validação será feita depois de integrar os campos da aplicação.

    output_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    try:
        generator.save_metadata(
            str(output_path),
            validate=False,
        )

    except Exception as exc:
        raise HTTPException(
            status_code=422,
            detail=(
                "O Croissant Baker não conseguiu gerar os metadados: "
                f"{exc}"
            ),
        ) from exc

    if not output_path.is_file():
        raise HTTPException(
            status_code=500,
            detail="O Croissant Baker não criou o ficheiro de saída.",
        )

    # 7. Ler o JSON-LD gerado pelo Baker.

    try:
        with output_path.open("r", encoding="utf-8") as file:
            croissant = json.load(file)

    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=500,
            detail="Não foi possível ler o JSON-LD gerado.",
        ) from exc

    # 8. Remover defaults que o Baker possa acrescentar sem confirmação.
    # A aplicação ainda não recolhe version, citeAs, publisher,
    # dateCreated ou dateModified como metadados confirmados.
    # Não devemos publicar esses valores como se fossem factos fornecidos.

    for unconfirmed_field in (
            "version",
            "citeAs",
            "publisher",
            "dateCreated",
            "dateModified",
    ):
        croissant.pop(unconfirmed_field, None)

    # 9. Substituir o contentUrl local pelo URL do commit GitHub.
    # O SHA-256 calculado pelo Baker é preservado.

    distributions = croissant.get("distribution", [])

    if not distributions:
        raise HTTPException(
            status_code=422,
            detail="O Croissant Baker não criou uma distribuição.",
        )

    for distribution in distributions:
        distribution["contentUrl"] = source_content_url
        if dataset_format in {".xlsx", ".xls"}:
            # Baker inspects a temporary CSV view; the published resource remains Excel.
            distribution["encodingFormat"] = (
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                if dataset_format == ".xlsx" else "application/vnd.ms-excel"
            )
            distribution["name"] = Path(dataset_info["path"]).name
            if source_file_bytes is not None:
                distribution["contentSize"] = str(len(source_file_bytes))
                distribution["sha256"] = hashlib.sha256(source_file_bytes).hexdigest()

    # Keep Baker's CSV-derived schema descriptions aligned with the actual
    # Excel resource and the inspected row count.
    for record_set in croissant.get("recordSet", []):
        description = record_set.get("description")
        if isinstance(description, str):
            record_set["description"] = description.replace(
                relative_path.name,
                Path(dataset_info["path"]).name,
            )
            if dataset_info.get("number_of_records") is not None:
                record_set["description"] = re.sub(
                    r"\(\d+ rows\)",
                    f"({dataset_info['number_of_records']} rows)",
                    record_set["description"],
                )

    # 10. Garantir os valores confirmados pelo utilizador no documento final.

    croissant["name"] = values["title"]
    croissant["description"] = values["description"]
    croissant["url"] = repository_url
    croissant["datePublished"] = date_published

    croissant["creator"] = build_croissant_creators(creators)

    # 11. Acrescentar os campos específicos da aplicação.

    add_property(
        croissant,
        "Dataset type",
        values["dataset_type"],
    )

    add_property(
        croissant,
        "Data modality",
        values["data_modality"],
    )

    add_property(
        croissant,
        "Number of records",
        dataset_info.get("number_of_records"),
    )

    add_property(
        croissant,
        "Number of columns",
        dataset_info.get("number_of_columns"),
    )

    add_property(
        croissant,
        "File format",
        dataset_format.lstrip(".").upper(),
    )

    add_property(
        croissant,
        "File encoding",
        dataset_info.get("encoding"),
    )

    add_property(
        croissant,
        "Delimiter",
        dataset_info.get("delimiter"),
    )

    machine_learning_task = get_optional_confirmed_value(
        metadata,
        "machine_learning_task",
    )

    if machine_learning_task:
        add_property(
            croissant,
            "Machine learning task",
            machine_learning_task,
        )

    # 12. Guardar o documento final.

    try:
        with output_path.open("w", encoding="utf-8") as file:
            json.dump(
                croissant,
                file,
                ensure_ascii=False,
                indent=2,
            )

    except OSError as exc:
        raise HTTPException(
            status_code=500,
            detail="Não foi possível guardar o documento Croissant.",
        ) from exc

    # 13. Validar o documento FINAL com mlcroissant.

    try:
        validated_dataset = mlc.Dataset(
            jsonld=str(output_path),
        )

        # Forçar a leitura dos metadados.
        validated_dataset.metadata.to_json()

    except Exception as exc:
        raise HTTPException(
            status_code=422,
            detail=(
                "O documento final não passou na validação mlcroissant: "
                f"{exc}"
            ),
        ) from exc

    return croissant
