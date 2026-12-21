import json
import os
from functools import lru_cache
from pathlib import Path
from threading import Lock
from uuid import uuid4

import requests
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from agent import create_pokedex_agent, extract_text
from tools import (
    get_move_profile,
    get_pokemon_moves,
    get_pokemon_options,
    get_pokemon_profile,
    simular_turno_batalha,
)
from tcg_deck import (
    DeckGenerationError,
    DeckRequest,
    InvalidDeckError,
    TCGdexApiError,
    generate_deck,
)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = Field(default=None, max_length=64)


class BattleRequest(BaseModel):
    attacker: str = Field(min_length=1, max_length=40)
    defender: str = Field(min_length=1, max_length=40)
    move_name: str = Field(min_length=1, max_length=60)
    seed: int = 42


@lru_cache(maxsize=1)
def get_agent():
    return create_pokedex_agent()


app = FastAPI(
    title="Pokédex TELP API",
    description="API for the Pokédex assistant, Pokémon records, and battle simulations.",
    version="1.0.0",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

conversations: dict[str, list] = {}
conversation_lock = Lock()


@app.get("/api/pokemon-options")
def pokemon_options() -> list[dict]:
    try:
        return get_pokemon_options()
    except requests.HTTPError as exc:
        raise HTTPException(
            status_code=502,
            detail="The PokéAPI returned an error.",
        ) from exc
    except requests.RequestException as exc:
        raise HTTPException(
            status_code=502,
            detail="Could not connect to the PokéAPI.",
        ) from exc


@app.get("/api/health")
def health() -> dict:
    return {
        "status": "ok",
        "rag_indexed": Path("chroma_db/chroma.sqlite3").is_file(),
        "gemini_configured": bool(os.getenv("GOOGLE_API_KEY")),
    }


@app.get("/api/pokemon/{name_or_id}")
def pokemon_profile(name_or_id: str) -> dict:
    try:
        return get_pokemon_profile(name_or_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except requests.HTTPError as exc:
        if exc.response is not None and exc.response.status_code == 404:
            raise HTTPException(
                status_code=404,
                detail=f"Pokémon '{name_or_id}' was not found.",
            ) from exc
        raise HTTPException(
            status_code=502,
            detail="The PokéAPI returned an error.",
        ) from exc
    except requests.RequestException as exc:
        raise HTTPException(
            status_code=502,
            detail="Could not connect to the PokéAPI.",
        ) from exc


@app.get("/api/pokemon/{name_or_id}/moves")
def pokemon_moves(name_or_id: str) -> list[str]:
    try:
        return get_pokemon_moves(name_or_id)
    except requests.HTTPError as exc:
        if exc.response is not None and exc.response.status_code == 404:
            raise HTTPException(
                status_code=404,
                detail=f"Pokémon '{name_or_id}' was not found.",
            ) from exc
        raise HTTPException(
            status_code=502,
            detail="The PokéAPI returned an error.",
        ) from exc
    except requests.RequestException as exc:
        raise HTTPException(
            status_code=502,
            detail="Could not connect to the PokéAPI.",
        ) from exc


@app.get("/api/moves/{move_name}")
def move_profile(move_name: str) -> dict:
    try:
        return get_move_profile(move_name)
    except requests.HTTPError as exc:
        if exc.response is not None and exc.response.status_code == 404:
            raise HTTPException(
                status_code=404,
                detail=f"Move '{move_name}' was not found.",
            ) from exc
        raise HTTPException(
            status_code=502,
            detail="The PokéAPI returned an error.",
        ) from exc
    except requests.RequestException as exc:
        raise HTTPException(
            status_code=502,
            detail="Could not connect to the PokéAPI.",
        ) from exc


@app.post("/api/chat")
def chat(request: ChatRequest) -> dict:
    message = request.message.strip()
    if not message:
        raise HTTPException(status_code=422, detail="The message cannot be empty.")
    if not os.getenv("GOOGLE_API_KEY"):
        raise HTTPException(
            status_code=503,
            detail="Set GOOGLE_API_KEY in the .env file to use the assistant.",
        )

    conversation_id = request.conversation_id or str(uuid4())
    with conversation_lock:
        history = conversations.get(conversation_id, [])
        result = get_agent().invoke(
            {"messages": [*history, {"role": "user", "content": message}]}
        )
        messages = result["messages"]
        conversations[conversation_id] = messages

    new_messages = messages[len(history) :]
    tool_calls = [
        {
            "name": call.get("name", "tool"),
            "args": call.get("args", {}),
        }
        for item in new_messages
        for call in (getattr(item, "tool_calls", None) or [])
    ]
    return {
        "conversation_id": conversation_id,
        "answer": extract_text(messages[-1].content).strip(),
        "tools": tool_calls,
    }


@app.post("/api/battles/simulate")
def simulate_battle(request: BattleRequest) -> dict:
    result = ""
    try:
        available_moves = get_pokemon_moves(request.attacker)
        move_name = request.move_name.strip().lower()
        if move_name not in available_moves:
            raise HTTPException(
                status_code=422,
                detail=f"{request.attacker} cannot learn the move '{request.move_name}'.",
            )

        move = get_move_profile(move_name)
        if move["power"] is None:
            raise HTTPException(
                status_code=422,
                detail=f"{request.move_name} does not deal direct damage and cannot be simulated.",
            )

        result = simular_turno_batalha.invoke(
            {
                "atacante": request.attacker,
                "defensor": request.defender,
                "tipo_golpe": move["type"],
                "poder_golpe": move["power"],
                "seed": request.seed,
            }
        )
        battle = json.loads(result)
        return {
            "attacker": battle["atacante"],
            "defender": battle["defensor"],
            "move_type": battle["tipo_golpe"],
            "move_name": move["name"],
            "move_power": move["power"],
            "effectiveness": battle["multiplicador"],
            "estimated_damage": battle["dano_estimado"],
            "defender_base_hp": battle["hp_base_defensor"],
            "seed": battle["seed"],
        }
    except HTTPException:
        raise
    except requests.HTTPError as exc:
        if exc.response is not None and exc.response.status_code == 404:
            raise HTTPException(
                status_code=404,
                detail="A Pokémon or move was not found in the PokéAPI.",
            ) from exc
        raise HTTPException(
            status_code=502,
            detail="The PokéAPI returned an error during the simulation.",
        ) from exc
    except requests.RequestException as exc:
        raise HTTPException(
            status_code=502,
            detail="Could not connect to the PokéAPI during the simulation.",
        ) from exc
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Could not complete the simulation: {result}",
        ) from exc
    except (ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Could not complete the simulation: {exc}",
        ) from exc


@app.post("/api/decks/generate")
def generate_tcg_deck(request: DeckRequest) -> dict:
    if not os.getenv("GOOGLE_API_KEY"):
        raise HTTPException(
            status_code=503,
            detail="Set GOOGLE_API_KEY in the .env file to generate a deck.",
        )
    try:
        return generate_deck(request.focus, request.play_style)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except TCGdexApiError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except InvalidDeckError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"The AI could not produce a valid 60-card deck: {exc}",
        ) from exc
    except DeckGenerationError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
