"""API FastAPI da aplicação *Zenodo Metadata Assistant*.

Fluxo da aplicação (cada passo corresponde a um grupo de endpoints):

    1. ``/analyze``            Analisa o repositório GitHub e lista datasets.
    2. ``/extract-dataset``    Inspeciona o dataset e pede sugestões ao Ollama.
    3. ``/metadata/confirm``   O utilizador aceita/edita/rejeita cada campo.
    4. ``/croissant/generate`` Gera e valida o ficheiro Croissant (JSON-LD).
    5. ``/zenodo/publish``     (Opcional) Publica o Croissant na sandbox Zenodo.

Auxiliares: validação de ORCID/ROR, pesquisa de organizações e estado do Ollama.
"""

import asyncio
import json
import os
import tempfile

import httpx

from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, RedirectResponse
from dotenv import load_dotenv

# O .env tem de ser carregado ANTES de importar os módulos que leem
# variáveis de ambiente no momento da importação (orcid_service, ollama_service).
load_dotenv()

from app.github_service import (  # noqa: E402  (importação depois do load_dotenv)
    MAX_CROISSANT_FILE_BYTES,
    AnalyzeRequest,
    InspectDatasetRequest,
    analyze_github_repository,
    download_dataset_bytes,
    excel_to_csv_bytes,
    get_dataset_candidate,
    get_repository_parts,
    inspect_dataset_in_repository,
    raw_github_url,
)

from app.metadata_extractor import extract_repository_metadata  # noqa: E402
from app.dataset_quality import assess_dataset_quality  # noqa: E402

from app.ollama_service import OLLAMA_MODEL, OLLAMA_URL  # noqa: E402

from app.metadata_schema import (  # noqa: E402
    ConfirmedMetadataResponse,
    ConfirmMetadataRequest,
    ExtractedMetadata,
)

from app.metadata_review import (  # noqa: E402
    apply_metadata_reviews,
    collect_generation_blockers,
    verify_creator_identities,
)

from app.croissant_generator import build_croissant, resolve_dataset_path  # noqa: E402

from app.orcid_service import (  # noqa: E402
    ORCIDInvalidIDError,
    ORCIDNameUnavailableError,
    ORCIDNotFoundError,
    ORCIDServiceError,
    consume_orcid_state,
    create_orcid_authorization_url,
    exchange_orcid_authorization_code,
    get_public_orcid_identity,
)

from app.ror_service import (  # noqa: E402
    RORInvalidIDError,
    RORNotFoundError,
    RORServiceError,
    search_organizations,
    validate_ror_id,
)

from app.zenodo_service import ZenodoPublishRequest, publish_croissant  # noqa: E402


# ============================================================
# MODELOS DE PEDIDO
# ============================================================

class CroissantGenerateRequest(InspectDatasetRequest):
    """Repositório + dataset escolhido + metadados já confirmados."""

    metadata: ExtractedMetadata


# ============================================================
# APLICAÇÃO FASTAPI
# ============================================================

app = FastAPI(
    title="Zenodo Metadata Assistant",
    version="0.5.0",
    description=(
        "GitHub dataset analysis, AI metadata extraction "
        "and MLCommons Croissant generation."
    ),
)


# ============================================================
# CORS
# ============================================================

# Origens do frontend autorizadas a chamar a API (separadas por vírgulas).
cors_origins = [
    origin.strip().rstrip("/")
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


# ============================================================
# HEALTH CHECK
# ============================================================

@app.get("/health")
async def health():
    return {"status": "ok"}


# ============================================================
# OLLAMA STATUS
# ============================================================

@app.get("/api/v1/ollama-status")
async def ollama_status():
    """Indica se o Ollama responde e se o modelo configurado está instalado.

    Nunca falha: qualquer erro de rede devolve ``available: false`` para que
    o frontend possa desativar a extração em vez de mostrar um erro.
    """

    unavailable = {
        "available": False,
        "configured_model": OLLAMA_MODEL,
        "model_installed": False,
        "installed_models": [],
    }

    try:
        async with httpx.AsyncClient(timeout=5) as client:
            response = await client.get(f"{OLLAMA_URL}/api/tags")
            response.raise_for_status()
            data = response.json()

        models = [item["name"] for item in data.get("models", [])]

        # "llama3.2" também fica satisfeito por "llama3.2:latest" (mesma base).
        configured_base = OLLAMA_MODEL.split(":")[0]

        return {
            "available": True,
            "configured_model": OLLAMA_MODEL,
            "model_installed": any(
                name == OLLAMA_MODEL or name.split(":")[0] == configured_base
                for name in models
            ),
            "installed_models": models,
        }

    except Exception:
        return unavailable


# ============================================================
# ANALISAR O REPOSITÓRIO GITHUB
# ============================================================

@app.post("/api/v1/analyze")
async def analyze_repository(request: AnalyzeRequest):
    return await analyze_github_repository(request)


# ============================================================
# EXTRAIR METADADOS DO REPOSITÓRIO (sem dataset selecionado)
# ============================================================

@app.post("/api/v1/extract")
async def extract_metadata(request: AnalyzeRequest):
    repository_data = await analyze_github_repository(request)
    metadata = await extract_repository_metadata(repository_data)

    return {
        "repository": repository_data["repository"],
        "inventory": repository_data["inventory"],
        "metadata": metadata.model_dump(),
        "dataset_candidates": repository_data["dataset_candidates"],
        "warnings": repository_data["warnings"],
    }


# ============================================================
# INSPECIONAR O DATASET SELECIONADO
# ============================================================

@app.post("/api/v1/inspect-dataset")
async def inspect_dataset(request: InspectDatasetRequest):
    # A inspeção não usa a documentação: evita descarregar README, etc.
    repository_data = await analyze_github_repository(
        request,
        read_metadata_files=False,
    )

    inspection = await inspect_dataset_in_repository(repository_data, request)
    inspection["quality"] = assess_dataset_quality(inspection["dataset"])
    return inspection


# ============================================================
# EXTRAIR METADADOS DO DATASET SELECIONADO (Ollama)
# ============================================================

@app.post("/api/v1/extract-dataset")
async def extract_dataset_metadata(request: InspectDatasetRequest):
    # 1. Analisar o repositório (inclui ler a documentação para o LLM).
    repository_data = await analyze_github_repository(request)

    # 2. Inspecionar o dataset selecionado.
    inspection = await inspect_dataset_in_repository(repository_data, request)
    quality = assess_dataset_quality(inspection["dataset"])
    if not quality["valid"]:
        raise HTTPException(status_code=422, detail={"message": "Dataset com problemas estruturais.", "quality": quality})

    # 3. Pedir sugestões de metadados ao Ollama.
    metadata = await extract_repository_metadata(
        repository_data,
        dataset_inspection=inspection["dataset"],
    )

    # 4. Devolver os resultados.
    return {
        "repository": repository_data["repository"],
        "inventory": repository_data["inventory"],
        "selected_dataset": inspection["dataset"],
        "quality": quality,
        "metadata": metadata.model_dump(),
        "dataset_candidates": repository_data["dataset_candidates"],
        "warnings": repository_data["warnings"],
    }


# ============================================================
# CONFIRMAR METADADOS (revisão humana)
# ============================================================

@app.post(
    "/api/v1/metadata/confirm",
    response_model=ConfirmedMetadataResponse,
)
async def confirm_metadata(request: ConfirmMetadataRequest):
    return await apply_metadata_reviews(request)


# ============================================================
# GERAR CROISSANT
# ============================================================

@app.post("/api/v1/croissant/generate")
async def generate_croissant_endpoint(request: CroissantGenerateRequest):
    """Gera o croissant.json a partir do dataset e dos metadados confirmados.

    O backend não confia no estado enviado pelo browser: revalida os campos
    obrigatórios, volta a verificar ORCID/ROR e volta a ler o repositório.
    """

    # 1. Os sete campos obrigatórios têm de estar confirmados e válidos.
    #    Verifica-se antes de descarregar qualquer ficheiro do GitHub.
    pending_fields, field_errors = collect_generation_blockers(request.metadata)

    if pending_fields or field_errors:
        detail = {
            "message": (
                "Não é possível gerar o Croissant. "
                "Existem campos por confirmar ou valores inválidos."
            ),
        }

        if pending_fields:
            detail["pending_fields"] = pending_fields

        if field_errors:
            detail["field_errors"] = field_errors

        raise HTTPException(status_code=422, detail=detail)

    # 2. Revalidar ORCID e ROR nos registos oficiais (a confirmação anterior
    #    não pode ser contornada por um pedido direto a este endpoint).
    request.metadata.creators.value = await verify_creator_identities(
        request.metadata.creators.value
    )

    # 3. Resolver o commit exato e validar o dataset escolhido.
    #    Não é preciso ler a documentação: poupa dezenas de pedidos.
    repository_data = await analyze_github_repository(
        request,
        read_metadata_files=False,
    )
    commit_sha = repository_data["repository"]["commit_sha"]
    candidate = get_dataset_candidate(repository_data, request)

    if candidate["size"] > MAX_CROISSANT_FILE_BYTES:
        raise HTTPException(
            status_code=413,
            detail="O dataset ultrapassa o limite de 1 MB para esta versão.",
        )

    # 4. Descarregar o ficheiro uma única vez (serve a inspeção e o Baker).
    owner, repo = get_repository_parts(request.url)

    async with httpx.AsyncClient(
            timeout=httpx.Timeout(30, connect=5),
            follow_redirects=False,
    ) as client:
        raw = await download_dataset_bytes(
            client,
            owner,
            repo,
            commit_sha,
            request.dataset_path,
            candidate["size"],
            max_bytes=MAX_CROISSANT_FILE_BYTES,
        )

    if len(raw) > MAX_CROISSANT_FILE_BYTES:
        raise HTTPException(
            status_code=413,
            detail="O dataset ultrapassa o limite de 1 MB para esta versão.",
        )

    inspection = await inspect_dataset_in_repository(
        repository_data,
        request,
        raw=raw,
    )
    quality = assess_dataset_quality(inspection["dataset"])
    if not quality["valid"]:
        raise HTTPException(status_code=422, detail={"message": "Dataset com problemas estruturais.", "quality": quality})

    # 5. URL do ficheiro na versão exata do repositório analisado.
    source_content_url = raw_github_url(
        owner,
        repo,
        commit_sha,
        request.dataset_path,
    )

    # 6. Pasta temporária (apagada automaticamente no fim do pedido).
    with tempfile.TemporaryDirectory(
            prefix="zenodo_metadata_croissant_",
    ) as temp_dir:
        dataset_directory = Path(temp_dir).resolve()

        source_extension = Path(request.dataset_path).suffix.lower()
        baker_dataset_path = Path(request.dataset_path).as_posix()
        if source_extension in {".xlsx", ".xls"}:
            baker_dataset_path = "__croissant__/data.csv"
            local_dataset = resolve_dataset_path(dataset_directory, baker_dataset_path)
            local_dataset.parent.mkdir(parents=True, exist_ok=True)
            local_dataset.write_bytes(excel_to_csv_bytes(
                raw,
                source_extension,
                inspection["dataset"].get("sheet_name"),
            ))
        else:
            local_dataset = resolve_dataset_path(dataset_directory, request.dataset_path)
            local_dataset.parent.mkdir(parents=True, exist_ok=True)
            local_dataset.write_bytes(raw)

        # 7. Gerar e validar o Croissant. O Baker e o mlcroissant são
        #    síncronos e pesados: correm numa thread para não bloquear a API.
        #    O JSON é lido para memória antes de a pasta ser apagada.
        croissant = await asyncio.to_thread(
            build_croissant,
            dataset_directory=dataset_directory,
            dataset_relative_path=baker_dataset_path,
            output_path=dataset_directory / "croissant.json",
            source_content_url=source_content_url,
            repository_url=repository_data["repository"]["url"],
            metadata=request.metadata,
            inspection=inspection,
            source_file_bytes=raw if source_extension in {".xlsx", ".xls"} else None,
        )

    return {
        "filename": "croissant.json",
        "format": "JSON-LD",
        "validated": True,
        "repository": repository_data["repository"]["full_name"],
        "commit_sha": commit_sha,
        "selected_dataset": inspection["dataset"]["path"],
        "croissant": croissant,
    }


# ============================================================
# PUBLICAR NO ZENODO (sandbox)
# ============================================================

@app.post("/api/v1/zenodo/publish")
async def publish_to_zenodo(request: ZenodoPublishRequest):
    """Cria e publica um depósito Zenodo contendo croissant.json."""

    return await publish_croissant(request)


# ============================================================
# ORCID — VALIDAÇÃO PÚBLICA
# ============================================================

@app.get("/api/v1/orcid/validate/{orcid_id}")
async def validate_orcid_record(orcid_id: str):
    """Obtém o nome público associado a um ORCID iD."""

    try:
        return await get_public_orcid_identity(orcid_id)
    except ORCIDInvalidIDError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ORCIDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ORCIDNameUnavailableError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ORCIDServiceError as exc:
        raise HTTPException(
            status_code=503,
            detail=(
                "Não foi possível consultar a API ORCID. "
                "Tenta novamente mais tarde."
            ),
        ) from exc


# ============================================================
# ORCID — LOGIN OAUTH (fluxo em janela popup)
# ============================================================
# Nota: o frontend atual valida ORCIDs pela API pública
# (/orcid/validate). Estes dois endpoints implementam o fluxo
# OAuth "Authorization Code" para provar a titularidade do ORCID.

ORCID_MESSAGE_SOURCE = "zenodo-metadata-orcid"


@app.get("/api/v1/orcid/authorize")
async def orcid_authorize():
    """Inicia a autenticação ORCID e redireciona para o Sandbox."""

    return RedirectResponse(
        url=create_orcid_authorization_url(),
        status_code=302,
    )


def _orcid_popup_response(payload: dict, status_code: int = 200) -> HTMLResponse:
    """Página mínima que envia o resultado OAuth à janela da aplicação."""

    frontend_origin = os.getenv(
        "FRONTEND_ORIGIN",
        "http://localhost:5173",
    ).rstrip("/")

    # "</" é escapado para que o JSON não consiga fechar a tag <script>.
    payload_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    origin_json = json.dumps(frontend_origin)

    html = f"""<!doctype html>
<html lang="pt">
<head><meta charset="utf-8"><title>Autenticação ORCID</title></head>
<body>
<p>Autenticação ORCID concluída. Podes fechar esta janela.</p>
<script>
const payload = {payload_json};
if (window.opener && !window.opener.closed) {{
  // Só a origem do frontend configurado recebe a mensagem.
  window.opener.postMessage(payload, {origin_json});
}}
window.close();
</script>
</body>
</html>"""

    return HTMLResponse(content=html, status_code=status_code)


def _orcid_popup_error(message: str, status_code: int) -> HTMLResponse:
    return _orcid_popup_response(
        {
            "source": ORCID_MESSAGE_SOURCE,
            "status": "error",
            "message": message,
        },
        status_code,
    )


@app.get("/api/v1/orcid/callback", response_class=HTMLResponse)
async def orcid_callback(
        code: str | None = None,
        state: str | None = None,
        error: str | None = None,
):
    """Recebe o retorno OAuth e envia o resultado à janela da aplicação."""

    if error:
        if state:
            consume_orcid_state(state)  # invalida o state mesmo em caso de erro
        return _orcid_popup_error(
            "A autorização ORCID foi cancelada ou recusada.",
            400,
        )

    if not code or not state:
        return _orcid_popup_error(
            "A resposta ORCID não contém o código e o state necessários.",
            400,
        )

    try:
        result = await exchange_orcid_authorization_code(
            code=code,
            state=state,
        )
    except ValueError as exc:
        return _orcid_popup_error(str(exc), 400)
    except RuntimeError:
        return _orcid_popup_error(
            "Não foi possível concluir a autenticação com a ORCID. "
            "Confirma a ligação e as credenciais configuradas.",
            502,
        )

    return _orcid_popup_response({
        "source": ORCID_MESSAGE_SOURCE,
        "status": "authenticated",
        "creator": {
            "creator_type": "person",
            "name": result["name"],
            "orcid_id": result["orcid"],
        },
        "creator_session_token": result["creator_session_token"],
    })


# ============================================================
# ROR — PESQUISAR ORGANIZAÇÕES
# ============================================================

@app.get("/api/v1/ror/search")
async def search_ror_organizations(
        query: str = Query(
            ...,
            min_length=2,
            max_length=200,
            description="Nome ou parte do nome da organização.",
        ),
        page: int = Query(1, ge=1, le=500),
):
    """Pesquisa organizações no registo público ROR."""

    try:
        return await search_organizations(query=query, page=page)

    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    except RORServiceError as exc:
        raise HTTPException(
            status_code=503,
            detail=(
                "Não foi possível consultar o registo ROR. "
                "Tenta novamente mais tarde."
            ),
        ) from exc


# ============================================================
# ROR — VALIDAR IDENTIFICADOR
# ============================================================

@app.get("/api/v1/ror/validate/{ror_id}")
async def validate_ror_organization(ror_id: str):
    """Confirma que o ROR iD corresponde a um registo existente."""

    try:
        return await validate_ror_id(ror_id)

    except RORInvalidIDError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    except RORNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail="O ROR iD não existe no registo ROR.",
        ) from exc

    except RORServiceError as exc:
        raise HTTPException(
            status_code=503,
            detail=(
                "Não foi possível consultar o registo ROR. "
                "Tenta novamente mais tarde."
            ),
        ) from exc
