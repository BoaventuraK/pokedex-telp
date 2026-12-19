# Pokédex TELP — RAG + Function Calling + Árbitro de Batalha (CLI)

Protótipo em linha de comando para o trabalho final de **TELP**, combinando:
- **RAG e processamento de documentos:** ingestão dos 151 Pokémon da 1ª geração (`#1` Bulbasaur ao `#151` Mew) via PokéAPI (`pokeapi.co`) e persistência em banco vetorial local (**Chroma**).
- **Ferramentas externas e *function calling*:** consulta ao vivo à PokéAPI (com cache em memória) e simulação determinística de turnos de batalha (`simular_turno_batalha` com `seed` e multiplicadores).
- **Agente orquestrador:** agente LangChain (`create_agent`) utilizando **Gemini** via `GOOGLE_API_KEY` (`gemini-3.5-flash-lite` no chat e `models/gemini-embedding-001` nos embeddings).

## Estrutura do projeto

```text
pokedex-telp/
├── .env
├── .gitignore
├── README.md
├── ingest.py      # Baixa a 1ª geração (1–151) e indexa em lotes no Chroma
├── tools.py       # Tools: buscar_lore_rag, consultar_pokeapi_ao_vivo, simular_turno_batalha
├── agent.py       # Loop CLI do agente + log de tools + extract_text()
└── chroma_db/     # Gerado após rodar ingest.py (ignorado no Git)
Pré-requisitos
Python 3.10+ (testado com Python 3.12 em Ubuntu / .venv).
Chave de API do Google AI Studio configurada em GOOGLE_API_KEY.
Acesso à internet para consultar https://pokeapi.co/api/v2 e a API do Gemini.
Instalação e bibliotecas

Crie e ative o ambiente virtual na raiz do projeto (/home/karon/pokedex-telp):

python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install \
  langchain \
  langchain-core \
  langchain-google-genai \
  langchain-chroma \
  chromadb \
  requests \
  python-dotenv

Verificação rápida dos imports:

python -c "import requests, dotenv, chromadb, langchain_chroma, langchain_google_genai; print('OK')"
Observação sobre cache do pip (Linux)

Se aparecer aviso de permissão em /home/karon/.cache/pip, você pode evitar sudo usando um diretório temporário ou corrigindo a permissão:

PIP_CACHE_DIR=/tmp/pip-cache pip install -r requirements.txt
Configuração do .env

Crie .env na raiz do projeto (uma variável por linha, sem espaços ao redor de =):

GOOGLE_API_KEY=AIza-sua-chave-aqui

Crie também um .gitignore para não versionar segredos, ambiente ou índice local:

.env
.venv/
__pycache__/
chroma_db/
Como rodar
1. Indexar a 1ª geração no Chroma (ingest.py)

Se existir um chroma_db/ antigo (por exemplo, criado com embeddings da OpenAI ou outra dimensão), remova antes de reindexar:

rm -rf chroma_db
python ingest.py

Verificação: o script deve concluir com 151 Pokémon indexados em ./chroma_db.

2. Iniciar o agente no terminal (agent.py)
python agent.py

Exemplo de entrada:

Simule um turno de charizard atacando blastoise com golpe tipo fire e seed 7
Funcionalidades e mapeamento para a banca
ingest.py: coleta dados da PokéAPI com requests.Session(), monta Document com metadados (pokemon_id, name, types, generation, source), usa IDs determinísticos (pokemon-{id}) e insere em lotes no Chroma.
tools.py:
buscar_lore_rag: consulta semântica no Chroma (./chroma_db).
consultar_pokeapi_ao_vivo: consulta a PokéAPI com cache, timeout e tratamento de erro.
simular_turno_batalha: cálculo determinístico de dano com seed e tabela de tipos.
agent.py: loop interativo com histórico, print_tool_calls() para auditoria das ferramentas acionadas e extract_text() para limpar blocos/assinaturas do Gemini.
Troubleshooting rápido
429 RESOURCE_EXHAUSTED no ingest.py: o Free Tier de embeddings possui limite por minuto (embed_content). Aguarde ~60s e retome (IDs pokemon-{id} evitam duplicidade) ou reduza BATCH_SIZE e aumente o time.sleep entre lotes.
Conflito de dimensão no Chroma: apague ./chroma_db e rode python ingest.py novamente usando models/gemini-embedding-001 tanto no ingest.py quanto no tools.py.
404 NOT_FOUND em modelo do Gemini: confira o modelo aceito pela sua chave no agent.py (atualmente gemini-3.5-flash-lite) e remova temperature se o modelo usar parâmetros fixos.
ModuleNotFoundError / OpenAIError: confirme que o .venv está ativo (which python) e que não restaram referências a OpenAIEmbeddings ou openai:gpt-4o-mini nos arquivos.