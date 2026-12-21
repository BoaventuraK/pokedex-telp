# Pokédex TELP

> An interactive Pokédex powered by a LangChain agent, RAG, the PokéAPI, a battle arena, and spoken Pokédex entries.

This academic project combines a Python backend with a React + TypeScript interface:

- **Assistant:** a LangChain agent with Gemini, conversation history, and function calling;
- **TCG deck builder:** Gemini drafts a Standard deck using verified cards from TCGdex;
- **Pokédex:** Pokémon data and Pokédex entries retrieved from the PokéAPI;
- **Voice narration:** reads Pokédex entries aloud using the browser's speech synthesis;
- **Battle arena:** deterministic damage estimates using stats, move type, and a `seed`;
- **RAG:** semantic search over local documents indexed in ChromaDB.

All Pokémon-facing features are restricted to the original 151 species (National Pokédex IDs 1–151), including direct searches, battles, assistant data tools, and Pokémon in generated decks.

## Architecture

```text
web/ (React + TypeScript + Vite)
  ├── Pokédex and browser narration
  ├── Chat assistant
  ├── AI TCG deck builder
  └── Battle arena
          │ HTTP/JSON (/api)
          ▼
api.py (FastAPI)
  ├── agent.py (LangChain + Gemini)
  ├── tcg_deck.py (Pokémon TCG card lookup, AI deck drafting, and rule checks)
  ├── tools.py (PokéAPI, RAG, and battle simulation)
  └── chroma_db/ (local vector index)
          ▲
ingest.py ─┴─ PokéAPI
```

The frontend never receives the Gemini API key. Narration uses the browser's `SpeechSynthesis` API; no audio or text is sent to an external TTS service.

## Project structure

```text
.
├── agent.py             # LangChain agent and existing CLI
├── api.py               # HTTP API for the frontend
├── ingest.py            # Index Generation I Pokémon in ChromaDB
├── tools.py             # Agent tools and Pokémon profile/entry lookup
├── tcg_deck.py          # Pokémon TCG card lookup and AI deck generation
├── requirements.txt     # Python dependencies
├── web/
│   ├── src/              # React + TypeScript interface
│   ├── package.json      # Frontend scripts and dependencies
│   └── vite.config.ts    # Proxy /api requests to the local backend
├── .env                  # Local Google API key (not committed)
└── chroma_db/             # Generated vector index (not committed)
```

## Requirements

- Python 3.10 or later;
- Node.js 20 or later and npm;
- A Google AI Studio API key;
- Internet access for the PokéAPI and Gemini.

## Installation

### Python backend

From the project root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

On Windows PowerShell, activate the environment with:

```powershell
.venv\Scripts\Activate.ps1
```

### Frontend

In another terminal, from the `web/` directory:

```bash
cd web
npm install
```

## Configuration

Create a `.env` file in the project root:

```dotenv
GOOGLE_API_KEY=your-google-ai-studio-api-key
```

Do not publish this key or send it to the frontend. `.env`, virtual environments, `web/node_modules/`, `web/dist/`, and `chroma_db/` are ignored by Git.

## Run locally

### 1. Create the RAG index (once)

From the project root, with the Python environment activated:

```bash
python ingest.py
```

The script fetches and indexes all 151 Generation I Pokémon in `chroma_db/`. Run it again after changing the document language/content; deterministic IDs update existing records. Rebuild the index if it is missing or incompatible with the current embedding model.

### 2. Start the API

In a terminal, from the project root:

```bash
python -m uvicorn api:app --reload
```

The API will be available at `http://127.0.0.1:8000`. Interactive API documentation is available at `http://127.0.0.1:8000/docs`.

### 3. Start the frontend

In another terminal:

```bash
cd web
npm run dev
```

Open `http://127.0.0.1:5173`. Vite automatically proxies `/api` requests to the local backend.

The original CLI remains available with `python agent.py`.

## Interface features

### Pokédex and narration

Search by name or number to view artwork, types, measurements, stats, and a Pokédex entry. The English entry from the PokéAPI is read aloud automatically after each successful search. Use **Read description** to hear it again. The browser uses an installed English voice when available, otherwise it tries the system default voice. Voice availability and quality vary by device; some systems require a speech voice to be installed. Pause, resume, stop, and speed controls are available on the profile.

### Assistant

Chat with the agent and see which tools it used. Conversation history is kept in backend memory and is cleared when the API restarts.

### Battle arena

Enter an attacker and defender, choose one of the attacker's moves, and set a seed. Move type and power are read from the PokéAPI; moves that do not deal direct damage cannot be simulated. The same seed and parameters produce the same pseudo-random variation. The simulator provides an **academic estimate**: it uses a partial type chart and does not apply damage to HP like a full battle from the official games.

### TCG deck builder

Open **Deck Builder**, enter a Pokémon/card name to build around (for example, `Charizard`), and optionally describe the preferred play style. If that exact card name is not Standard-legal, the builder searches legal card names containing the requested Pokémon, such as a legal Mega or ex variant. If the Pokémon has no Standard-legal card at all, it generates a legal deck themed around that Pokémon's TCG type and explains that the Pokémon itself is not included. Gemini drafts a 60-card list using card IDs retrieved from TCGdex. The backend adds the focus Pokémon's evolution line when available, other current Standard-legal Basic Pokémon from recent expansions, Trainer staples, and matching Basic Energy. Requests for the Pokémon's full evolution line include every available legal stage. Type preferences such as `100% Fire`, `all Water`, or `mono Dragon` are included in the AI prompt and validated: every Pokémon must be a single-type match, while Energy is chosen to cover the selected Pokémon's attack costs. It checks that every selected ID came from TCGdex, the requested focus is included when a legal card is available, at least two different supporting Pokémon outside the focus evolution line are used, and the deck has exactly 60 cards. It also enforces the four-copy limit (except Basic Energy) and the one-ACE-SPEC limit. Click any card in the generated list to open a larger card image with its attacks, abilities, effects, and combat details. TCGdex is a public API and does not require an API key.

The generated list is a starting point, not a guarantee of tournament legality or competitive performance. Check current tournament rules, card restrictions, and the deck list before playing.
Generated decks include Pokémon only from the original 151 species available in the Pokédex; Trainer and Energy cards remain sourced from the Standard card pool.

## API

| Method and route | Purpose |
|---|---|
| `GET /api/health` | API status, RAG index presence, and whether Gemini is configured (the key is never returned). |
| `GET /api/pokemon-options` | The 151 Kanto Pokémon offered in the interface selectors. |
| `GET /api/pokemon/{name_or_id}` | Profile, stats, artwork, sample moves, and an English Pokédex entry. |
| `GET /api/pokemon/{name_or_id}/moves` | Moves available to the selected Pokémon. |
| `GET /api/moves/{move_name}` | Move type and power. |
| `POST /api/chat` | Sends `message` and optional `conversation_id`; returns the answer and tools used. |
| `POST /api/battles/simulate` | Simulates a battle using `attacker`, `defender`, `move_name`, and `seed`. |
| `POST /api/decks/generate` | Uses `focus` and optional `play_style` to return an AI-generated 60-card Standard deck. |

## Limitations and demo tips

- Pokémon data and entries depend on the PokéAPI being available;
- Voice synthesis is browser-based, so installed voices differ between devices;
- The RAG tool indexes combat records, not full biographies;
- The type chart and damage calculation are simplified;
- Chat requires `GOOGLE_API_KEY`; the Pokédex and battle arena use the PokéAPI.
- Deck generation requires `GOOGLE_API_KEY` and access to TCGdex.

For a demo, try an invalid Pokémon, search using a number instead of a name, simulate an API outage, check voice availability, and repeat the same simulation with the same seed. Explain the limitations rather than presenting the simulator as a complete recreation of the official game rules.

## Troubleshooting

### The interface cannot reach the API

Make sure `python -m uvicorn api:app --reload` is running from the project root and that the frontend was started with `npm run dev` from `web/`.

### Missing `GOOGLE_API_KEY` or Gemini errors

Make sure `.env` is in the project root and contains `GOOGLE_API_KEY=...`. Also confirm that the chat model configured in `agent.py` is available to your API key.

### `429 RESOURCE_EXHAUSTED`

The API may temporarily limit embedding or response generation. Wait before trying again.

### No English voice is available

Install or enable an English voice in your operating system's speech/accessibility settings, then reload the page. The browser determines which voices are available.

### Pokémon not found or PokéAPI unavailable

Check the spelling or search by Pokédex number. If the external API is down, try again later.
