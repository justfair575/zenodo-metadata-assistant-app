# Zenodo Metadata Assistant

Aplicação web para analisar repositórios GitHub com datasets, rever metadados, gerar descrições Croissant e publicá-las no Zenodo.

## Executar localmente

### Requisitos

- Python 3.12 ou compatível com as dependências do projeto.
- Node.js e npm.
- Ollama instalado e em execução, com o modelo configurado (por omissão, `llama3.2`).

### Preparar o backend

Na raiz do projeto, cria o ambiente virtual e instala as dependências:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Copia `.env.example` para `backend/.env` e preenche apenas as credenciais das integrações que pretendes usar. Mantém `ZENODO_ACCESS_TOKEN` vazio enquanto a app estiver exposta publicamente, a menos que tenhas protegido o acesso e estejas consciente de que as publicações usam esse token.

Inicia a API:

```powershell
uvicorn app.main:app --reload
```

A API fica em `http://localhost:8000`.

### Preparar o frontend

Abre outra janela do PowerShell, na raiz do projeto:

```powershell
cd frontend
npm install
npm run dev
```

Abre <http://localhost:5173>. O servidor Vite encaminha automaticamente os pedidos `/api` e `/health` para o backend local.

## Partilhar temporariamente com ngrok

Mantém o backend e o frontend em execução. Instala e configura o ngrok seguindo o [guia oficial](https://ngrok.com/docs/getting-started/) e, numa terceira janela, executa:

```powershell
ngrok http 5173
```

Partilha o endereço HTTPS apresentado pelo ngrok. O teu computador, o backend, o frontend e o Ollama têm de permanecer ligados enquanto os colegas usam a app. Sem uma Traffic Policy de autenticação, qualquer pessoa que tenha o link consegue aceder. Não exponhas um token Zenodo ativo num backend acessível publicamente: a app usa o token configurado no servidor para as publicações.

## Integrações e segredos

- `GITHUB_TOKEN` é opcional e aumenta os limites da API GitHub.
- `ZENODO_ACCESS_TOKEN` é necessário para publicar e deve ser um token pessoal. A publicação usa o token configurado no backend.
- ORCID público pode ser consultado sem credenciais. O login OAuth requer credenciais de uma aplicação ORCID e um URL de retorno configurado.
- `OLLAMA_MODEL` define o modelo local usado para extração automática.

O `.env` real é local e está excluído do Git. Nunca coloques tokens no frontend nem os partilhes.

## Funcionalidades

- Analisa repositórios e referências GitHub, inventariando ficheiros e localizando datasets candidatos.
- Inspeciona CSV/TSV, JSON, JSONL/NDJSON e texto simples; extrai sugestões de metadados com Ollama e revisão humana.
- Valida identificadores ORCID/ROR e os campos necessários antes de gerar Croissant com `mlcroissant`.
- Permite descarregar `croissant.json` e publicar o ficheiro num depósito Zenodo, incluindo Sandbox.

A publicação cria um depósito novo e envia apenas `croissant.json`; não carrega os dados originais do GitHub.
