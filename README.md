# Pokédex TELP

> Agente de Pokédex em linha de comando com RAG, function calling e simulação determinística de batalhas.

Este projeto foi desenvolvido para a disciplina TELP e integra:

- **RAG local** com os dados da 1ª geração (`#1`–`#151`) no ChromaDB;
- **Function calling** com ferramentas LangChain;
- **Consulta em tempo real** à PokéAPI;
- **Simulação de dano** com semente (`seed`) e tabela simplificada de tipos;
- **Interface CLI** com histórico da conversa e registro das ferramentas utilizadas.

## Índice

- [Arquitetura](#arquitetura)
- [Estrutura do projeto](#estrutura-do-projeto)
- [Pré-requisitos](#pré-requisitos)
- [Instalação](#instalação)
- [Configuração](#configuração)
- [Como executar](#como-executar)
- [Exemplos](#exemplos)
- [Ferramentas disponíveis](#ferramentas-disponíveis)
- [Resolução de problemas](#resolução-de-problemas)

## Arquitetura

```text
Usuário
  │
  ▼
agent.py ── LangChain Agent ── Gemini
  │             │
  │             ├── buscar_lore_rag ────── ChromaDB (chroma_db/)
  │             │                           ▲
  │             └── consultar_pokeapi_ao_vivo │ ingestão
  │                         │                 │
  │                         └── PokéAPI ◄──── ingest.py
  │
  └── simular_turno_batalha ── PokéAPI + cálculo local determinístico
```

## Estrutura do projeto

```text
.
├── agent.py      # Loop interativo do agente e registro das chamadas
├── ingest.py     # Coleta os Pokémon da 1ª geração e cria o índice RAG
├── tools.py      # Busca RAG, consulta à PokéAPI e simulação de batalha
├── README.md     # Documentação do projeto
├── .env          # Variáveis locais e chave da API (não versionado)
├── .gitignore    # Arquivos ignorados pelo Git
└── chroma_db/    # Banco vetorial persistido (gerado pela ingestão)
```

## Pré-requisitos

- Python **3.10 ou superior**;
- Uma chave da API do Google AI Studio;
- Conexão com a internet para acessar a PokéAPI e a API do Gemini;
- Ambiente Linux, macOS ou Windows com suporte a ambientes virtuais Python.

## Instalação

Na raiz do projeto, crie e ative um ambiente virtual:

```bash
python3 -m venv .venv
```

Linux/macOS:

```bash
source .venv/bin/activate
```

Windows (PowerShell):

```powershell
.venv\Scripts\Activate.ps1
```

Atualize o `pip` e instale as dependências:

```bash
python -m pip install --upgrade pip
python -m pip install \
  langchain \
  langchain-core \
  langchain-google-genai \
  langchain-chroma \
  chromadb \
  requests \
  python-dotenv
```

Confirme que os imports estão disponíveis:

```bash
python -c "import requests, dotenv, chromadb, langchain_chroma, langchain_google_genai; print('Dependências OK')"
```

## Configuração

Crie um arquivo `.env` na raiz do projeto:

```dotenv
GOOGLE_API_KEY=sua-chave-da-api
```

Não compartilhe nem versione essa chave. O `.gitignore` já exclui `.env`, `.venv/` e `chroma_db/`.

## Como executar

### 1. Criar o banco vetorial

Se houver um índice antigo, remova-o antes de reindexar para evitar conflitos de modelo ou dimensão:

```bash
rm -rf chroma_db
python ingest.py
```

No Windows (PowerShell), use:

```powershell
Remove-Item -Recurse -Force chroma_db -ErrorAction SilentlyContinue
python ingest.py
```

O processo baixa os dados da 1ª geração e cria documentos para os 151 Pokémon. Ao final, é possível verificar a mensagem:

```text
Concluído! 151 Pokémon da 1ª geração indexados em ./chroma_db
```

### 2. Iniciar o agente

```bash
python agent.py
```

Digite `sair` ou `exit` para encerrar o CLI.

## Exemplos

Consulte lore armazenado no índice local:

```text
Você: Quais são os tipos e os stats base do Pikachu?
```

Consulte dados atualizados da PokéAPI:

```text
Você: Mostre o ID, os tipos e os stats de Mew
```

Simule uma batalha determinística:

```text
Você: Simule um turno de Charizard atacando Blastoise com um golpe fire de poder 60 e seed 7
```

O agente exibe também as ferramentas utilizadas e seus argumentos, por exemplo:

```text
[Tools usadas: consultar_pokeapi_ao_vivo({"nome_ou_id": "charizard"})]
```

## Ferramentas disponíveis

| Ferramenta | Responsabilidade |
|---|---|
| `buscar_lore_rag` | Busca os documentos Pokémon mais relevantes no ChromaDB por similaridade semântica. |
| `consultar_pokeapi_ao_vivo` | Consulta tipos, stats e sprite na PokéAPI, com timeout e cache em memória. |
| `simular_turno_batalha` | Estima dano usando Attack/Defense dos Pokémon, poder do golpe, multiplicadores de tipo e `seed`. |

A tabela de tipos da simulação é simplificada e cobre os tipos usados pelo MVP. Portanto, o resultado é uma estimativa acadêmica e não uma implementação completa das regras oficiais dos jogos.

## Resolução de problemas

### `GOOGLE_API_KEY` não encontrada

- Confirme que o arquivo `.env` está na raiz do projeto;
- Verifique se a variável foi escrita sem espaços adicionais;
- Reinicie o terminal após ativar o ambiente virtual.

### `429 RESOURCE_EXHAUSTED`

O limite gratuito da API pode bloquear temporariamente o processamento de embeddings. Aguarde alguns segundos ou minutos e execute `python ingest.py` novamente. Os IDs determinísticos (`pokemon-{id}`) permitem que a reexecução atualize os documentos sem duplicá-los.

### `404 NOT_FOUND` em um modelo Gemini

Confirme que o modelo configurado em `agent.py` está disponível para sua chave. O projeto utiliza atualmente `gemini-3.5-flash-lite` no chat e `models/gemini-embedding-001` nos embeddings.

### Conflito de dimensão no Chroma

Apague o índice e reindexe:

```bash
rm -rf chroma_db
python ingest.py
```

Isso é necessário quando o diretório foi criado com embeddings de modelo ou dimensão diferentes.

### `ModuleNotFoundError`

Confirme que o ambiente virtual está ativo e que o Python correto está sendo executado:

```bash
python -c "import sys; print(sys.executable)"
python -c "import langchain_chroma, langchain_google_genai; print('OK')"
```
