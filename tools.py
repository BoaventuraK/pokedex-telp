import json
import random
import requests
from langchain_chroma import Chroma
from langchain_core.tools import tool
from langchain_google_genai import GoogleGenerativeAIEmbeddings

POKEAPI_BASE = "https://pokeapi.co/api/v2"
_CACHE: dict[str, dict] = {}

# Tabela simplificada de multiplicadores para o MVP (expanda depois via /type/{id})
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


@tool
def buscar_lore_rag(consulta: str) -> str:
    """Busca fichas e notas de Pokémon no banco vetorial local (RAG)."""
    store = _get_vector_store()
    results = store.similarity_search(consulta, k=3)
    if not results:
        return "Nenhum documento encontrado no banco vetorial."
    return "\n---\n".join(doc.page_content for doc in results)


@tool
def consultar_pokeapi_ao_vivo(nome_ou_id: str) -> str:
    """Consulta a PokéAPI externa para obter tipos, stats base e sprite atual."""
    key = nome_ou_id.strip().lower()
    if key in _CACHE:
        data = _CACHE[key]
    else:
        try:
            resp = requests.get(f"{POKEAPI_BASE}/pokemon/{key}", timeout=8)
            if resp.status_code == 404:
                return f"Pokémon '{key}' não encontrado na PokéAPI."
            resp.raise_for_status()
            data = resp.json()
            _CACHE[key] = data
        except requests.RequestException as exc:
            return f"Falha na ferramenta externa (PokéAPI): {exc}"

    stats = {s["stat"]["name"]: s["base_stat"] for s in data["stats"]}
    payload = {
        "id": data["id"],
        "name": data["name"],
        "types": [t["type"]["name"] for t in data["types"]],
        "hp": stats.get("hp"),
        "attack": stats.get("attack"),
        "defense": stats.get("defense"),
        "speed": stats.get("speed"),
        "sprite": data["sprites"]["front_default"],
    }
    return json.dumps(payload, ensure_ascii=False)


@tool
def simular_turno_batalha(
    atacante: str,
    defensor: str,
    tipo_golpe: str,
    poder_golpe: int = 60,
    seed: int = 42,
) -> str:
    """Calcula um turno de batalha de forma determinística usando stats da PokéAPI."""
    rng = random.Random(seed)
    atk_raw = consultar_pokeapi_ao_vivo.invoke({"nome_ou_id": atacante})
    def_raw = consultar_pokeapi_ao_vivo.invoke({"nome_ou_id": defensor})

    try:
        atk = json.loads(atk_raw)
        def_ = json.loads(def_raw)
    except json.JSONDecodeError:
        return f"Não foi possível simular: {atk_raw} | {def_raw}"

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
