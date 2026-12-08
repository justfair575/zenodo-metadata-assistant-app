"""Publicação no Zenodo (sandbox) através da API de depósitos.

Fluxo: criar depósito -> atualizar metadados -> carregar o croissant.json ->
publicar. Cada passo é identificado em ``stage`` para que uma falha produza
uma mensagem útil ("Falha na criação do depósito (HTTP 401)").

Limitações conhecidas (trabalho académico):
- Usa um *access token* pessoal (``ZENODO_ACCESS_TOKEN``) configurado no
  servidor: quem aceder ao backend publica em nome dessa conta.
- O criador do depósito é fixo (``DEPOSIT_CREATOR_NAME``); os criadores
  confirmados pelo utilizador seguem no ficheiro Croissant.
"""

import json
import os

import httpx

from fastapi import HTTPException
from pydantic import BaseModel


# Por omissão usa-se SEMPRE a sandbox, nunca o Zenodo de produção.
DEFAULT_ZENODO_BASE_URL = "https://sandbox.zenodo.org"

# Comunidade de teste a que se associa o depósito quando o autor é do ISCTE.
ISCTE_COMMUNITY_ID = "iscte_teste"

# Nome apresentado como criador do depósito (campo obrigatório do Zenodo).
DEPOSIT_CREATOR_NAME = "Zenodo Metadata Assistant"

ZENODO_TIMEOUT_SECONDS = 60


class ZenodoPublishRequest(BaseModel):
    croissant: dict
    title: str
    description: str
    iscte_affiliated: bool = False


async def publish_croissant(request: ZenodoPublishRequest) -> dict:
    """Cria e publica um depósito Zenodo contendo croissant.json.

    Devolve ``{"id", "doi", "url"}`` do depósito publicado.
    """

    # Lido a cada pedido para refletir alterações ao .env após reinício.
    base_url = os.getenv(
        "ZENODO_BASE_URL", DEFAULT_ZENODO_BASE_URL
    ).strip().rstrip("/")
    access_token = os.getenv("ZENODO_ACCESS_TOKEN", "").strip()

    if not access_token:
        raise HTTPException(
            status_code=503,
            detail="Configura ZENODO_ACCESS_TOKEN no backend/.env.",
        )

    headers = {"Authorization": f"Bearer {access_token}"}
    deposits_url = f"{base_url}/api/deposit/depositions"

    async with httpx.AsyncClient(timeout=ZENODO_TIMEOUT_SECONDS) as client:
        stage = "criação do depósito"

        try:
            # 1. Criar um depósito vazio.
            created = await client.post(deposits_url, headers=headers, json={})
            created.raise_for_status()
            deposition_id = created.json()["id"]

            # 2. Preencher os metadados mínimos exigidos pelo Zenodo.
            stage = "atualização dos metadados"
            metadata = {
                "title": request.title,
                "upload_type": "dataset",
                "description": request.description,
                "creators": [{"name": DEPOSIT_CREATOR_NAME}],
            }
            if request.iscte_affiliated:
                metadata["communities"] = [{"identifier": ISCTE_COMMUNITY_ID}]

            updated = await client.put(
                f"{deposits_url}/{deposition_id}",
                headers=headers,
                json={"metadata": metadata},
            )
            updated.raise_for_status()

            # 3. Carregar o ficheiro Croissant.
            stage = "upload do ficheiro croissant.json"
            uploaded = await client.post(
                f"{deposits_url}/{deposition_id}/files",
                headers=headers,
                data={"name": "croissant.json"},
                files={
                    "file": (
                        "croissant.json",
                        json.dumps(request.croissant, ensure_ascii=False),
                        "application/ld+json",
                    )
                },
            )
            uploaded.raise_for_status()

            # 4. Publicar (atribui o DOI; deixa de ser possível apagar).
            stage = "publicação do depósito"
            published = await client.post(
                f"{deposits_url}/{deposition_id}/actions/publish",
                headers=headers,
            )
            published.raise_for_status()
            result = published.json()

            return {
                "id": result["id"],
                "doi": result.get("doi"),
                "url": result.get("links", {}).get("html"),
            }

        except httpx.HTTPStatusError as exc:
            detail = f"Falha na {stage} (HTTP {exc.response.status_code})."
            try:
                payload = exc.response.json()
                message = payload.get("message") or payload.get("errors")
                if message:
                    detail += f" Resposta Zenodo: {message}"
            except Exception:
                # Corpo sem JSON: mantém-se apenas o código HTTP.
                pass
            raise HTTPException(status_code=502, detail=detail) from exc

        except (httpx.HTTPError, KeyError, ValueError) as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Falha na {stage}: {type(exc).__name__}.",
            ) from exc
