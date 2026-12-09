"""Acesso ao GitHub: análise de repositórios e inspeção de datasets.

Fluxo principal:
    1. ``analyze_github_repository`` lê a árvore do repositório num commit
       fixo, lista os candidatos a dataset e (opcionalmente) descarrega os
       ficheiros de documentação/metadados.
    2. ``inspect_dataset_in_repository`` descarrega o dataset escolhido e
       calcula colunas, tipos inferidos, valores em falta e amostras.

Todos os ficheiros são lidos a partir de um SHA de commit concreto, para que
os metadados gerados correspondam sempre a uma versão exata do repositório.
"""

import asyncio
import base64
import binascii
import csv
import io
import json
import os
import re

from urllib.parse import quote, urlparse

import httpx

from fastapi import HTTPException
from pydantic import BaseModel, Field, field_validator
from app.metadata_validation import KNOWN_SPDX_LICENSES


GITHUB_API = "https://api.github.com"

# --- Limites de leitura de ficheiros de documentação/metadados -------------
MAX_METADATA_FILES = 80
MAX_METADATA_FILE_BYTES = 200_000
MAX_TOTAL_METADATA_BYTES = 4_000_000

# Número de ficheiros de metadados descarregados em simultâneo.
METADATA_DOWNLOAD_CONCURRENCY = 8
DOCUMENTATION_EXTENSIONS = {
    ".adoc",
    ".bib",
    ".cff",
    ".cfg",
    ".html",
    ".ini",
    ".json",
    ".md",
    ".mdx",
    ".org",
    ".rst",
    ".text",
    ".toml",
    ".txt",
    ".xml",
    ".yaml",
    ".yml",
    ".jsonld",
}
DOCUMENTATION_DIRECTORIES = {
    "data",
    "dataset",
    "datasets",
    "doc",
    "docs",
    "documentation",
    "metadata",
}
DOCUMENTATION_NAME_HINTS = (
    "about",
    "author",
    "citation",
    "codemeta",
    "contributors",
    "creator",
    "croissant",
    "config",
    "datacite",
    "datapackage",
    "data-card",
    "data-dict",
    "data-dictionary",
    "dataset",
    "dataset-card",
    "dataset-info",
    "dataset-metadata",
    "dataset-schema",
    "dataset-description",
    "description",
    "info",
    "metadata",
    "readme",
    "schema",
    "ro-crate",
    "schemaorg",
    "subjects",
)

# --- Limites relativos aos datasets -----------------------------------------
MAX_DATASET_CANDIDATES = 100
MAX_DATASET_FILE_BYTES = 100_000_000

# Limite específico para inspeção de CSV/TSV. Ficheiros maiores que o
# limite inline da API Contents são lidos do URL raw do commit.
MAX_INSPECTION_FILE_BYTES = 25_000_000
GITHUB_CONTENTS_INLINE_LIMIT = 1_000_000

# Limite para gerar o Croissant: o ficheiro é descarregado pela API Contents
# (resposta inline em Base64) e copiado para uma pasta temporária.
MAX_CROISSANT_FILE_BYTES = 1_000_000

MAX_SAMPLE_ROWS = 5
MAX_TYPE_INFERENCE_ROWS = 1000

METADATA_NAMES = {
    "readme",
    "readme.md",
    "readme.rst",
    "readme.txt",
    "citation.cff",
    "citation.bib",
    "citation.json",
    "codemeta.json",
    "license",
    "license.md",
    "license.txt",
    "licence",
    "licence.md",
    "licence.txt",
    "authors",
    "authors.md",
    "contributors.md",
    "zenodo.json",
    "datacite.json",
    "datapackage.json",
    "ro-crate-metadata.json",
    "ro-crate-metadata.jsonld",
    "pyproject.toml",
    "package.json",
    "dataset-metadata.json",
    "data_dictionary.md",
    "data-dictionary.md",
    "data_dictionary.rst",
    "data-dictionary.rst",
    "dataset_info.json",
    "dataset_infos.json",
    "dataset_description.json",
    "dataset_card.json",
    "metadata.json",
    "datacard.md",
    "dataset_card.md",
}

def metadata_candidate_score(
        item: dict,
        dataset_path: str | None = None,
) -> int | None:
    """Rank documentation likely to describe a repository or selected dataset."""

    path = item.get("path")
    if not isinstance(path, str):
        return None

    parts = path.lower().split("/")
    filename = parts[-1]
    stem, extension = os.path.splitext(filename)
    normalized_stem = re.sub(r"[^a-z0-9]", "", stem)
    directories = set(parts[:-1])
    is_readme = stem.startswith("readme")
    is_known_name = filename in METADATA_NAMES or any(
        normalized_stem == re.sub(r"[^a-z0-9]", "", os.path.splitext(name)[0])
        for name in METADATA_NAMES
    )
    has_name_hint = any(
        re.sub(r"[^a-z0-9]", "", hint) in normalized_stem
        for hint in DOCUMENTATION_NAME_HINTS
    )
    in_documentation_directory = bool(
        directories.intersection(DOCUMENTATION_DIRECTORIES)
    )
    in_structured_metadata_directory = bool(
        directories.intersection(
            DOCUMENTATION_DIRECTORIES - {"data"}
        )
    )
    is_text_document = extension in DOCUMENTATION_EXTENSIONS
    root_text_document = (
            len(parts) == 1
            and extension in {".adoc", ".md", ".mdx", ".org", ".rst", ".text", ".txt"}
    )
    root_structured_document = (
            len(parts) == 1
            and extension in {
                ".bib", ".cff", ".cfg", ".ini", ".toml", ".xml", ".yaml", ".yml",
            }
    )
    if not (
            is_readme
            or is_known_name
            or has_name_hint
            or root_structured_document
            or (
                    is_text_document
                    and (in_documentation_directory or root_text_document)
            )
    ):
        return None
    if not is_text_document and not (
            is_known_name or has_name_hint or root_structured_document
    ):
        return None
    if (
            extension in {".json", ".jsonld", ".toml", ".xml", ".yaml", ".yml"}
            and not (
            is_known_name
            or has_name_hint
            or root_structured_document
            or in_structured_metadata_directory
    )
    ):
        return None

    score = 0
    if is_readme:
        score += 100
    elif filename.startswith(("citation.", "codemeta.", "dataset-", "metadata.")):
        score += 80
    elif is_known_name or has_name_hint:
        score += 60
    if in_documentation_directory:
        score += 20
    if len(parts) == 1:
        score += 15
    elif directories.intersection({"docs", "documentation", "metadata", "dataset", "datasets"}):
        score += 8
    if extension in {".json", ".jsonld", ".yaml", ".yml", ".toml", ".cff", ".xml", ".bib"}:
        score += 5

    if dataset_path:
        dataset_parts = dataset_path.lower().split("/")[:-1]
        shared_directories = 0
        for candidate_part, dataset_part in zip(parts[:-1], dataset_parts):
            if candidate_part != dataset_part:
                break
            shared_directories += 1
        score += shared_directories * 12

    return score

DATA_EXTENSIONS = {
    ".csv",
    ".tsv",
    ".json",
    ".jsonl",
    ".ndjson",
    ".parquet",
    ".arrow",
    ".feather",
    ".xlsx",
    ".xls",
    ".xml",
    ".ttl",
    ".rdf",
    ".nt",
    ".nq",
    ".zip",
    ".tar",
    ".gz",
    ".h5",
    ".hdf5",
    ".nc",
    ".netcdf",
    ".tif",
    ".tiff",
    ".png",
    ".jpg",
    ".jpeg",
    ".wav",
    ".mp3",
    ".txt",
}

MISSING_VALUES = {
    "",
    "na",
    "n/a",
    "nan",
    "null",
    "none",
}

INSPECTABLE_DATA_EXTENSIONS = {
    ".csv", ".tsv", ".json", ".jsonl", ".ndjson", ".txt", ".xlsx", ".xls",
}


def _json_records(text_content: str, extension: str) -> list[dict]:
    """Read JSON records from common dataset export shapes."""
    try:
        if extension in {".jsonl", ".ndjson"}:
            values = [
                json.loads(line)
                for line in text_content.splitlines()
                if line.strip()
            ]
        else:
            document = json.loads(text_content)
            if isinstance(document, list):
                values = document
            elif isinstance(document, dict):
                values = next(
                    (
                        document[key]
                        for key in ("data", "records", "items", "rows", "examples")
                        if isinstance(document.get(key), list)
                    ),
                    [document],
                )
            else:
                values = [{"value": document}]
    except (json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(
            422,
            "O ficheiro não contém JSON/JSONL válido.",
        ) from exc

    return [
        item if isinstance(item, dict) else {"value": item}
        for item in values
    ]


def _inspect_json_records(text_content: str, extension: str) -> dict:
    records = _json_records(text_content, extension)
    columns = list(dict.fromkeys(key for row in records for key in row))
    samples = records[:MAX_SAMPLE_ROWS]

    def cell(value):
        if value is None:
            return ""
        if isinstance(value, (dict, list)):
            return json.dumps(value, ensure_ascii=False)
        return str(value)

    column_info = []
    for column in columns:
        values = [cell(row.get(column, "")) for row in records]
        present = [value for value in values if not is_missing(value)]
        column_info.append({
            "name": str(column),
            "inferred_type": infer_column_type(present[:MAX_TYPE_INFERENCE_ROWS]),
            "missing_values": len(values) - len(present),
        })

    return {
        "number_of_records": len(records),
        "number_of_columns": len(columns),
        "columns": column_info,
        "sample_rows": [
            {str(key): cell(value) for key, value in row.items()}
            for row in samples
        ],
    }


class AnalyzeRequest(BaseModel):

    url: str = Field(
        ...,
        min_length=1,
        max_length=500,
    )

    ref: str | None = Field(
        default=None,
        max_length=200,
    )

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str) -> str:

        value = value.strip()
        parsed = urlparse(value)

        if (
                parsed.scheme != "https"
                or parsed.hostname != "github.com"
                or parsed.username is not None
                or parsed.password is not None
                or parsed.port not in (None, 443)
                or parsed.query
                or parsed.fragment
        ):
            raise ValueError(
                "Introduz um URL HTTPS válido do GitHub."
            )

        parts = [
            part
            for part in parsed.path.strip("/").split("/")
            if part
        ]

        if len(parts) != 2:
            raise ValueError(
                "Usa o formato https://github.com/owner/repo"
            )

        owner, repo = parts
        repo = repo.removesuffix(".git")

        if not re.fullmatch(r"[A-Za-z0-9_.-]+", owner):
            raise ValueError("Proprietário inválido.")

        if not re.fullmatch(r"[A-Za-z0-9_.-]+", repo):
            raise ValueError("Repositório inválido.")

        return f"https://github.com/{owner}/{repo}"


class InspectDatasetRequest(AnalyzeRequest):

    dataset_path: str = Field(
        ...,
        min_length=1,
        max_length=500,
    )

    @field_validator("dataset_path")
    @classmethod
    def validate_dataset_path(cls, value: str) -> str:

        value = value.strip()

        if (
                value.startswith("/")
                or "\\" in value
                or any(part in {".", "..", ""} for part in value.split("/"))
        ):
            raise ValueError("Caminho de ficheiro inválido.")

        return value


def github_headers() -> dict:

    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }

    token = os.getenv("GITHUB_TOKEN")

    if token:
        headers["Authorization"] = f"Bearer {token}"

    return headers


def decode_metadata_text(raw: bytes) -> tuple[str, str]:
    """Decode common documentation encodings without dropping readable files."""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16"), "utf-16"
    if b"\x00" in raw:
        raise UnicodeDecodeError(
            "metadata",
            raw,
            0,
            min(len(raw), 1),
            "binary content is not documentation text",
        )
    try:
        return raw.decode("utf-8-sig"), "utf-8"
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace"), "cp1252"


async def github_get(
        client: httpx.AsyncClient,
        path: str,
        params: dict | None = None,
):

    try:
        response = await client.get(
            f"{GITHUB_API}{path}",
            params=params,
            headers=github_headers(),
        )

    except httpx.TimeoutException as exc:
        raise HTTPException(
            504,
            "O GitHub demorou demasiado tempo.",
        ) from exc

    except httpx.RequestError as exc:
        raise HTTPException(
            502,
            "Não foi possível contactar o GitHub.",
        ) from exc

    if response.status_code == 404:
        raise HTTPException(
            404,
            "Repositório, referência ou ficheiro não encontrado.",
        )

    if response.status_code in (403, 429):
        raise HTTPException(
            429,
            "Limite da API GitHub atingido ou acesso recusado.",
        )

    if response.status_code >= 400:
        raise HTTPException(
            502,
            f"Erro da API GitHub: HTTP {response.status_code}.",
        )

    try:
        return response.json()

    except ValueError as exc:
        raise HTTPException(
            502,
            "Resposta inválida da API GitHub.",
        ) from exc


async def github_raw_get(
        client: httpx.AsyncClient,
        url: str,
        max_bytes: int,
) -> bytes:
    """Download a commit-pinned public file without spending API rate limit."""
    content = bytearray()
    try:
        async with client.stream("GET", url) as response:
            if response.status_code == 404:
                raise HTTPException(404, "Ficheiro não encontrado no commit selecionado.")
            if not response.is_success:
                raise HTTPException(
                    502,
                    f"Erro ao descarregar um ficheiro do GitHub: HTTP {response.status_code}.",
                )
            async for chunk in response.aiter_bytes():
                if len(content) + len(chunk) > max_bytes:
                    raise HTTPException(413, "O ficheiro excede o limite de leitura.")
                content.extend(chunk)
    except httpx.TimeoutException as exc:
        raise HTTPException(
            504,
            "O GitHub demorou demasiado tempo a devolver um ficheiro.",
        ) from exc
    except httpx.RequestError as exc:
        raise HTTPException(
            502,
            "Não foi possível descarregar um ficheiro do GitHub.",
        ) from exc
    return bytes(content)


def get_repository_parts(url: str) -> tuple[str, str]:

    parsed = urlparse(url)
    owner, repo = parsed.path.strip("/").split("/")[:2]

    return owner, repo.removesuffix(".git")


def raw_github_url(owner: str, repo: str, commit_sha: str, file_path: str) -> str:
    """URL ``raw.githubusercontent.com`` de um ficheiro num commit exato.

    Os descarregamentos "raw" não consomem o limite de pedidos da API GitHub.
    """

    return (
        "https://raw.githubusercontent.com/"
        f"{quote(owner, safe='')}/"
        f"{quote(repo, safe='')}/"
        f"{quote(commit_sha, safe='')}/"
        f"{quote(file_path, safe='/')}"
    )


# ============================================================
# ANÁLISE DO REPOSITÓRIO
# ============================================================

def _extension(path: str) -> str:
    return os.path.splitext(path)[1].lower()


def _rank_metadata_candidates(
        files: list[dict],
        dataset_path: str | None,
        warnings: list[str],
) -> tuple[list[dict], int]:
    """Ordena os ficheiros que podem descrever o dataset.

    Devolve os ``MAX_METADATA_FILES`` mais relevantes e o total encontrado.
    Ficheiros com a mesma pontuação ficam por ordem alfabética (estável).
    """

    ranked = sorted(
        (
            (metadata_candidate_score(item, dataset_path), item)
            for item in files
        ),
        key=lambda candidate: (
            -(candidate[0] or 0),
            candidate[1]["path"].lower(),
        ),
    )

    relevant = [item for score, item in ranked if score is not None]

    if len(relevant) > MAX_METADATA_FILES:
        warnings.append(
            f"Foram encontrados {len(relevant)} ficheiros potencialmente "
            f"úteis; foram selecionados os {MAX_METADATA_FILES} mais relevantes "
            "para respeitar o limite de leitura."
        )

    return relevant[:MAX_METADATA_FILES], len(relevant)


def _select_dataset_candidates(
        files: list[dict],
        warnings: list[str],
) -> tuple[int, list[dict]]:
    """Identifica os ficheiros de dados que o utilizador pode escolher.

    Devolve ``(total de ficheiros de dados encontrados, candidatos finais)``.
    Só aparecem para seleção os formatos que sabemos inspecionar.
    """

    all_data_files = [
        item
        for item in files
        if _extension(item["path"]) in DATA_EXTENSIONS
           and os.path.basename(item["path"]).lower() not in METADATA_NAMES
    ]

    inspectable = [
        item for item in all_data_files
        if _extension(item["path"]) in INSPECTABLE_DATA_EXTENSIONS
    ]

    unsupported_count = len(all_data_files) - len(inspectable)
    if unsupported_count:
        warnings.append(
            f"{unsupported_count} ficheiro(s) de dados foram encontrados, "
            "mas não aparecem para seleção porque o conteúdo não é inspecionado "
            "nesta versão (por exemplo, Parquet, Excel ou formatos multimédia)."
        )

    candidates = [
        {
            "path": item["path"],
            "size": item.get("size", 0),
            "extension": _extension(item["path"]),
            "sha": item.get("sha"),
            # CSV/TSV são tabulares sem ambiguidade; os restantes são
            # formatos flexíveis (JSON, TXT) cuja estrutura é só inferida.
            "confidence": (
                "high"
                if _extension(item["path"]) in {".csv", ".tsv"}
                else "medium"
            ),
        }
        for item in inspectable
        if item.get("size", 0) <= MAX_DATASET_FILE_BYTES
    ][:MAX_DATASET_CANDIDATES]

    if len(inspectable) > MAX_DATASET_CANDIDATES:
        warnings.append(
            "O número de candidatos ultrapassa o limite "
            "de apresentação."
        )

    return len(all_data_files), candidates


async def _read_metadata_files(
        client: httpx.AsyncClient,
        owner: str,
        repo: str,
        commit_sha: str,
        candidates: list[dict],
        warnings: list[str],
) -> list[dict]:
    """Descarrega e descodifica os ficheiros de documentação.

    Os descarregamentos correm em paralelo (limitados por um semáforo), o que
    reduz muito o tempo total face a ler até 80 ficheiros em série. Os limites
    de tamanho/total são depois aplicados pela ordem de relevância, pelo que o
    resultado é o mesmo da leitura sequencial.
    """

    semaphore = asyncio.Semaphore(METADATA_DOWNLOAD_CONCURRENCY)

    async def download(item: dict) -> bytes:
        async with semaphore:
            return await github_raw_get(
                client,
                raw_github_url(owner, repo, commit_sha, item["path"]),
                MAX_METADATA_FILE_BYTES,
            )

    # Só vale a pena descarregar ficheiros que respeitam o limite individual.
    to_download = [
        item for item in candidates
        if item.get("size", 0) <= MAX_METADATA_FILE_BYTES
    ]
    outcomes = await asyncio.gather(
        *(download(item) for item in to_download),
        return_exceptions=True,
    )
    downloads = {
        item["path"]: outcome
        for item, outcome in zip(to_download, outcomes)
    }

    metadata_files: list[dict] = []
    total_bytes = 0
    total_limit_message = "Limite total de leitura de metadados atingido."

    for item in candidates:
        path = item["path"]
        size = item.get("size", 0)

        if size > MAX_METADATA_FILE_BYTES:
            metadata_files.append({
                "path": path, "size": size, "status": "skipped_too_large",
            })
            continue

        if total_bytes + size > MAX_TOTAL_METADATA_BYTES:
            if total_limit_message not in warnings:
                warnings.append(total_limit_message)
            metadata_files.append({
                "path": path, "size": size, "status": "skipped_total_limit",
            })
            continue

        outcome = downloads[path]

        if isinstance(outcome, BaseException):
            # O GitHub pode reportar um tamanho diferente do real (413 aqui);
            # qualquer outro erro interrompe a análise, como antes.
            if isinstance(outcome, HTTPException) and outcome.status_code == 413:
                metadata_files.append({
                    "path": path, "size": size, "status": "skipped_too_large",
                })
                continue
            raise outcome

        raw = outcome

        try:
            text_content, encoding = decode_metadata_text(raw)
        except UnicodeDecodeError:
            metadata_files.append({
                "path": path, "size": size, "status": "decode_error",
            })
            continue

        # Confirma o limite global com o tamanho real descarregado.
        if total_bytes + len(raw) > MAX_TOTAL_METADATA_BYTES:
            if total_limit_message not in warnings:
                warnings.append(total_limit_message)
            metadata_files.append({
                "path": path, "size": len(raw), "status": "skipped_total_limit",
            })
            continue

        total_bytes += len(raw)

        metadata_files.append({
            "path": path,
            "size": len(raw),
            "sha": item.get("sha"),
            "encoding": encoding,
            "status": "read",
            "content": text_content,
        })

    return metadata_files


def _summarize_metadata_problems(
        metadata_files: list[dict],
        warnings: list[str],
) -> None:
    """Acrescenta avisos sobre ficheiros ignorados ou ilegíveis."""

    oversized = sum(item["status"] == "skipped_too_large" for item in metadata_files)
    if oversized:
        warnings.append(
            f"{oversized} ficheiro(s) de metadados excedem "
            f"o limite de {MAX_METADATA_FILE_BYTES // 1000} KB por ficheiro."
        )

    unreadable = sum(
        item["status"] in {"unsupported_encoding", "decode_error"}
        for item in metadata_files
    )
    if unreadable:
        warnings.append(
            f"{unreadable} ficheiro(s) não puderam ser "
            "descodificados como texto."
        )


async def analyze_github_repository(
        request: AnalyzeRequest,
        *,
        read_metadata_files: bool = True,
) -> dict:
    """Analisa um repositório público do GitHub num commit fixo.

    ``read_metadata_files=False`` evita descarregar README/CITATION/etc.
    Os endpoints que só precisam do commit e da lista de datasets
    (inspeção e geração do Croissant) usam-no para poupar até 80 pedidos.
    """

    owner, repo = get_repository_parts(request.url)

    owner_path = quote(owner, safe="")
    repo_path = quote(repo, safe="")

    async with httpx.AsyncClient(
            timeout=httpx.Timeout(30, connect=5),
            follow_redirects=False,
    ) as client:

        repository = await github_get(
            client,
            f"/repos/{owner_path}/{repo_path}",
        )

        if repository.get("private"):
            raise HTTPException(
                403,
                "Só são suportados repositórios públicos.",
            )

        selected_ref = request.ref or repository.get("default_branch")

        if not selected_ref:
            raise HTTPException(
                422,
                "Não foi encontrada uma branch predefinida.",
            )

        # Resolver a referência (branch/tag/commit) para um SHA imutável.
        commit = await github_get(
            client,
            f"/repos/{owner_path}/{repo_path}/commits/"
            f"{quote(selected_ref, safe='')}",
        )

        commit_sha = commit.get("sha")
        tree_sha = commit.get("commit", {}).get("tree", {}).get("sha")

        if not commit_sha or not tree_sha:
            raise HTTPException(
                502,
                "Resposta do GitHub sem SHA válido.",
            )

        tree_response = await github_get(
            client,
            f"/repos/{owner_path}/{repo_path}/git/trees/"
            f"{quote(tree_sha, safe='')}",
            params={"recursive": "1"},
        )

        files = [
            item
            for item in tree_response.get("tree", [])
            if item.get("type") == "blob"
        ]

        warnings: list[str] = []

        if tree_response.get("truncated"):
            warnings.append("A árvore foi truncada pelo GitHub.")

        # 1. Ficheiros de documentação (README, CITATION, ...).
        metadata_files: list[dict] = []
        metadata_candidate_count = 0

        if read_metadata_files:
            metadata_candidates, metadata_candidate_count = (
                _rank_metadata_candidates(
                    files,
                    getattr(request, "dataset_path", None),
                    warnings,
                )
            )

        # 2. Ficheiros de dados que o utilizador pode escolher.
        data_files_found, dataset_candidates = _select_dataset_candidates(
            files,
            warnings,
        )

        # 3. Ler a documentação (depois dos avisos de datasets, para manter
        #    a ordem de avisos apresentada ao utilizador).
        readme = None

        if read_metadata_files:
            metadata_files = await _read_metadata_files(
                client,
                owner,
                repo,
                commit_sha,
                metadata_candidates,
                warnings,
            )
            _summarize_metadata_problems(metadata_files, warnings)

            readme = next(
                (
                    item["content"]
                    for item in metadata_files
                    if item["status"] == "read"
                       and item["path"].split("/")[-1].lower() in {
                           "readme", "readme.md", "readme.rst", "readme.txt",
                       }
                ),
                None,
            )

            if not readme:
                warnings.append("README não encontrado.")

        license_info = repository.get("license")

        return {
            "repository": {
                "full_name": repository.get("full_name"),
                "url": repository.get("html_url"),
                "description": repository.get("description"),
                "default_branch": repository.get("default_branch"),
                "selected_ref": selected_ref,
                "commit_sha": commit_sha,
                "license": (
                    license_info.get("spdx_id")
                    if license_info
                    else None
                ),
            },
            "inventory": {
                "total_files": len(files),
                "metadata_files_found": metadata_candidate_count,
                "metadata_files_read": sum(
                    item["status"] == "read"
                    for item in metadata_files
                ),
                "dataset_candidates_found": data_files_found,
                "dataset_candidates_returned": len(dataset_candidates),
            },
            "metadata_files": metadata_files,
            "dataset_candidates": dataset_candidates,
            "warnings": warnings,
        }


# ============================================================
# INFERÊNCIA DE TIPOS
# ============================================================

def is_missing(value: str | None) -> bool:
    """Indica se o texto representa um valor em falta (vazio, NA, null, ...)."""

    if value is None:
        return True

    return value.strip().lower() in MISSING_VALUES


def infer_column_type(values: list[str]) -> str:
    """Infere o tipo de uma coluna a partir de uma amostra de valores.

    A ordem importa: boolean > integer > number > string. Basta um valor
    incompatível para descer para o tipo seguinte.
    """

    values = [
        value.strip()
        for value in values
        if not is_missing(value)
    ]

    if not values:
        return "unknown"

    if all(value.lower() in {"true", "false"} for value in values):
        return "boolean"

    try:
        for value in values:
            int(value)

        return "integer"

    except ValueError:
        pass

    try:
        for value in values:
            float(value)

        return "number"

    except ValueError:
        pass

    return "string"


# ============================================================
# DESCARREGAR E INSPECIONAR O DATASET
# ============================================================

async def download_dataset_bytes(
        client: httpx.AsyncClient,
        owner: str,
        repo: str,
        commit_sha: str,
        file_path: str,
        size: int,
        max_bytes: int = MAX_INSPECTION_FILE_BYTES,
) -> bytes:
    """Descarrega um ficheiro do repositório no commit indicado.

    Ficheiros até 1 MB vêm inline (Base64) pela API Contents; os maiores são
    lidos em streaming a partir do URL raw, com ``max_bytes`` como teto.
    """

    owner_path = quote(owner, safe="")
    repo_path = quote(repo, safe="")

    if size > GITHUB_CONTENTS_INLINE_LIMIT:
        raw_url = raw_github_url(owner, repo, commit_sha, file_path)
        raw = bytearray()

        try:
            async with client.stream("GET", raw_url) as response:
                if response.status_code == 404:
                    raise HTTPException(
                        404,
                        "O ficheiro não foi encontrado no commit selecionado.",
                    )
                if not response.is_success:
                    raise HTTPException(
                        502,
                        f"Erro ao descarregar o ficheiro: HTTP {response.status_code}.",
                    )

                async for chunk in response.aiter_bytes():
                    if len(raw) + len(chunk) > max_bytes:
                        raise HTTPException(
                            413,
                            "O ficheiro ultrapassa o limite de "
                            f"{max_bytes // 1_000_000} MB para inspeção nesta versão.",
                        )
                    raw.extend(chunk)

        except httpx.TimeoutException as exc:
            raise HTTPException(
                504,
                "O GitHub demorou demasiado tempo a devolver o ficheiro.",
            ) from exc
        except httpx.RequestError as exc:
            raise HTTPException(
                502,
                "Não foi possível descarregar o ficheiro do GitHub.",
            ) from exc

        return bytes(raw)

    content = await github_get(
        client,
        f"/repos/{owner_path}/{repo_path}/contents/"
        f"{quote(file_path, safe='/')}",
        params={"ref": commit_sha},
    )

    if content.get("encoding") != "base64":
        raise HTTPException(
            422,
            "O GitHub não disponibilizou o ficheiro "
            "num formato de texto suportado.",
        )

    try:
        encoded = "".join(content.get("content", "").split())
        return base64.b64decode(encoded, validate=True)

    except (ValueError, binascii.Error) as exc:
        raise HTTPException(
            422,
            "Não foi possível descodificar o ficheiro.",
        ) from exc


def _decode_dataset_text(raw: bytes) -> tuple[str, str]:
    """Descodifica o dataset como UTF-8 (com BOM opcional) ou Latin-1.

    Latin-1 aceita qualquer byte, por isso funciona como último recurso.
    """

    try:
        return raw.decode("utf-8-sig"), "utf-8"
    except UnicodeDecodeError:
        return raw.decode("latin-1"), "latin-1"


def _inspect_text_lines(text_content: str) -> dict:
    """Trata um ficheiro .txt como uma coluna única ("text") de linhas."""

    records = [
        line.strip()
        for line in text_content.splitlines()
        if line.strip()
    ]

    return {
        "delimiter": "",
        "number_of_records": len(records),
        "number_of_columns": 1,
        "columns": [{
            "name": "text",
            "inferred_type": "string",
            "missing_values": 0,
        }],
        "sample_rows": [{"text": row} for row in records[:MAX_SAMPLE_ROWS]],
    }


def _inspect_delimited_text(text_content: str, extension: str) -> dict:
    """Inspeciona CSV/TSV: delimitador, colunas, tipos e valores em falta."""

    delimiter = "\t" if extension == ".tsv" else ","

    try:
        # O Sniffer deteta ';' ou '|' em ficheiros .csv "à europeia".
        try:
            dialect = csv.Sniffer().sniff(
                text_content[:10000],
                delimiters=",;\t|",
            )
            delimiter = dialect.delimiter
        except csv.Error:
            pass

        reader = csv.DictReader(
            io.StringIO(text_content),
            delimiter=delimiter,
        )

        if not reader.fieldnames:
            raise HTTPException(
                422,
                "O ficheiro não contém cabeçalhos CSV válidos.",
            )

        reader.fieldnames = [
            column.strip() if column else ""
            for column in reader.fieldnames
        ]

        columns = reader.fieldnames

        if any(not column for column in columns):
            raise HTTPException(
                422,
                "O ficheiro contém nomes de colunas vazios.",
            )

        if len(set(columns)) != len(columns):
            raise HTTPException(
                422,
                "O ficheiro contém nomes de colunas duplicados.",
            )

        row_count = 0
        sample_rows = []

        # Guardamos apenas MAX_TYPE_INFERENCE_ROWS valores por coluna
        # para limitar a memória em ficheiros grandes.
        column_values: dict[str, list[str]] = {column: [] for column in columns}
        missing_counts: dict[str, int] = {column: 0 for column in columns}

        for row in reader:
            row_count += 1
            clean_row = {}

            for column in columns:
                value = row.get(column)

                if value is None:
                    value = ""

                value = str(value).strip()
                clean_row[column] = value

                if is_missing(value):
                    missing_counts[column] += 1

                elif len(column_values[column]) < MAX_TYPE_INFERENCE_ROWS:
                    column_values[column].append(value)

            if len(sample_rows) < MAX_SAMPLE_ROWS:
                sample_rows.append(clean_row)

    except csv.Error as exc:
        raise HTTPException(
            422,
            "Erro ao interpretar o conteúdo CSV.",
        ) from exc

    return {
        "delimiter": delimiter,
        "number_of_records": row_count,
        "number_of_columns": len(columns),
        "columns": [
            {
                "name": column,
                "inferred_type": infer_column_type(column_values[column]),
                "missing_values": missing_counts[column],
            }
            for column in columns
        ],
        "sample_rows": sample_rows,
    }


def _inspect_text_content(text_content: str, extension: str) -> dict:
    """Escolhe o inspetor adequado ao formato (função síncrona e pesada)."""

    if extension in {".json", ".jsonl", ".ndjson"}:
        return {"delimiter": "", **_inspect_json_records(text_content, extension)}

    if extension == ".txt":
        return _inspect_text_lines(text_content)

    return _inspect_delimited_text(text_content, extension)


def _inspect_excel_content(raw: bytes, extension: str) -> dict:
    """Inspect the first worksheet while preserving duplicate header names."""
    try:
        license_candidate = None
        license_evidence = None
        if extension == ".xlsx":
            from openpyxl import load_workbook
            workbook = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
            sheet = next((item for item in workbook.worksheets if item.title.strip().casefold() == "data"), workbook.active)
            license_sheet = next((item for item in workbook.worksheets if "license" in item.title.casefold() or "licence" in item.title.casefold()), None)
            if license_sheet:
                license_text = " ".join(str(value) for row in license_sheet.iter_rows(values_only=True) for value in row if value is not None)
                license_candidate = _license_from_text(license_text)
                license_evidence = license_sheet.title
            rows = sheet.iter_rows(values_only=True)
        else:
            import xlrd
            workbook = xlrd.open_workbook(file_contents=raw, on_demand=True)
            sheet = next((workbook.sheet_by_name(name) for name in workbook.sheet_names()
                          if name.strip().casefold() == "data"), workbook.sheet_by_index(0))
            license_sheet = next((workbook.sheet_by_name(name) for name in workbook.sheet_names()
                                  if "license" in name.casefold() or "licence" in name.casefold()), None)
            if license_sheet:
                license_text = " ".join(str(value) for row in range(license_sheet.nrows) for value in license_sheet.row_values(row) if value is not None)
                license_candidate = _license_from_text(license_text)
                license_evidence = license_sheet.name
            rows = iter(sheet.row_values(i) for i in range(sheet.nrows))
        iterator = iter(rows)
        headers = next(iterator, None)
        if not headers or not any(value is not None and str(value).strip() for value in headers):
            raise HTTPException(422, "A primeira folha do Excel não tem cabeçalhos.")
        columns = [str(value).strip() if value is not None else "" for value in headers]
        # Ignore formatted but empty trailing cells; they are not dataset columns.
        column_values = {name: [] for name in columns}
        missing_counts = {name: 0 for name in columns}
        samples = []
        count = 0
        for row in iterator:
            if not any(value is not None and str(value).strip() for value in row):
                continue
            count += 1
            record = {}
            for index, name in enumerate(columns):
                value = row[index] if index < len(row) else None
                value = "" if value is None else str(value).strip()
                record[name] = value
                if is_missing(value):
                    missing_counts[name] += 1
                elif len(column_values[name]) < MAX_TYPE_INFERENCE_ROWS:
                    column_values[name].append(value)
            if len(samples) < MAX_SAMPLE_ROWS:
                samples.append(record)
        return {"delimiter": "", "number_of_records": count, "number_of_columns": len(columns),
                "columns": [{"name": name, "inferred_type": infer_column_type(column_values[name]),
                             "missing_values": missing_counts[name]} for name in columns],
                "sample_rows": samples, "sheet_name": sheet.title if extension == ".xlsx" else sheet.name,
                "license_candidate": license_candidate, "license_evidence": license_evidence}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(422, "Não foi possível ler o ficheiro Excel. Verifica se não está corrompido e se a extensão está correta.") from exc


def _license_from_text(text: str) -> str | None:
    """Return a recognized Creative Commons identifier from license-sheet text."""
    normalized = text.replace("\u00a0", " ")
    for identifier in KNOWN_SPDX_LICENSES:
        if re.search(rf"(?<![A-Za-z0-9.-]){re.escape(identifier)}(?![A-Za-z0-9.-])", normalized, re.IGNORECASE):
            return identifier
    patterns = [
        (r"CC\s*[- ]?BY\s*[- ]?NC\s*[- ]?SA\s*4(?:\.0)?", "CC-BY-NC-SA-4.0"),
        (r"CC\s*[- ]?BY\s*[- ]?NC\s*4(?:\.0)?", "CC-BY-NC-4.0"),
        (r"CC\s*[- ]?BY\s*[- ]?SA\s*4(?:\.0)?", "CC-BY-SA-4.0"),
        (r"CC\s*[- ]?BY\s*4(?:\.0)?", "CC-BY-4.0"),
        (r"CC0\s*1(?:\.0)?", "CC0-1.0"),
        (r"Creative\s+Commons\s+Attribution[- ]NonCommercial[- ]ShareAlike\s+4(?:\.0)?", "CC-BY-NC-SA-4.0"),
        (r"Creative\s+Commons\s+Attribution[- ]NonCommercial\s+4(?:\.0)?", "CC-BY-NC-4.0"),
        (r"Creative\s+Commons\s+Attribution[- ]ShareAlike\s+4(?:\.0)?", "CC-BY-SA-4.0"),
        (r"Creative\s+Commons\s+Attribution\s+4(?:\.0)?", "CC-BY-4.0"),
        (r"Apache(?:\s+License)?(?:\s+Version)?\s*[- ]?2(?:\.0)?", "Apache-2.0"),
        (r"MIT\s+License", "MIT"),
        (r"GNU\s+General\s+Public\s+License\s+(?:version\s+)?3(?:\.0)?", "GPL-3.0-only"),
        (r"GNU\s+General\s+Public\s+License\s+(?:version\s+)?2(?:\.0)?", "GPL-2.0-only"),
        (r"GPL\s*v?3(?:\.0)?", "GPL-3.0-only"),
        (r"GPL\s*v?2(?:\.0)?", "GPL-2.0-only"),
        (r"Mozilla\s+Public\s+License\s+2(?:\.0)?", "MPL-2.0"),
        (r"BSD\s+3[- ]Clause", "BSD-3-Clause"),
        (r"BSD\s+2[- ]Clause", "BSD-2-Clause"),
    ]
    for pattern, identifier in patterns:
        if re.search(pattern, normalized, re.IGNORECASE):
            return identifier
    match = re.search(r"https?://creativecommons\.org/licenses/[a-z-]+/\d+(?:\.\d+)?/?", normalized, re.IGNORECASE)
    if match:
        return match.group(0).rstrip("/") + "/"
    match = re.search(r"https?://(?:opensource\.org|www\.opensource\.org|spdx\.org|www\.gnu\.org|apache\.org|www\.apache\.org|www\.creativecommons\.org)/[^\s<>\"']+", normalized, re.IGNORECASE)
    return match.group(0).rstrip(".,);]") if match else None


def _detect_dataset_license(text: str, extension: str) -> tuple[str, str] | None:
    """Find an explicit license value and keep its location/snippet as evidence."""
    if extension in {".json", ".jsonl", ".ndjson"}:
        try:
            parsed = json.loads(text) if extension == ".json" else [json.loads(line) for line in text.splitlines() if line.strip()]
        except (json.JSONDecodeError, TypeError):
            parsed = None

        def find_license(value, path="$"):
            if isinstance(value, dict):
                for key, child in value.items():
                    if re.search(r"licen[cs]e|rights", str(key), re.IGNORECASE):
                        candidate = _license_from_text(str(child)) if not isinstance(child, (dict, list)) else None
                        if candidate:
                            return candidate, f'{path}.{key}: {str(child)[:300]}'
                    found = find_license(child, f"{path}.{key}")
                    if found:
                        return found
            elif isinstance(value, list):
                for index, child in enumerate(value):
                    found = find_license(child, f"{path}[{index}]")
                    if found:
                        return found
            return None

        found = find_license(parsed) if parsed is not None else None
        if found:
            return found

    if extension in {".csv", ".tsv"}:
        delimiter = "\t" if extension == ".tsv" else ","
        try:
            reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
            for row_number, row in enumerate(reader, start=2):
                for key, value in row.items():
                    if value and re.search(r"licen[cs]e|rights", str(key), re.IGNORECASE):
                        candidate = _license_from_text(str(value))
                        if candidate:
                            return candidate, f'linha {row_number}, coluna "{key}": {str(value)[:300]}'
        except csv.Error:
            pass

    for line_number, line in enumerate(text.splitlines(), start=1):
        if re.search(r"licen[cs]e|rights|CC\s*[- ]?BY|Apache\s+License|MIT\s+License|GNU\s+General\s+Public", line, re.IGNORECASE):
            candidate = _license_from_text(line)
            if candidate:
                return candidate, f'linha {line_number}: {line.strip()[:300]}'
    return None


def excel_to_csv_bytes(raw: bytes, extension: str, sheet_name: str | None = None) -> bytes:
    """Create a temporary tabular view for Croissant Baker from the inspected sheet."""
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    try:
        if extension == ".xlsx":
            from openpyxl import load_workbook
            workbook = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
            sheet = workbook[sheet_name] if sheet_name and sheet_name in workbook.sheetnames else workbook.active
            rows = sheet.iter_rows(values_only=True)
        else:
            import xlrd
            workbook = xlrd.open_workbook(file_contents=raw, on_demand=True)
            sheet = workbook.sheet_by_name(sheet_name) if sheet_name and sheet_name in workbook.sheet_names() else workbook.sheet_by_index(0)
            rows = (sheet.row_values(index) for index in range(sheet.nrows))
        for row in rows:
            writer.writerow(["" if value is None else value for value in row])
    except Exception as exc:
        raise HTTPException(422, "Não foi possível converter a folha Excel para preparar os metadados Croissant.") from exc
    return output.getvalue().encode("utf-8")


def get_dataset_candidate(
        repository_data: dict,
        request: InspectDatasetRequest,
) -> dict:
    """Valida que o ficheiro escolhido é um candidato inspecionável.

    Lança 404/422/413 se o ficheiro não existir na lista, tiver um formato
    sem suporte ou exceder o limite de inspeção.
    """

    candidates = {
        item["path"]: item
        for item in repository_data["dataset_candidates"]
    }

    dataset = candidates.get(request.dataset_path)

    if not dataset:
        raise HTTPException(
            404,
            "O ficheiro selecionado não foi encontrado "
            "na lista de datasets do repositório.",
        )

    if dataset["extension"] not in INSPECTABLE_DATA_EXTENSIONS:
        raise HTTPException(
            422,
            "Formato ainda sem inspeção. São suportados CSV, TSV, JSON, JSONL e TXT.",
        )

    if dataset["size"] > MAX_INSPECTION_FILE_BYTES:
        raise HTTPException(
            413,
            "O ficheiro ultrapassa o limite de 25 MB "
            "para inspeção nesta versão.",
        )

    return dataset


async def inspect_dataset_in_repository(
        repository_data: dict,
        request: InspectDatasetRequest,
        *,
        raw: bytes | None = None,
) -> dict:
    """Descarrega e inspeciona o dataset escolhido pelo utilizador.

    Se o chamador já tiver o conteúdo do ficheiro, pode passá-lo em ``raw``
    para evitar um segundo descarregamento.
    """

    dataset = get_dataset_candidate(repository_data, request)
    extension = dataset["extension"]

    if raw is None:
        owner, repo = get_repository_parts(request.url)
        commit_sha = repository_data["repository"]["commit_sha"]

        async with httpx.AsyncClient(
                timeout=httpx.Timeout(60, connect=5),
                follow_redirects=False,
        ) as client:
            raw = await download_dataset_bytes(
                client,
                owner,
                repo,
                commit_sha,
                request.dataset_path,
                dataset["size"],
            )

    if len(raw) > MAX_INSPECTION_FILE_BYTES:
        raise HTTPException(
            413,
            "O ficheiro ultrapassa o limite de 25 MB para inspeção.",
        )

    # Excel is binary; text formats use the normal decoder and parser.
    if extension in {".xlsx", ".xls"}:
        encoding = "binary"
        details = await asyncio.to_thread(_inspect_excel_content, raw, extension)
    else:
        text_content, encoding = _decode_dataset_text(raw)
        details = await asyncio.to_thread(_inspect_text_content, text_content, extension)
        if extension in {".csv", ".tsv", ".json", ".jsonl", ".ndjson"}:
            license_match = await asyncio.to_thread(_detect_dataset_license, text_content, extension)
            if license_match:
                details["license_candidate"], details["license_evidence_text"] = license_match

    return {
        "repository": repository_data["repository"],
        "dataset": {
            "path": request.dataset_path,
            "size": len(raw),
            "format": extension,
            "encoding": encoding,
            **details,
        },
    }
