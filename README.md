# Zenodo Metadata Assistant

Aplicação web para analisar repositórios GitHub, inspecionar conjuntos de dados, sugerir e rever metadados, gerar um ficheiro Croissant e, opcionalmente, publicá-lo no Zenodo.

## Funcionalidades e formatos

- Analisa um repositório público do GitHub e uma referência (ramo, etiqueta ou confirmação).
- Apresenta ficheiros de dados que consegue inspecionar: CSV, TSV, JSON, JSONL, NDJSON, TXT, XLSX e XLS.
- Extrai sugestões de metadados com Ollama. As sugestões só ficam confirmadas após revisão do utilizador.
- Valida ORCID e ROR através dos respetivos registos. A autenticação ORCID por OAuth confirma a titularidade do ORCID iD.
- Gera e valida Croissant. A geração está limitada a CSV, TSV, XLSX e XLS.
- Permite descarregar `croissant.json` e publicá-lo como um novo depósito Zenodo. Só o ficheiro Croissant é enviado; os dados originais do GitHub não são carregados.

## Requisitos

- Python 3.12 ou superior (o projeto também foi executado com Python 3.14).
- Node.js compatível com Vite 8 (Node.js 20.19+ ou 22.12+).
- Ollama para extração de metadados e um modelo descarregado, por exemplo `llama3.2`.
- Credenciais ORCID para consultar os registos públicos e autenticar utilizadores.
- Um token Zenodo apenas se for necessário publicar depósitos.
- Um token GitHub é opcional; aumenta o limite de pedidos à API.

## Configuração do backend

Na raiz do projeto, prepara o ambiente virtual e instala as dependências:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Para executar também os testes:

```powershell
pip install -r requirements-dev.txt
pytest
```

Cria `backend/.env` a partir do modelo e preenche as credenciais necessárias:

```powershell
Copy-Item .env.example .env
```

Executa o comando dentro da pasta `backend`. O ficheiro `.env` não deve ser enviado para o Git nem partilhado.

Inicia o Ollama e descarrega o modelo configurado. Por omissão, a aplicação usa `llama3.2`:

```powershell
ollama pull llama3.2
```

Inicia a API a partir da pasta `backend`:

```powershell
uvicorn app.main:app --reload
```

A API fica disponível em `http://localhost:8000`.

## Configuração do frontend

Abre outro terminal na raiz do projeto:

```powershell
cd frontend
npm install
npm run dev
```

Abre `http://localhost:5173`. Em desenvolvimento, o Vite encaminha `/api` e `/health` para `http://127.0.0.1:8000`. Não é necessário definir `VITE_API_URL` neste modo.

Se frontend e backend estiverem em origens diferentes, define `VITE_API_URL` para a origem pública do backend e acrescenta a origem do frontend a `CORS_ORIGINS` no backend.

## Variáveis de ambiente

| Variável | Necessária para | Valor habitual / observações |
| --- | --- | --- |
| `GITHUB_TOKEN` | Análise GitHub com limites superiores | Opcional. Token pessoal com acesso de leitura a repositórios públicos. |
| `ORCID_CLIENT_ID` | Consulta pública ORCID e OAuth | ID de uma aplicação ORCID registada. |
| `ORCID_CLIENT_SECRET` | Consulta pública ORCID e OAuth | Segredo da aplicação ORCID. Mantém-no apenas no backend. |
| `ORCID_API_BASE_URL` | Seleção do ambiente ORCID | `https://sandbox.orcid.org` para testes; `https://orcid.org` para produção. |
| `ORCID_REDIRECT_URI` | Callback OAuth ORCID | URL completo terminado em `/api/v1/orcid/callback`. Tem de corresponder exatamente ao callback autorizado na aplicação ORCID. |
| `FRONTEND_ORIGIN` | Resposta do popup OAuth | Origem do frontend, sem caminho. Ex.: `https://o-teu-dominio.ngrok-free.dev`. Não é o callback. |
| `CORS_ORIGINS` | Pedidos frontend/backend entre origens | Origens do frontend separadas por vírgulas. O valor por omissão cobre localhost. |
| `OLLAMA_URL` | Extração de metadados | Por omissão `http://localhost:11434`. |
| `OLLAMA_MODEL` | Extração de metadados | Por omissão `llama3.2`; o modelo tem de estar instalado no Ollama. |
| `OLLAMA_TIMEOUT` | Extração de metadados | Tempo máximo em segundos; por omissão `180`. |
| `ZENODO_ACCESS_TOKEN` | Publicação no Zenodo | Token da conta que fará as publicações. É necessário apenas para publicar. |
| `ZENODO_BASE_URL` | Seleção do ambiente Zenodo | Por omissão `https://sandbox.zenodo.org`. Usa `https://zenodo.org` apenas quando quiseres publicar em produção. |

O modelo preenchível está em [`backend/.env.example`](backend/.env.example). Nunca coloques segredos em variáveis `VITE_*`: estas variáveis são compiladas para o frontend e ficam visíveis no browser.

## ORCID: sandbox, callback e ngrok

O OAuth ORCID exige uma aplicação registada no ambiente escolhido. As credenciais e o URL de callback têm de ser do mesmo ambiente: credenciais Sandbox com `https://sandbox.orcid.org`, ou credenciais de produção com `https://orcid.org`.

Para testar remotamente, o frontend é servido pelo Vite e o ngrok expõe essa porta. Mantém o backend e o Ollama a correr localmente e inicia o Vite com `npm run dev`. Noutro terminal:

```powershell
ngrok http 5173
```

Supondo que o ngrok apresenta `https://abc123.ngrok-free.dev`, configura no `backend/.env`:

```env
FRONTEND_ORIGIN=https://abc123.ngrok-free.dev
ORCID_REDIRECT_URI=https://abc123.ngrok-free.dev/api/v1/orcid/callback
```

Regista exatamente `https://abc123.ngrok-free.dev/api/v1/orcid/callback` como callback autorizado na aplicação ORCID Sandbox. O callback é a URL pública encaminhada pelo Vite para o backend; `FRONTEND_ORIGIN` é apenas a origem que recebe a mensagem de conclusão do popup. Não acrescentes `/api/v1/orcid/callback` a `FRONTEND_ORIGIN`.

O endereço gratuito do ngrok pode mudar. Sempre que mudar, atualiza `FRONTEND_ORIGIN`, `ORCID_REDIRECT_URI` e o callback registado na ORCID. O `frontend/vite.config.ts` também tem uma lista `server.allowedHosts`: atualiza essa lista para incluir o novo domínio ngrok. Reinicia o backend e o Vite após alterar estas definições.

Para uso local sem ngrok, podes usar `FRONTEND_ORIGIN=http://localhost:5173` e `ORCID_REDIRECT_URI=http://localhost:8000/api/v1/orcid/callback`; adiciona esse callback à aplicação ORCID, se o ambiente o aceitar. O endpoint OAuth valida HTTPS em endereços remotos e permite HTTP apenas para `localhost` ou `127.0.0.1`.

O fluxo usa `state` aleatório e de utilização única para proteger o callback. O estado, as sessões de criador e os tokens OAuth são mantidos em memória; reiniciar o backend invalida os fluxos/sessões em curso. Esta implementação destina-se a desenvolvimento num único processo.

## Zenodo: sandbox e produção

A aplicação usa `https://sandbox.zenodo.org` por omissão. Cria uma conta e um token na Sandbox para testar. O `ZENODO_ACCESS_TOKEN` é um token pessoal: quem conseguir aceder à aplicação pode pedir ao backend que publique na conta associada a esse token.

Mantém a aplicação privada enquanto usas um token. Não exponhas o backend ou o link ngrok publicamente com um token ativo sem proteção de acesso. Para produção, configura conscientemente `ZENODO_BASE_URL=https://zenodo.org` e um token de produção. A publicação cria um depósito novo e a ação de publicar atribui um DOI; confirma os metadados antes de a executar.

## Segurança e limitações

- Não partilhes `backend/.env`, tokens, segredos ORCID ou capturas que os revelem. Se um segredo foi exposto, revoga-o e cria outro.
- Sem `GITHUB_TOKEN`, a análise pode atingir os limites de pedidos anónimos do GitHub.
- A consulta e a autenticação ORCID necessitam de `ORCID_CLIENT_ID` e `ORCID_CLIENT_SECRET`; sem estas credenciais, a integração ORCID não funciona.
- A aplicação e o fluxo OAuth guardam estado em memória e não foram preparados para várias instâncias de backend.
- O Ollama corre na máquina que executa o backend; os utilizadores remotos dependem dessa máquina e do modelo instalado.
- Os formatos inspecionáveis não são todos elegíveis para gerar Croissant. A geração aceita apenas CSV, TSV, XLSX e XLS.
