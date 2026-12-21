import json
import random
import re
import requests
from langchain_chroma import Chroma
from langchain_core.tools import tool
from langchain_google_genai import GoogleGenerativeAIEmbeddings

POKEAPI_BASE = "https://pokeapi.co/api/v2"
_CACHE: dict[str, dict] = {}
_SPECIES_CACHE: dict[str, dict] = {}
_MOVE_CACHE: dict[str, dict] = {}
_POKEMON_OPTIONS: list[dict] | None = None

# Simplified type multipliers for the MVP; expand using /type/{id} later.
TYPE_CHART: dict[str, dict[str, float]] = {
    "fire": {"grass": 2.0, "water": 0.5, "fire": 0.5},
    "water": {"fire": 2.0, "grass": 0.5, "water": 0.5},
    "grass": {"water": 2.0, "fire": 0.5, "grass": 0.5},
    "electric": {"water": 2.0, "grass": 0.5},
    "ghost": {"ghost": 2.0, "normal": 0.0},
}


def _get_vector_store() -> Chroma:
    return Chroma(
        collection_name="pokedex_telp",
        embedding_function=GoogleGenerativeAIEmbeddings(model="models/gemini-embedding-001"),
        persist_directory="./chroma_db",
    )


def _get_pokemon_data(nome_ou_id: str) -> dict:
    key = nome_ou_id.strip().lower()
    if not key:
        raise ValueError("Enter a Pokémon name or number.")
    if key not in _CACHE:
        response = requests.get(f"{POKEAPI_BASE}/pokemon/{key}", timeout=8)
        response.raise_for_status()
        _CACHE[key] = response.json()
    return _CACHE[key]


def get_pokemon_moves(nome_ou_id: str) -> list[str]:
    data = _get_pokemon_data(nome_ou_id)
    return [item["move"]["name"] for item in data["moves"]]


def get_pokemon_options() -> list[dict]:
    global _POKEMON_OPTIONS
    if _POKEMON_OPTIONS is None:
        response = requests.get(
            f"{POKEAPI_BASE}/pokemon",
            params={"limit": 151},
            timeout=8,
        )
        response.raise_for_status()
        _POKEMON_OPTIONS = [
            {
                "id": int(item["url"].rstrip("/").split("/")[-1]),
                "name": item["name"],
            }
            for item in response.json()["results"]
        ]
    return _POKEMON_OPTIONS


def get_move_profile(move_name: str) -> dict:
    key = move_name.strip().lower()
    if not key:
        raise ValueError("Enter a move name.")
    if key not in _MOVE_CACHE:
        response = requests.get(f"{POKEAPI_BASE}/move/{key}", timeout=8)
        response.raise_for_status()
        _MOVE_CACHE[key] = response.json()

    data = _MOVE_CACHE[key]
    return {
        "name": data["name"],
        "type": data["type"]["name"],
        "power": data["power"],
    }


def get_pokemon_profile(nome_ou_id: str) -> dict:
    """Fetch battle stats and an English Pokédex entry for the interface."""
    data = _get_pokemon_data(nome_ou_id)
    species_id = str(data["species"]["url"].rstrip("/").split("/")[-1])
    if species_id not in _SPECIES_CACHE:
        response = requests.get(
            f"{POKEAPI_BASE}/pokemon-species/{species_id}",
            timeout=8,
        )
        response.raise_for_status()
        _SPECIES_CACHE[species_id] = response.json()

    species = _SPECIES_CACHE[species_id]
    entries = species.get("flavor_text_entries", [])
    description = ""
    description_language = ""
    for language in ("en", "en-gb", "en-us"):
        entry = next(
            (
                item
                for item in entries
                if item.get("language", {}).get("name") == language
            ),
            None,
        )
        if entry:
            description = " ".join(
                entry["flavor_text"].replace("\n", " ").replace("\f", " ").split()
            )
            description_language = language
            break

    stats = {item["stat"]["name"]: item["base_stat"] for item in data["stats"]}
    return {
        "id": data["id"],
        "name": data["name"],
        "types": [item["type"]["name"] for item in data["types"]],
        "stats": {
            "hp": stats.get("hp"),
            "attack": stats.get("attack"),
            "defense": stats.get("defense"),
            "special_attack": stats.get("special-attack"),
            "special_defense": stats.get("special-defense"),
            "speed": stats.get("speed"),
        },
        "height": data["height"],
        "weight": data["weight"],
        "sprite": data["sprites"]["other"]["official-artwork"]["front_default"]
        or data["sprites"]["front_default"],
        "description": description,
        "description_language": description_language,
        "description_source": "PokéAPI Pokédex entry",
        "moves": [item["move"]["name"] for item in data["moves"][:8]],
    }


@tool
def buscar_lore_rag(consulta: str) -> str:
    """Search Pokémon records and notes in the local vector database (RAG)."""
    store = _get_vector_store()
    results = store.similarity_search(consulta, k=3)
    if not results:
        return "No documents found in the vector database."
    return "\n---\n".join(doc.page_content for doc in results)


@tool
def consultar_pokeapi_ao_vivo(nome_ou_id: str) -> str:
    """Query the PokéAPI for Pokémon types, base stats, and sprite."""
    key = nome_ou_id.strip().lower()
    try:
        data = _get_pokemon_data(key)
    except requests.HTTPError as exc:
        if exc.response is not None and exc.response.status_code == 404:
            return f"Pokémon '{key}' was not found in the PokéAPI."
        return f"External PokéAPI request failed: {exc}"
    except requests.RequestException as exc:
        return f"External PokéAPI request failed: {exc}"
    except ValueError as exc:
        return str(exc)

    stats = {item["stat"]["name"]: item["base_stat"] for item in data["stats"]}
    return json.dumps(
        {
            "id": data["id"],
            "name": data["name"],
            "types": [item["type"]["name"] for item in data["types"]],
            "hp": stats.get("hp"),
            "attack": stats.get("attack"),
            "defense": stats.get("defense"),
            "speed": stats.get("speed"),
            "sprite": data["sprites"]["front_default"],
        },
        ensure_ascii=False,
    )


def _obter_pokemon_para_batalha(nome_ou_id: str) -> dict:
    """Fetch battle stats from local RAG first, falling back to live PokéAPI."""
    key = nome_ou_id.strip().lower()
    if key:
        store = _get_vector_store()
        docs = store.similarity_search(key, k=1)
        if docs:
            doc = docs[0]
            nome_rag = doc.metadata.get("name", "").lower()
            if nome_rag == key or str(doc.metadata.get("pokemon_id", "")) == key:
                content = doc.page_content
                hp_match = re.search(r"HP=(\d+)", content)
                atk_match = re.search(r"ATK=(\d+)", content)
                def_match = re.search(r"DEF=(\d+)", content)
                types_str = doc.metadata.get("types", "")
                if hp_match and atk_match and def_match:
                    return {
                        "name": nome_rag,
                        "types": [t.strip() for t in types_str.split(",") if t.strip()],
                        "hp": int(hp_match.group(1)),
                        "attack": int(atk_match.group(1)),
                        "defense": int(def_match.group(1)),
                    }

    raw = consultar_pokeapi_ao_vivo.invoke({"nome_ou_id": nome_ou_id})
    return json.loads(raw)


@tool
def simular_turno_batalha(
    atacante: str,
    defensor: str,
    tipo_golpe: str,
    poder_golpe: int = 60,
    seed: int = 42,
) -> str:
    """Calculate a deterministic battle turn prioritizing RAG stats with PokéAPI fallback."""
    rng = random.Random(seed)
    try:
        atk = _obter_pokemon_para_batalha(atacante)
        def_ = _obter_pokemon_para_batalha(defensor)
    except (json.JSONDecodeError, ValueError):
        return f"Could not simulate the battle for '{atacante}' vs '{defensor}'."

    mult = 1.0
    for d_type in def_.get("types", []):
        mult *= TYPE_CHART.get(tipo_golpe.lower(), {}).get(d_type, 1.0)

    jitter = rng.uniform(0.85, 1.0)
    base_atk = max(1, atk.get("attack", 50))
    base_def = max(1, def_.get("defense", 50))
    dano = max(1, int((((22 * poder_golpe * (base_atk / base_def)) / 50) + 2) * mult * jitter))

    resultado = {
        "atacante": atk["name"],
        "defensor": def_["name"],
        "tipo_golpe": tipo_golpe.lower(),
        "multiplicador": mult,
        "dano_estimado": dano,
        "hp_base_defensor": def_.get("hp"),
        "seed": seed,
    }
    return json.dumps(resultado, ensure_ascii=False)
