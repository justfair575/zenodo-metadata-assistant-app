"""Extração de metadados: combina o LLM com regras determinísticas.

Ordem de precedência das sugestões (da mais para a menos fiável):
    1. Metadados estruturados explícitos (CITATION.cff, datacite.xml, ...).
    2. Regras determinísticas (título do README, licença, inspeção do ficheiro).
    3. Sugestão do LLM (Ollama) para o que ficou por preencher.

Todas as sugestões ficam com ``status="suggested"``: só o utilizador confirma.
"""

from pathlib import Path
from typing import Any
import configparser
import json
import re
import tomllib
import unicodedata
import xml.etree.ElementTree as ET
from datetime import date

import yaml

from app.ollama_service import extract_with_ollama
from app.metadata_schema import ExtractedMetadata, MetadataField, REQUIRED_FIELDS
from app.metadata_validation import KNOWN_SPDX_LICENSES, is_empty, validate_license


FIELD_NAMES = [
    "title", "description", "creators", "license", "date_published",
    "keywords", "dataset_type", "machine_learning_task", "data_modality",
    "language", "number_of_records",
]

# Tokens explícitos, não palavras genéricas que possam causar falsos positivos.
# Etiquetas XML que agrupam registos de criadores.
CREATOR_CONTAINER_KEYS = {
    "creator",
    "author",
    "contributor",
    "maintainer",
}

LANGUAGE_NAME_TOKENS = {
    "en": {"english", "eng", "anglais"},
    "pt": {"portuguese", "portugues", "português"},
    "es": {"spanish", "espanol", "español", "castilian"},
    "fr": {"french", "francais", "français"},
    "de": {"german", "deutsch"},
    "it": {"italian", "italiano"},
    "nl": {"dutch", "nederlands"},
    "ja": {"japanese", "nihongo"},
    "zh": {"chinese", "mandarin"},
    "ar": {"arabic"},
    "ru": {"russian"},
    "ko": {"korean"},
    "hi": {"hindi"},
}

def has_value(value: Any) -> bool:
    """Inverso de ``is_empty`` (0 e False contam como valores reais)."""

    return not is_empty(value)


def normalize_field(field: Any) -> MetadataField:
    """Converte a saída do LLM num ``MetadataField`` sempre "suggested"."""

    if isinstance(field, MetadataField):
        result = field
    elif isinstance(field, dict):
        result = MetadataField.model_validate(field)
    else:
        result = MetadataField(value=field, suggested_value=field)

    # Campos extraídos devem continuar como sugestões, nunca confirmação.
    if not has_value(result.suggested_value) and has_value(result.value):
        result.suggested_value = result.value
    if not has_value(result.suggested_value):
        result.suggested_value = [] if isinstance(result.value, list) else None
    if result.status == "confirmed":
        result.status = "suggested"
    return result


def field_has_value(field: MetadataField) -> bool:
    """O campo tem sugestão? (o valor confirmado só existe após revisão)."""

    return has_value(field.suggested_value)


def set_deterministic_suggestion(
        field: MetadataField,
        value: Any,
        source: str,
        evidence: str,
        confidence: float,
        force: bool = False,
) -> None:
    """Define uma sugestão determinística.

    Só substitui uma sugestão existente (por exemplo, a do LLM) se
    ``force=True``; o campo fica sempre por confirmar (``value=None``).
    """

    if has_value(field.suggested_value) and not force:
        return
    field.suggested_value = value
    field.value = None
    field.source = source
    field.evidence = evidence
    field.confidence = confidence
    field.status = "suggested"


def documentation_sources(repository_data: dict) -> list[dict[str, str]]:
    """Ficheiros de documentação lidos com sucesso (com conteúdo de texto)."""

    return [
        item
        for item in repository_data.get("metadata_files", [])
        if item.get("status") == "read"
           and isinstance(item.get("content"), str)
    ]


def _metadata_text(value: Any) -> str | None:
    """Extrai um texto simples de um valor aninhado (str, lista ou dict)."""

    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, str) and value.strip():
        return value.strip()
    if isinstance(value, list):
        return next(
            (text for item in value if (text := _metadata_text(item))),
            None,
        )
    if isinstance(value, dict):
        preferred_keys = {
            "name",
            "title",
            "description",
            "abstract",
            "value",
            "id",
            "url",
            "path",
            "spdxid",
            "licenseidentifier",
            "rightsuri",
            "identifier",
            "creatorname",
            "fullname",
        }
        for key, item in value.items():
            if _normalized_key(key) not in preferred_keys:
                continue
            result = _metadata_text(item)
            if result:
                return result
    return None


def _normalized_key(value: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value).lower())


def _find_metadata_value(document: Any, aliases: set[str]) -> Any:
    """Procura, em profundidade, a primeira chave que corresponde a um alias."""

    if isinstance(document, dict):
        for key, value in document.items():
            if _normalized_key(key) in aliases and has_value(value):
                return value
        for value in document.values():
            found = _find_metadata_value(value, aliases)
            if has_value(found):
                return found
    elif isinstance(document, list):
        for item in document:
            found = _find_metadata_value(item, aliases)
            if has_value(found):
                return found
    return None


def _parse_metadata_document(path: str, content: str) -> Any:
    """Interpreta o ficheiro conforme a extensão (pode lançar erros de parsing)."""

    suffix = Path(path).suffix.lower()
    if suffix in {".yaml", ".yml", ".cff"}:
        return yaml.safe_load(content)
    if suffix == ".toml":
        return tomllib.loads(content)
    if suffix in {".json", ".jsonld"}:
        return json.loads(content)
    if suffix == ".xml":
        root = ET.fromstring(content)
        return {_xml_local_name(root.tag): _xml_element_value(root)}
    if suffix in {".ini", ".cfg"}:
        parser = configparser.ConfigParser(interpolation=None)
        parser.read_string(content)
        return {
            section: dict(parser[section])
            for section in parser.sections()
        }
    if suffix == ".bib":
        return {
            key.lower(): value.strip().strip("{}\"")
            for key, value in re.findall(
                r"\b(title|author|year|date|abstract|keywords|language|license)\s*=\s*(\{[^{}]*\}|\"[^\"]*\")",
                content,
                flags=re.IGNORECASE,
            )
        }
    return None


def _xml_local_name(tag: str) -> str:
    """Remove an XML namespace so DataCite and schema.org keys are matchable."""
    return tag.rsplit("}", 1)[-1]


def _xml_element_value(element: ET.Element) -> Any:
    """Convert XML nodes to a small JSON-like structure for alias matching."""
    result: dict[str, Any] = {
        _xml_local_name(key): value
        for key, value in element.attrib.items()
    }
    for child in element:
        key = _xml_local_name(child.tag)
        value = _xml_element_value(child)
        if key in result:
            if not isinstance(result[key], list):
                result[key] = [result[key]]
            result[key].append(value)
        else:
            result[key] = value

    text = (element.text or "").strip()
    if result:
        if text:
            result.setdefault("value", text)
        return result
    return text


def _find_dataset_node(document: Any) -> dict[str, Any] | None:
    """Encontra o primeiro nó com ``@type``/``type`` Dataset (schema.org)."""

    if isinstance(document, dict):
        types = document.get("@type") or document.get("type")
        if isinstance(types, str):
            types = [types]
        if isinstance(types, list) and any(
                "dataset" in str(item).lower()
                for item in types
        ):
            return document
        for value in document.values():
            found = _find_dataset_node(value)
            if found:
                return found
    elif isinstance(document, list):
        for item in document:
            found = _find_dataset_node(item)
            if found:
                return found
    return None


# Extensões de ficheiros de metadados que sabemos interpretar.
STRUCTURED_EXTENSIONS = {
    ".json", ".jsonld", ".yaml", ".yml", ".toml", ".cff",
    ".xml", ".bib", ".ini", ".cfg",
}

# Para cada campo, as chaves (normalizadas) que o identificam em
# CITATION.cff, DataCite, schema.org, datapackage.json, etc.
FIELD_ALIASES: dict[str, set[str]] = {
    "title": {"title", "titles", "datasetname", "datatitle"},
    "description": {"description", "descriptions", "abstract", "datasetdescription", "summary"},
    "keywords": {"keywords", "keyword", "subject", "subjects"},
    "dataset_type": {"datasettype", "typeofdataset"},
    "machine_learning_task": {"machinelearningtask", "mltask", "predictiontask"},
    "data_modality": {"datamodality", "modality"},
    "number_of_records": {
        "numberofrecords", "recordcount", "rowcount", "numrecords", "numexamples",
    },
    "date_published": {
        "datepublished", "dateissued", "datereleased", "publicationdate",
        "publicationyear", "year", "date", "created", "released",
    },
    "language": {"inlanguage", "language", "languages"},
    "creators": {
        "creator", "creators", "author", "authors", "creatorname", "authorname",
        "contributor", "contributors", "maintainer", "maintainers",
    },
    "license": {
        "license", "licenses", "licenseurl", "licenseid", "spdxid",
        "licensename", "rights", "rightslist",
    },
}

# Campos cujo valor final é um simples texto.
TEXT_FIELDS = {
    "title", "description", "date_published", "license",
    "dataset_type", "data_modality",
}


def _normalize_number_of_records(value: Any) -> int | None:
    text_value = _metadata_text(value)
    if not text_value:
        return value  # comportamento original: sem texto, mantém o valor
    try:
        return int(text_value.replace(",", "").replace("_", ""))
    except ValueError:
        return None


def _normalize_keywords(value: Any) -> list[str] | None:
    if isinstance(value, str):
        return [item.strip() for item in re.split(r"[,;]", value) if item.strip()]
    if isinstance(value, list):
        return [
            item.strip()
            for item in value
            if isinstance(item, str) and item.strip()
        ]
    return None


def _normalize_language(value: Any) -> list[str] | None:
    if isinstance(value, str):
        return [value.strip()]
    if isinstance(value, dict):
        language_name = _metadata_text(value)
        return [language_name] if language_name else None
    if isinstance(value, list):
        names = [
            _metadata_text(item) if isinstance(item, dict) else item
            for item in value
        ]
        return [item for item in names if isinstance(item, str) and item.strip()]
    return None


def _normalize_creator_entry(item: dict) -> dict | None:
    """Converte um autor de CITATION.cff/DataCite/schema.org num criador."""

    given = _metadata_text(item.get("given-names") or item.get("givenName"))
    family = _metadata_text(item.get("family-names") or item.get("familyName"))
    creator = dict(item)

    creator_name = _metadata_text(
        item.get("creatorName")
        or item.get("creator_name")
        or item.get("name")
    )
    if creator_name and "name" not in creator:
        creator["name"] = creator_name
    if "name" not in creator and (given or family):
        creator["name"] = " ".join(part for part in (given, family) if part)

    orcid = _metadata_text(
        creator.get("orcid_id")
        or creator.get("orcid")
        or creator.get("identifier")
    )
    if orcid and "orcid_id" not in creator:
        creator["orcid_id"] = orcid
    if creator.get("orcid_id") and not creator.get("creator_type"):
        creator["creator_type"] = "person"

    return creator if creator.get("name") else None


def _normalize_creators(value: Any) -> list[dict] | None:
    if isinstance(value, dict):
        # Ex.: DataCite {"creators": {"creator": [...]}}
        nested = next(
            (
                item
                for key, item in value.items()
                if _normalized_key(key) in CREATOR_CONTAINER_KEYS
            ),
            None,
        )
        value = nested if nested is not None else value
        if isinstance(value, dict):
            value = [value]

    if isinstance(value, str):
        return [
            {"name": name}
            for name in (
                item.strip() for item in re.split(r"\s+and\s+", value)
            )
            if name
        ]

    if isinstance(value, list):
        creators = []
        for item in value:
            if isinstance(item, str):
                creators.append({"name": item.strip()})
            elif isinstance(item, dict):
                creator = _normalize_creator_entry(item)
                if creator:
                    creators.append(creator)
        return creators

    return None


def _normalize_structured_value(field_name: str, value: Any) -> Any:
    """Normaliza o valor bruto encontrado num ficheiro para o formato do campo."""

    if field_name in TEXT_FIELDS:
        value = _metadata_text(value)
    elif field_name == "number_of_records":
        value = _normalize_number_of_records(value)
    elif field_name == "keywords":
        value = _normalize_keywords(value)
    elif field_name == "language":
        value = _normalize_language(value)
    elif field_name == "creators":
        value = _normalize_creators(value)

    # Licenças que não passam a validação (texto livre) não são sugeridas.
    if field_name == "license" and value and validate_license(value):
        value = None
    if isinstance(value, date):
        value = value.isoformat()
    return value


def _structured_evidence_records(repository_data: dict) -> list[dict[str, Any]]:
    """Percorre todos os ficheiros estruturados lidos e recolhe os factos.

    Cada registo tem ``field``, ``value``, ``source`` e ``evidence``. Ficheiros
    ilegíveis ou com sintaxe inválida são ignorados.
    """

    records: list[dict[str, Any]] = []

    for source in documentation_sources(repository_data):
        path = source["path"]
        if Path(path).suffix.lower() not in STRUCTURED_EXTENSIONS:
            continue

        try:
            document = _parse_metadata_document(path, source["content"])
        except (
                configparser.Error,
                json.JSONDecodeError,
                tomllib.TOMLDecodeError,
                yaml.YAMLError,
                ET.ParseError,
        ):
            continue
        if not isinstance(document, (dict, list)):
            continue

        for field_name, aliases in FIELD_ALIASES.items():
            value = _find_metadata_value(document, aliases)

            # Título: se não houver chave "title", usar o "name" do nó Dataset.
            if (
                    field_name == "title"
                    and not has_value(value)
                    and isinstance(document, dict)
            ):
                dataset_node = _find_dataset_node(document)
                value = document.get("name") or (
                    dataset_node.get("name") if dataset_node else None
                )

            value = _normalize_structured_value(field_name, value)

            if has_value(value):
                records.append({
                    "field": field_name,
                    "value": value,
                    "source": path,
                    "evidence": (
                        f"Valor indicado explicitamente em metadados "
                        f"estruturados de {path}."
                    ),
                })

    return records


def extract_structured_document_metadata(
        repository_data: dict,
        *,
        all_matches: bool = False,
) -> dict[str, tuple[Any, str, str]] | list[dict[str, Any]]:
    """Extrai metadados de ficheiros estruturados (CFF, JSON, XML, TOML, ...).

    - ``all_matches=True``: lista com todos os factos encontrados (usada para
      dar contexto ao LLM).
    - ``all_matches=False``: dicionário ``campo -> (valor, fonte, evidência)``
      com a primeira ocorrência de cada campo.
    """

    records = _structured_evidence_records(repository_data)

    if all_matches:
        return records

    extracted: dict[str, tuple[Any, str, str]] = {}
    for record in records:
        extracted.setdefault(
            record["field"],
            (record["value"], record["source"], record["evidence"]),
        )
    return extracted


def _readme_title_and_description(
        repository_data: dict,
) -> tuple[tuple[str, str] | None, tuple[str, str] | None]:
    readme = next(
        (
            source for source in documentation_sources(repository_data)
            if Path(source["path"]).name.lower().startswith("readme")
        ),
        None,
    )
    if not readme:
        return None, None

    lines = readme["content"].splitlines()
    title = None
    title_index = -1
    for index, line in enumerate(lines):
        heading = re.match(r"^\s*#\s+(.+?)\s*#*\s*$", line)
        if heading:
            title = heading.group(1).strip()
            title_index = index
            break

    description = None
    for line in lines[title_index + 1:]:
        paragraph = line.strip()
        if not paragraph or paragraph.startswith(("#", "[![", "<")):
            continue
        if paragraph.startswith("!["):
            continue
        description = re.sub(r"\s+", " ", paragraph)
        break

    path = readme["path"]
    title_result = (
        (title, path) if title else None
    )
    description_result = (
        (description, path) if description else None
    )
    return title_result, description_result


def generate_title_from_filename(dataset_path: str | None) -> str | None:
    """"iris_data-v2.csv" -> "Iris Data V2" (título de último recurso)."""

    if not dataset_path:
        return None
    stem = Path(dataset_path).stem
    stem = re.sub(r"[_-]+", " ", stem)
    stem = re.sub(r"\s+", " ", stem).strip()
    if not stem:
        return None
    return " ".join(word.capitalize() for word in stem.split())


def infer_language_from_names(repository_data: dict, dataset_inspection: dict | None) -> tuple[str, str] | None:
    """Prevê o idioma só pelos nomes (repositório/ficheiro): baixa confiança.

    Só devolve resultado quando os nomes apontam para um único idioma.
    """

    repository = repository_data.get("repository", {})
    repository_name = str(repository.get("full_name") or "")
    dataset_path = str((dataset_inspection or {}).get("path") or "")
    combined = f"{repository_name} {dataset_path}".lower()
    normalized_names = unicodedata.normalize("NFKD", combined)
    normalized_names = "".join(
        character for character in normalized_names
        if not unicodedata.combining(character)
    )
    tokens = set(re.findall(r"[a-z]+", normalized_names))

    matches: list[tuple[str, str]] = []
    for code, names in LANGUAGE_NAME_TOKENS.items():
        if tokens.intersection(names):
            matches.append((code, f"encontra o termo explícito '{sorted(tokens.intersection(names))[0]}'"))

    # Sufixos isolados são aceites apenas quando delimitados por separadores.
    suffix_map = {"en": "en", "pt": "pt", "es": "es", "fr": "fr", "de": "de", "it": "it", "nl": "nl", "ja": "ja", "zh": "zh"}
    for code, suffix in suffix_map.items():
        if re.search(rf"(?:^|[/_.-]){suffix}(?:$|[/_.-])", combined):
            matches.append((code, f"encontra o sufixo de idioma '-{suffix}' ou '_{suffix}'"))

    distinct = {code for code, _ in matches}
    if len(distinct) != 1:
        return None
    code = next(iter(distinct))
    reason = next(reason for matched_code, reason in matches if matched_code == code)
    return code, reason


def apply_deterministic_metadata(
        metadata: ExtractedMetadata,
        repository_data: dict,
        dataset_inspection: dict | None = None,
) -> None:
    """Aplica as regras determinísticas por cima das sugestões do LLM.

    Metadados estruturados explícitos têm prioridade máxima (0.98) e
    substituem o LLM; as restantes regras só preenchem campos vazios.
    """

    # ``dataset_inspection`` pode vir com ou sem o nível {"dataset": {...}}.
    dataset = (dataset_inspection or {}).get("dataset", dataset_inspection or {})
    dataset_path = dataset.get("path")
    structured = extract_structured_document_metadata(repository_data)
    readme_title, readme_description = _readme_title_and_description(repository_data)

    for field_name, (value, source, evidence) in structured.items():
        set_deterministic_suggestion(
            getattr(metadata, field_name),
            value,
            source,
            evidence,
            0.98,
            force=True,
        )

    if readme_title:
        title, source = readme_title
        set_deterministic_suggestion(
            metadata.title,
            title,
            source,
            f"Título extraído do cabeçalho principal de {source}.",
            0.90,
        )

    # A README paragraph usually describes the repository, not the selected
    # dataset. In dataset mode, let the LLM synthesize a description from the
    # selected file's evidence instead of promoting repository prose.
    if readme_description and not dataset_path:
        description, source = readme_description
        set_deterministic_suggestion(
            metadata.description,
            description,
            source,
            f"Descrição extraída do primeiro parágrafo de {source} após o título.",
            0.82,
        )

    license_found = False
    for source in documentation_sources(repository_data):
        if not Path(source["path"]).name.lower().startswith("readme"):
            continue
        for license_id in sorted(KNOWN_SPDX_LICENSES):
            match = re.search(
                rf"(?<![A-Za-z0-9.-]){re.escape(license_id)}(?![A-Za-z0-9.-])",
                source["content"],
                re.IGNORECASE,
            )
            if not match:
                continue
            context = source["content"][
                max(0, match.start() - 180):match.end() + 180
            ]
            if not (
                    re.search(r"\b(?:data|dataset)\b", context, re.IGNORECASE)
                    and re.search(
                r"\b(?:license|licen[cs]e|released|open data)\b",
                context,
                re.IGNORECASE,
            )
            ):
                continue
            set_deterministic_suggestion(
                metadata.license,
                license_id,
                source["path"],
                f"A documentação associa explicitamente a licença {license_id} aos dados em {source['path']}.",
                0.95,
                force=True,
            )
            license_found = True
            break
        if license_found:
            break

    # An explicit license sheet in an Excel workbook is stronger evidence
    # than a generic repository-level license or an LLM guess.
    if dataset.get("license_candidate"):
        candidate = dataset["license_candidate"]
        if not validate_license(candidate):
            evidence_location = dataset.get("license_evidence") or dataset_path or "ficheiro do dataset"
            evidence_detail = dataset.get("license_evidence_text") or (
                f'Licença identificada na folha "{evidence_location}" do ficheiro Excel.'
                if dataset.get("license_evidence")
                else f'Licença reconhecida no conteúdo de {evidence_location}.'
            )
            set_deterministic_suggestion(
                metadata.license,
                candidate,
                f'{dataset_path} — {evidence_location}',
                evidence_detail,
                0.98,
                force=True,
            )

    if dataset_path:
        set_deterministic_suggestion(
            metadata.title,
            generate_title_from_filename(dataset_path),
            "selected_dataset_inspection",
            f"Título construído a partir do nome do ficheiro selecionado: {dataset_path}.",
            0.65,
        )

        file_format = str(dataset.get("format") or Path(dataset_path).suffix).lower()
        if file_format in {".csv", ".tsv", ".json", ".jsonl", ".xlsx", ".xls", "csv", "tsv", "json", "jsonl", "xlsx", "xls"}:
            set_deterministic_suggestion(
                metadata.dataset_type, "Tabular", "selected_dataset_inspection",
                "O ficheiro selecionado é CSV/TSV e a inspeção identificou linhas e colunas.", 0.98,
            )
            set_deterministic_suggestion(
                metadata.data_modality, "Tabular", "selected_dataset_inspection",
                "A inspeção identificou registos estruturados com colunas.", 0.96,
            )
        elif file_format in {".txt", "txt"}:
            set_deterministic_suggestion(
                metadata.dataset_type, "Textual", "selected_dataset_inspection",
                "O ficheiro selecionado contém registos de texto simples.", 0.92,
            )
            set_deterministic_suggestion(
                metadata.data_modality, "Textual", "selected_dataset_inspection",
                "A inspeção identificou linhas de texto simples.", 0.92,
            )

        records = dataset.get("number_of_records")
        if isinstance(records, int):
            set_deterministic_suggestion(
                metadata.number_of_records, records, "selected_dataset_inspection",
                f"Contagem exata indicada pela inspeção: {records} registos.", 1.0,
            )

    # O idioma inferido a partir de amostras pelo modelo tem prioridade.
    if not has_value(metadata.language.suggested_value):
        inferred = infer_language_from_names(repository_data, dataset)
        if inferred:
            code, reason = inferred
            repo_name = repository_data.get("repository", {}).get("full_name") or "(não indicado)"
            filename = dataset_path or "(não indicado)"
            set_deterministic_suggestion(
                metadata.language,
                [code],
                "repository_and_dataset_name",
                f"Previsão de baixa confiança baseada apenas nos nomes: repositório '{repo_name}' e ficheiro '{filename}'; {reason}. O conteúdo textual do dataset não confirmou esta previsão.",
                0.48,
            )


async def extract_repository_metadata(
        repository_data: dict,
        dataset_inspection: dict | None = None,
) -> ExtractedMetadata:
    """Pipeline completo: LLM + regras determinísticas + campos em falta."""

    payload = dict(repository_data)
    # Parse every downloaded structured metadata file before calling the LLM.
    # These facts let the model consider values even when source files exceed
    # its context budget; final deterministic suggestions retain file evidence.
    payload["structured_metadata_evidence"] = (
        extract_structured_document_metadata(
            repository_data,
            all_matches=True,
        )
    )
    if dataset_inspection is not None:
        payload["dataset_inspection"] = dataset_inspection

    metadata = await extract_with_ollama(payload)

    for field_name in FIELD_NAMES:
        setattr(metadata, field_name, normalize_field(getattr(metadata, field_name)))

    metadata.additional_information = [
        normalize_field(item) for item in metadata.additional_information
    ]

    apply_deterministic_metadata(metadata, repository_data, dataset_inspection)

    missing = [
        field_name for field_name in REQUIRED_FIELDS
        if not field_has_value(getattr(metadata, field_name))
    ]
    metadata.missing_information = missing
    return metadata
