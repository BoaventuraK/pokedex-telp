from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import lru_cache
from typing import Any
from urllib.parse import quote

import requests
from langchain_core.exceptions import OutputParserException
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_google_genai.chat_models import ChatGoogleGenerativeAIError
from pydantic import BaseModel, Field

from tools import get_pokemon_options

TCGDEX_API_URL = "https://api.tcgdex.net/v2/en"
POKEAPI_URL = "https://pokeapi.co/api/v2"
MAX_DECK_REPAIR_ATTEMPTS = 2
RECENT_SET_LOOKBACK = 16
RECENT_SET_COUNT = 5
SUPPORT_CARD_INDEX_STEP = 10
SUPPORT_CARD_SCAN_LIMIT = 80
MAX_SUPPORT_SPECIES = 24
MIN_SUPPORTING_POKEMON_SPECIES = 2

TRAINER_STAPLES = (
    "Ultra Ball",
    "Nest Ball",
    "Buddy-Buddy Poffin",
    "Rare Candy",
    "Professor's Research",
    "Iono",
    "Boss's Orders",
    "Arven",
    "Switch",
    "Super Rod",
    "Night Stretcher",
)
SUPPORT_ENGINE_KEYWORDS = (
    "draw",
    "search your deck",
    "attach",
    "energy from your discard",
    "switch",
    "gust",
    "bench",
)
CARD_VARIANT_SUFFIXES = {"ex", "gx", "v", "vmax", "vstar"}
REGIONAL_FORM_PREFIXES = {"alolan", "galarian", "hisuian", "paldean"}
POKEMON_EVOLUTION_REQUEST = re.compile(r"\bevolutions?\b|\bevolution line\b", re.IGNORECASE)

POKEMON_TO_TCG_TYPE = {
    "bug": "Grass",
    "dark": "Darkness",
    "dragon": "Dragon",
    "electric": "Lightning",
    "fairy": "Psychic",
    "fighting": "Fighting",
    "fire": "Fire",
    "flying": "Colorless",
    "ghost": "Psychic",
    "grass": "Grass",
    "ground": "Fighting",
    "ice": "Water",
    "normal": "Colorless",
    "poison": "Darkness",
    "psychic": "Psychic",
    "rock": "Fighting",
    "steel": "Metal",
    "water": "Water",
}
TCG_TYPES = {
    "Colorless",
    "Darkness",
    "Dragon",
    "Fighting",
    "Fire",
    "Grass",
    "Lightning",
    "Metal",
    "Psychic",
    "Water",
}
BASIC_ENERGY_TYPES = {
    "Grass",
    "Fire",
    "Water",
    "Lightning",
    "Psychic",
    "Fighting",
    "Darkness",
    "Metal",
}
TYPE_ALIASES = {
    **POKEMON_TO_TCG_TYPE,
    **{tcg_type.casefold(): tcg_type for tcg_type in TCG_TYPES},
    "dark": "Darkness",
    "electric": "Lightning",
    "normal": "Colorless",
    "steel": "Metal",
}
MONOTYPE_ALIASES_PATTERN = "|".join(
    re.escape(alias)
    for alias in sorted(TYPE_ALIASES, key=len, reverse=True)
)
MONOTYPE_REQUEST = re.compile(
    rf"\b(?:100\s*(?:%|percent|per\s+cent)|all(?:\s+the)?(?:\s+pokemon)?|"
    rf"mono(?:type)?)\s+(?P<type>{MONOTYPE_ALIASES_PATTERN})"
    rf"(?:[-\s]?type)?\b|\b(?P<type_after>{MONOTYPE_ALIASES_PATTERN})"
    rf"\s+mono(?:type)?\b",
    re.IGNORECASE,
)


class DeckRequest(BaseModel):
    """Valida o nome do foco e as preferências recebidas para gerar um deck."""

    focus: str = Field(min_length=2, max_length=80)
    play_style: str = Field(default="", max_length=500)


class DeckSelection(BaseModel):
    """Representa a quantidade e a função de uma carta selecionada para o deck."""

    card_id: str = Field(min_length=1, max_length=40)
    quantity: int = Field(ge=1, le=60)
    role: str = Field(min_length=1, max_length=100)


class DeckDraft(BaseModel):
    """Define o formato estruturado esperado para a resposta do modelo de IA."""

    name: str = Field(min_length=1, max_length=100)
    strategy: str = Field(min_length=1, max_length=1000)
    cards: list[DeckSelection] = Field(min_length=1)


class TCGdexApiError(RuntimeError):
    """Indica falhas ao consultar ou interpretar respostas da API TCGdex."""

    pass


class InvalidDeckError(RuntimeError):
    """Indica que um deck gerado não atende às regras de validação."""

    pass


class DeckGenerationError(RuntimeError):
    """Indica uma falha que impediu a geração completa do deck."""

    pass


@dataclass
class CardPool:
    """Agrupa as cartas disponíveis e as regras usadas na validação do deck."""

    cards_by_id: dict[str, dict[str, Any]]
    focus_ids: set[str] | None
    focus_family_names: set[str]
    evolution_names: tuple[str, ...]
    evolution_stage_ids: list[set[str]]
    themed_types: tuple[str, ...]
    wants_evolution_line: bool
    monotype: str | None
    allowed_pokemon_names: set[str]


def _normalize_slug(name: str) -> str:
    """Converte um nome em slug simples para consultas às APIs."""
    return re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")


def _pokemon_card_species(name: str, allowed_names: set[str]) -> str | None:
    """Retorna a espécie do Pokédex do projeto que corresponde ao nome da carta."""
    normalized_name = name.casefold().replace("'", "").replace("♀", " f").replace("♂", " m")
    name_tokens = re.findall(r"[a-z0-9]+", normalized_name)
    if name_tokens and name_tokens[0] in REGIONAL_FORM_PREFIXES:
        name_tokens = name_tokens[1:]

    for species in sorted(allowed_names, key=len, reverse=True):
        normalized_species = species.replace("-", " ")
        species_tokens = re.findall(r"[a-z0-9]+", normalized_species)
        if name_tokens[: len(species_tokens)] == species_tokens:
            return species
    return None


def _project_pokemon_names() -> set[str]:
    """Obtém as espécies da Pokédex do projeto e traduz falhas de rede."""
    try:
        return {option["name"].casefold() for option in get_pokemon_options()}
    except requests.RequestException as exc:
        raise DeckGenerationError("Could not retrieve the project Pokémon list.") from exc


@lru_cache(maxsize=256)
def _pokemon_tcg_types(name: str) -> tuple[str, tuple[str, ...]]:
    """Consulta a PokéAPI e converte os tipos do Pokémon para os tipos do TCG."""
    slug = _normalize_slug(name)
    try:
        response = requests.get(f"{POKEAPI_URL}/pokemon/{quote(slug, safe='')}", timeout=8)
        response.raise_for_status()
        data = response.json()
    except requests.HTTPError as exc:
        if exc.response is not None and exc.response.status_code == 404:
            raise ValueError(f"Pokémon '{name}' was not found.") from exc
        raise DeckGenerationError("Could not verify the Pokémon type with PokéAPI.") from exc
    except (requests.RequestException, ValueError) as exc:
        raise DeckGenerationError("Could not verify the Pokémon type with PokéAPI.") from exc

    if not isinstance(data, dict) or not isinstance(data.get("types"), list):
        raise DeckGenerationError("PokéAPI returned invalid data for the Pokémon.")

    types = {
        POKEMON_TO_TCG_TYPE[item["type"]["name"]]
        for item in data["types"]
        if isinstance(item, dict)
        and isinstance(item.get("type"), dict)
        and item["type"].get("name") in POKEMON_TO_TCG_TYPE
    }
    if not types:
        raise DeckGenerationError("PokéAPI did not return a usable Pokémon type.")

    canonical_name = str(data.get("name") or name).replace("-", " ").title()
    return canonical_name, tuple(sorted(types))


@lru_cache(maxsize=256)
def _pokemon_evolution_chain(name: str) -> tuple[str, ...]:
    """Retorna o caminho evolutivo do estágio básico até o ramo do Pokémon pedido."""
    slug = _normalize_slug(name)
    try:
        species_res = requests.get(
            f"{POKEAPI_URL}/pokemon-species/{quote(slug, safe='')}", timeout=8
        )
        species_res.raise_for_status()
        species = species_res.json()
        chain_res = requests.get(species["evolution_chain"]["url"], timeout=8)
        chain_res.raise_for_status()
        chain = chain_res.json()["chain"]
    except requests.RequestException as exc:
        if (
            isinstance(exc, requests.HTTPError)
            and exc.response is not None
            and exc.response.status_code == 404
        ):
            raise ValueError(f"Pokémon '{name}' was not found.") from exc
        raise DeckGenerationError("Could not retrieve the Pokémon evolution line.") from exc
    except (KeyError, TypeError, ValueError) as exc:
        raise DeckGenerationError("PokéAPI returned invalid evolution data.") from exc

    def find_chain(node: dict[str, Any], target: str) -> dict[str, Any] | None:
        """Localiza o nó correspondente à espécie dentro da cadeia evolutiva."""
        if node.get("species", {}).get("name") == target:
            return node
        for child in node.get("evolves_to", []):
            found = find_chain(child, target)
            if found:
                return found
        return None

    def first_branch(node: dict[str, Any]) -> list[str]:
        """Segue o primeiro ramo evolutivo a partir do nó informado."""
        names = [node["species"]["name"]]
        evolves_to = node.get("evolves_to", [])
        if evolves_to:
            names.extend(first_branch(evolves_to[0]))
        return names

    def path_to_focus(node: dict[str, Any], target: str) -> list[str] | None:
        """Monta o caminho desde a raiz da cadeia até a espécie solicitada."""
        current = node["species"]["name"]
        if current == target:
            return [current]
        for child in node.get("evolves_to", []):
            path = path_to_focus(child, target)
            if path:
                return [current, *path]
        return None

    target = species.get("name")
    focus_path = path_to_focus(chain, target)
    focus_node = find_chain(chain, target) if focus_path else None
    if not focus_path or focus_node is None:
        raise DeckGenerationError("PokéAPI did not include the Pokémon in its evolution chain.")
    return tuple([*focus_path[:-1], *first_branch(focus_node)])


@lru_cache(maxsize=1)
def _get_deck_model():
    """Cria e reutiliza o modelo Gemini configurado para retornar um DeckDraft."""
    model = ChatGoogleGenerativeAI(model="gemini-3.5-flash-lite", temperature=0)
    return model.with_structured_output(DeckDraft)


def _request_tcgdex(path: str, params: dict[str, str] | None = None) -> Any:
    """Faz uma requisição à TCGdex e converte falhas de rede ou JSON em erro próprio."""
    try:
        response = requests.get(f"{TCGDEX_API_URL}/{path}", params=params, timeout=15)
        response.raise_for_status()
        return response.json()
    except requests.RequestException as exc:
        raise TCGdexApiError("Could not retrieve cards from the TCGdex API.") from exc
    except ValueError as exc:
        raise TCGdexApiError("The TCGdex API returned invalid JSON.") from exc


def _search_card_briefs(name: str) -> list[dict[str, Any]]:
    """Busca na TCGdex resumos de cartas que correspondem ao nome informado."""
    data = _request_tcgdex("cards", {"name": name})
    if not isinstance(data, list):
        raise TCGdexApiError("The TCGdex API returned an invalid card list.")
    return [item for item in data if isinstance(item, dict) and item.get("id")]


@lru_cache(maxsize=512)
def _get_card_details(card_id: str) -> dict[str, Any]:
    """Obtém os dados completos de uma carta pelo ID e valida a resposta recebida."""
    data = _request_tcgdex(f"cards/{quote(card_id, safe='')}")
    if not isinstance(data, dict) or data.get("id") != card_id:
        raise TCGdexApiError(f"The TCGdex API returned invalid data for card {card_id}.")
    return data


@lru_cache(maxsize=32)
def _get_set_details(set_id: str) -> dict[str, Any]:
    """Obtém os dados completos de uma coleção pelo ID e valida a resposta recebida."""
    data = _request_tcgdex(f"sets/{quote(set_id, safe='')}")
    if not isinstance(data, dict) or data.get("id") != set_id:
        raise TCGdexApiError(f"The TCGdex API returned invalid data for set {set_id}.")
    return data


def _details_for_briefs(briefs: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """Busca detalhes para IDs únicos em paralelo, respeitando o limite solicitado."""
    unique_briefs = list({brief["id"]: brief for brief in briefs}.values())[:limit]
    with ThreadPoolExecutor(max_workers=8) as executor:
        return list(executor.map(_get_card_details, (brief["id"] for brief in unique_briefs)))


@lru_cache(maxsize=1)
def _recent_basic_pokemon_cards() -> tuple[dict[str, Any], ...]:
    """Seleciona Pokémon Básicos legais no Standard de coleções físicas recentes."""
    set_briefs = _request_tcgdex("sets")
    if not isinstance(set_briefs, list):
        raise TCGdexApiError("The TCGdex API returned an invalid set list.")

    recent_briefs = [
        item for item in set_briefs[-RECENT_SET_LOOKBACK:] if isinstance(item, dict) and item.get("id")
    ]
    with ThreadPoolExecutor(max_workers=8) as executor:
        recent_sets = list(executor.map(_get_set_details, (b["id"] for b in reversed(recent_briefs))))

    physical_expansions = []
    for card_set in recent_sets:
        series_id = (card_set.get("serie") or {}).get("id")
        official_count = (card_set.get("cardCount") or {}).get("official", 0)
        if series_id != "tcgp" and official_count >= 80 and card_set.get("cards"):
            physical_expansions.append(card_set)
        if len(physical_expansions) == RECENT_SET_COUNT:
            break

    briefs = [
        card
        for card_set in physical_expansions
        for card in card_set["cards"][:SUPPORT_CARD_SCAN_LIMIT:SUPPORT_CARD_INDEX_STEP]
        if isinstance(card, dict) and card.get("id")
    ]
    details = _details_for_briefs(briefs, limit=len(briefs))

    basics: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    for card in details:
        name = (card.get("name") or "").casefold()
        if (
            card.get("category") == "Pokemon"
            and card.get("stage") == "Basic"
            and (card.get("legal") or {}).get("standard") is True
            and name
            and name not in seen_names
        ):
            basics.append(card)
            seen_names.add(name)

    basics.sort(key=_support_utility_score, reverse=True)
    return tuple(basics)


def _support_utility_score(card: dict[str, Any]) -> int:
    """Estima a utilidade de suporte de uma carta por habilidades e efeitos relevantes."""
    text_parts = [card.get("effect") or ""]
    for ab in card.get("abilities") or []:
        text_parts.append(ab.get("effect") or "")
    for atk in card.get("attacks") or []:
        text_parts.append(atk.get("effect") or "")
    text = " ".join(text_parts).casefold()
    score = sum(1 for kw in SUPPORT_ENGINE_KEYWORDS if kw in text)
    if card.get("abilities"):
        score += 2
    return score


def _legal_cards_by_name(
    name: str,
    *,
    limit: int,
    exact_name: bool = True,
    contains_name: bool = False,
    candidate_limit: int = 80,
) -> list[dict[str, Any]]:
    """Busca cartas legais no Standard, com filtragem exata ou por tokens do nome."""
    briefs = _search_card_briefs(name)
    if exact_name:
        briefs = [
            b for b in briefs if isinstance(b.get("name"), str) and b["name"].casefold() == name.casefold()
        ]
    elif contains_name:
        tokens = set(re.findall(r"[a-z0-9]+", name.casefold()))
        briefs = (
            [
                b
                for b in briefs
                if isinstance(b.get("name"), str)
                and tokens.issubset(re.findall(r"[a-z0-9]+", b["name"].casefold()))
            ]
            if tokens
            else []
        )
    details = _details_for_briefs(briefs, limit=candidate_limit)
    legal = [c for c in details if (c.get("legal") or {}).get("standard") is True]
    legal.sort(key=lambda c: c.get("regulationMark") or "", reverse=True)
    return legal[:limit]


def _legal_cards_for_evolution_stage(
    pokemon_name: str,
    previous_stage: str | None,
) -> list[dict[str, Any]]:
    """Retorna cartas legais que representam o estágio e a relação evolutiva pedidos."""
    cards = _legal_cards_by_name(pokemon_name, limit=120, candidate_limit=120)
    if not cards:
        cards = _legal_cards_by_name(
            pokemon_name, limit=120, exact_name=False, contains_name=True, candidate_limit=120
        )
    stage_cards = [
        c
        for c in cards
        if c.get("category") == "Pokemon"
        and (
            previous_stage is None
            or (c.get("evolveFrom") or "").casefold() == previous_stage.casefold()
        )
    ]
    by_name: dict[str, dict[str, Any]] = {}
    for card in stage_cards:
        by_name.setdefault((card.get("name") or "").casefold(), card)
    return list(by_name.values())


def _is_basic_energy(card: dict[str, Any]) -> bool:
    """Verifica se uma carta é Energia Básica, sem efeito, na resposta da TCGdex."""
    return (
        card.get("category") == "Energy"
        and card.get("energyType") == "Normal"
        and not card.get("effect")
    )


def _card_for_prompt(card: dict[str, Any]) -> dict[str, Any]:
    """Reduz os dados da carta aos campos úteis para o prompt enviado à IA."""
    category = card.get("category")
    stage = card.get("stage")
    subtypes: list[str] = []
    if category == "Pokemon" and stage:
        subtypes.append(stage)
    elif category == "Trainer" and card.get("trainerType"):
        subtypes.append(card["trainerType"])
    if (card.get("rarity") or "").upper().startswith("ACE SPEC"):
        subtypes.append("ACE SPEC")

    return {
        "id": card.get("id"),
        "name": card.get("name"),
        "supertype": {"Pokemon": "Pokémon"}.get(category, category),
        "subtypes": subtypes,
        "types": card.get("types", []),
        "hp": card.get("hp"),
        "evolve_from": card.get("evolveFrom"),
        "regulation_mark": card.get("regulationMark"),
        "basic_energy": _is_basic_energy(card),
        "effect": (card.get("effect") or "")[:320],
        "abilities": [
            {"name": a.get("name"), "text": (a.get("effect") or "")[:200]}
            for a in (card.get("abilities") or [])[:2]
        ],
        "attacks": [
            {
                "name": atk.get("name"),
                "cost": atk.get("cost", []),
                "damage": atk.get("damage"),
                "text": (atk.get("effect") or "")[:200],
            }
            for atk in (card.get("attacks") or [])[:2]
        ],
    }


def _resolve_focus_cards(focus: str) -> tuple[str, list[dict[str, Any]], tuple[str, ...]]:
    """Encontra cartas legais do foco ou, se não houver, resolve seu tipo na PokéAPI."""
    focus_cards = _legal_cards_by_name(focus, limit=8)
    if focus_cards:
        return focus, focus_cards, ()

    base_name = " ".join(
        t for t in re.findall(r"[a-z0-9]+", focus.casefold()) if t not in CARD_VARIANT_SUFFIXES
    )
    search_terms = [focus] + ([base_name] if base_name and base_name != focus.casefold() else [])
    for term in search_terms:
        matches = [
            c
            for c in _legal_cards_by_name(
                term, limit=16, exact_name=False, contains_name=True, candidate_limit=120
            )
            if c.get("category") == "Pokemon"
        ]
        if matches:
            return focus, matches, ()

    canonical_focus, themed_types = _pokemon_tcg_types(focus)
    return canonical_focus, [], themed_types


def _build_card_pool(
    focus: str,
    *,
    wants_evolution_line: bool,
    monotype: str | None,
) -> tuple[str, CardPool]:
    """Monta o conjunto de cartas legais para foco, evolução, suporte, Trainers e Energia."""
    allowed_pokemon_names = _project_pokemon_names()
    focus, focus_cards, themed_types = _resolve_focus_cards(focus)
    pokemon_focus_cards = [
        card for card in focus_cards if card.get("category") == "Pokemon"
    ]
    in_scope_focus_cards = [
        card
        for card in pokemon_focus_cards
        if _pokemon_card_species(card.get("name") or "", allowed_pokemon_names)
    ]
    if pokemon_focus_cards and not in_scope_focus_cards:
        raise ValueError("Only Pokémon from the original 151 in the Pokédex are supported.")
    if themed_types and not _pokemon_card_species(focus, allowed_pokemon_names):
        raise ValueError("Only Pokémon from the original 151 in the Pokédex are supported.")
    if pokemon_focus_cards:
        focus_cards = [
            card
            for card in focus_cards
            if card.get("category") != "Pokemon"
            or _pokemon_card_species(card.get("name") or "", allowed_pokemon_names)
        ]

    cards_by_id: dict[str, dict[str, Any]] = {}
    focus_family_names: set[str] = set()
    evolution_stage_ids: list[set[str]] = []
    evolution_focus_ids: set[str] | None = None
    evolution_names: tuple[str, ...] = ()

    if wants_evolution_line:
        evolution_names = _pokemon_evolution_chain(focus)
        previous_stage: str | None = None
        for pokemon_name in evolution_names:
            stage_cards = [
                card
                for card in _legal_cards_for_evolution_stage(pokemon_name, previous_stage)
                if _pokemon_card_species(card.get("name") or "", allowed_pokemon_names)
            ]
            stage_ids = {c["id"] for c in stage_cards}
            if stage_ids:
                cards_by_id.update({c["id"]: c for c in stage_cards})
                focus_family_names.update((c.get("name") or "").casefold() for c in stage_cards)
                evolution_stage_ids.append(stage_ids)
                if pokemon_name.casefold() == focus.casefold():
                    evolution_focus_ids = stage_ids
            previous_stage = pokemon_name
    else:
        cards_by_id.update({c["id"]: c for c in focus_cards})
        focus_family_names.update((c.get("name") or "").casefold() for c in focus_cards)
        parent_names = {c["evolveFrom"] for c in focus_cards if c.get("evolveFrom")}
        for _ in range(2):
            next_parents: set[str] = set()
            for parent_name in parent_names:
                for card in _legal_cards_by_name(parent_name, limit=4, candidate_limit=24):
                    if card.get("category") == "Pokemon" and not _pokemon_card_species(
                        card.get("name") or "", allowed_pokemon_names
                    ):
                        continue
                    cards_by_id[card["id"]] = card
                    focus_family_names.add((card.get("name") or "").casefold())
                    if card.get("evolveFrom"):
                        next_parents.add(card["evolveFrom"])
            parent_names = next_parents

    # Suporte competitivo/recente
    supporting_cards = [
        card
        for card in _recent_basic_pokemon_cards()
        if _pokemon_card_species(card.get("name") or "", allowed_pokemon_names)
    ]
    if monotype:
        supporting_cards = [
            c for c in supporting_cards if c.get("types") == [monotype]
        ]
    elif themed_types:
        supporting_cards.sort(key=lambda c: not bool(set(c.get("types") or []) & set(themed_types)))

    added_support: set[str] = set()
    for card in supporting_cards:
        name = (card.get("name") or "").casefold()
        if not name or name in focus_family_names or name in added_support:
            continue
        cards_by_id[card["id"]] = card
        added_support.add(name)
        if len(added_support) >= MAX_SUPPORT_SPECIES:
            break

    # Trainers essenciais
    for trainer_name in TRAINER_STAPLES:
        for card in _legal_cards_by_name(trainer_name, limit=1, candidate_limit=18):
            cards_by_id[card["id"]] = card

    # Energias básicas compatíveis com o foco (evita poluir com energias irrelevantes)
    core_cards = [c for c in cards_by_id.values() if c.get("category") == "Pokemon"]
    if monotype in BASIC_ENERGY_TYPES:
        energy_types = {monotype}
    elif monotype:
        energy_types = BASIC_ENERGY_TYPES
    else:
        focus_types = {
            t
            for c in core_cards
            if (c.get("name") or "").casefold() in focus_family_names
            for t in (c.get("types") or [])
        }
        energy_types = focus_types or {t for c in core_cards for t in (c.get("types") or [])}

    for energy_type in sorted(energy_types):
        for card in _legal_cards_by_name(
            f"{energy_type} Energy", limit=3, exact_name=False, candidate_limit=30
        ):
            if _is_basic_energy(card):
                cards_by_id[card["id"]] = card
                break

    effective_focus_ids = (
        evolution_focus_ids
        if evolution_focus_ids
        else ({c["id"] for c in focus_cards} or None)
    )
    return focus, CardPool(
        cards_by_id=cards_by_id,
        focus_ids=effective_focus_ids,
        focus_family_names=focus_family_names,
        evolution_names=evolution_names,
        evolution_stage_ids=evolution_stage_ids,
        themed_types=themed_types,
        wants_evolution_line=wants_evolution_line,
        monotype=monotype,
        allowed_pokemon_names=allowed_pokemon_names,
    )


def _build_deck_prompt(focus: str, play_style: str, pool: CardPool) -> str:
    """Constrói as instruções e serializa o conjunto de cartas para o modelo de IA."""
    family_display = sorted(
        {
            c["name"]
            for c in pool.cards_by_id.values()
            if (c.get("name") or "").casefold() in pool.focus_family_names
        },
        key=str.casefold,
    )
    focus_context = (
        f"No Standard-legal card for this Pokémon was found. Build a "
        f"{' / '.join(pool.themed_types)}-type deck inspired by it using only the "
        "provided legal cards; do not claim the focus Pokémon is included.\n"
        if pool.themed_types
        else ""
    )
    evolution_rule = (
        "- Include at least 1 card from EVERY available stage in the evolution line: "
        f"{', '.join(pool.evolution_names)}. Prefer thick lines (e.g. 4-3-2 or 4-3-3) "
        "respecting the 4-copy limit across all printings.\n"
        if pool.wants_evolution_line and pool.evolution_stage_ids
        else ""
    )
    monotype_rule = (
        f"- STRICT {pool.monotype.upper()} MONOTYPE: every Pokémon must have exactly "
        f"types == ['{pool.monotype}']. Build the Energy line to satisfy the selected "
        "Pokémon's actual attack costs; matching Basic Energy is available when it exists.\n"
        if pool.monotype
        else ""
    )
    serialized_cards = json.dumps(
        [_card_for_prompt(c) for c in pool.cards_by_id.values()],
        ensure_ascii=False,
    )

    return (
        "You are an expert competitive Pokémon TCG (Standard format) deck builder. "
        "Build the most consistent, synergistic 60-card deck in English using ONLY "
        "the provided card pool.\n\n"
        "### HARD RULES\n"
        "- Use ONLY exact `card_id` values from Available cards. Never invent IDs.\n"
        "- Total quantity across all entries MUST equal EXACTLY 60.\n"
        "- At most 4 copies of any card name across all printings, EXCEPT Basic Energy.\n"
        "- Pokémon cards must represent species from the original 151 in the project Pokédex.\n"
        "- At least 1 Basic Pokémon and at least 2 distinct supporting Pokémon species "
        "outside the focus evolution line.\n"
        "- At most 1 ACE SPEC card total.\n"
        "- Center the list around the requested focus.\n"
        f"{evolution_rule}"
        f"{monotype_rule}\n"
        "### COMPETITIVE RATIOS\n"
        "- Pokémon (14–20): thick evolution lines; avoid 1-1 filler; every support must "
        "have a clear engine, acceleration, gust, or pivot role.\n"
        "- Trainers (28–36): prioritize ball search, draw/reset Supporters (Iono, "
        "Professor's Research, Arven), Boss's Orders, Switch, and recovery. Only include "
        "Rare Candy if playing a Stage 2.\n"
        "- Energy (8–14): match attack costs strictly; avoid off-type Energy.\n\n"
        "### OUTPUT\n"
        "- Concise, competitive `name`.\n"
        "- `strategy`: turn 1–2 setup, main attack loop, and support/Trainer synergy.\n"
        "- `role`: concise concrete function per entry.\n\n"
        f"Focus: {focus}\n"
        f"{focus_context}"
        f"Focus evolution line names: {', '.join(family_display)}\n"
        f"Preference: {play_style or 'Maximize competitive consistency'}\n\n"
        f"Available cards:\n{serialized_cards}"
    )


def generate_deck(focus: str, play_style: str) -> dict[str, Any]:
    """Gera, corrige e valida um deck Standard de 60 cartas para o foco solicitado."""
    focus = focus.strip()
    play_style = play_style.strip()
    if not focus:
        raise ValueError("Enter a Pokémon or card name to build around.")

    wants_evolution_line = bool(POKEMON_EVOLUTION_REQUEST.search(play_style))
    monotype_match = MONOTYPE_REQUEST.search(play_style)
    monotype_alias = (
        (monotype_match.group("type") or monotype_match.group("type_after")).casefold()
        if monotype_match
        else None
    )
    monotype = TYPE_ALIASES.get(monotype_alias) if monotype_alias else None

    resolved_focus, pool = _build_card_pool(
        focus,
        wants_evolution_line=wants_evolution_line,
        monotype=monotype,
    )
    base_prompt = _build_deck_prompt(resolved_focus, play_style, pool)
    prompt = base_prompt
    model = _get_deck_model()

    for attempt in range(MAX_DECK_REPAIR_ATTEMPTS + 1):
        try:
            draft = model.invoke(prompt)
        except (ChatGoogleGenerativeAIError, OutputParserException, ValueError) as exc:
            raise DeckGenerationError(
                "Gemini could not return a valid deck. Check the API key and quota, then try again."
            ) from exc

        try:
            return _validate_and_format_deck(draft, pool)
        except InvalidDeckError as exc:
            if attempt == MAX_DECK_REPAIR_ATTEMPTS:
                raise
            prompt = (
                f"{base_prompt}\n\n"
                f"### REPAIR REQUIRED (attempt {attempt + 1}/{MAX_DECK_REPAIR_ATTEMPTS})\n"
                f"Previous draft failed validation: {exc}\n"
                "Return a complete replacement 60-card deck fixing every violation."
            )

    raise DeckGenerationError("Gemini could not return a valid deck.")


def _trim_excess_card_counts(
    selections: dict[str, DeckSelection],
    cards_by_id: dict[str, dict[str, Any]],
    excess: int,
) -> None:
    """Reduz cartas excedentes, priorizando Energia e Trainers sem cortar Pokémon."""
    for category, minimum_remaining in (
        ("Energy", 8),
        ("Trainer", 28),
        ("Energy", 0),
        ("Trainer", 0),
    ):
        category_ids = sorted(
            (
                card_id
                for card_id in selections
                if cards_by_id[card_id].get("category") == category
            ),
            key=lambda card_id: selections[card_id].quantity,
            reverse=True,
        )
        category_total = sum(selections[card_id].quantity for card_id in category_ids)
        removable = min(excess, max(0, category_total - minimum_remaining))
        for card_id in category_ids:
            if removable == 0:
                break
            selection = selections[card_id]
            reduction = min(removable, selection.quantity)
            remaining = selection.quantity - reduction
            removable -= reduction
            excess -= reduction
            if remaining:
                selections[card_id] = selection.model_copy(
                    update={"quantity": remaining}
                )
            else:
                del selections[card_id]
        if excess == 0:
            return


def _validate_and_format_deck(draft: DeckDraft, pool: CardPool) -> dict[str, Any]:
    """Aplica as regras do deck e formata as cartas para a resposta da API."""
    cards_by_id = pool.cards_by_id
    merged: dict[str, DeckSelection] = {}
    for selection in draft.cards:
        if selection.card_id not in cards_by_id:
            raise InvalidDeckError(f"Unknown card_id outside pool: {selection.card_id}.")
        existing = merged.get(selection.card_id)
        merged[selection.card_id] = (
            existing.model_copy(update={"quantity": existing.quantity + selection.quantity})
            if existing
            else selection
        )

    total = sum(selection.quantity for selection in merged.values())
    if total > 60:
        _trim_excess_card_counts(merged, cards_by_id, total - 60)

    selected = [(cards_by_id[cid], sel) for cid, sel in merged.items()]
    total = sum(sel.quantity for _, sel in selected)
    if total != 60:
        raise InvalidDeckError(f"Expected 60 cards, got {total}.")
    out_of_scope_pokemon = [
        card.get("name", "Unknown")
        for card, _ in selected
        if card.get("category") == "Pokemon"
        and not _pokemon_card_species(
            card.get("name") or "",
            pool.allowed_pokemon_names,
        )
    ]
    if out_of_scope_pokemon:
        raise InvalidDeckError(
            "Pokémon outside the original 151 in the project Pokédex are not allowed: "
            f"{', '.join(out_of_scope_pokemon)}."
        )

    copies_by_name: dict[str, int] = {}
    has_basic_pokemon = False
    ace_spec_count = 0
    result_cards: list[dict[str, Any]] = []

    for card, selection in selected:
        category = card.get("category")
        stage = card.get("stage")
        trainer_type = card.get("trainerType")
        is_ace_spec = (card.get("rarity") or "").upper().startswith("ACE SPEC")
        subtypes = [v for v in (stage, trainer_type) if v]

        if category == "Pokemon" and stage == "Basic":
            has_basic_pokemon = True
        if is_ace_spec:
            ace_spec_count += selection.quantity
            if ace_spec_count > 1:
                raise InvalidDeckError("At most one ACE SPEC card is allowed.")
            subtypes.append("ACE SPEC")

        if not _is_basic_energy(card):
            name_key = (card.get("name") or "").casefold()
            copies_by_name[name_key] = copies_by_name.get(name_key, 0) + selection.quantity
            if copies_by_name[name_key] > 4:
                raise InvalidDeckError(f"More than 4 copies of {card.get('name')}.")

        image = card.get("image")
        result_cards.append(
            {
                "id": card["id"],
                "name": card["name"],
                "supertype": {"Pokemon": "Pokémon"}.get(category, category or "Unknown"),
                "subtypes": subtypes,
                "types": card.get("types") or [],
                "quantity": selection.quantity,
                "role": selection.role,
                "set_name": (card.get("set") or {}).get("name", "Unknown set"),
                "number": card.get("localId", ""),
                "image": f"{image}/low.webp" if image else None,
                "image_large": f"{image}/high.webp" if image else None,
                "url": f"{TCGDEX_API_URL}/cards/{quote(card['id'], safe='')}",
                "basic_energy": _is_basic_energy(card),
                "hp": card.get("hp"),
                "evolve_from": card.get("evolveFrom"),
                "effect": card.get("effect"),
                "abilities": [
                    {"name": a.get("name", "Ability"), "effect": a.get("effect", "")}
                    for a in (card.get("abilities") or [])
                ],
                "attacks": [
                    {
                        "name": atk.get("name", "Attack"),
                        "cost": atk.get("cost") or [],
                        "damage": atk.get("damage"),
                        "effect": atk.get("effect") or "",
                    }
                    for atk in (card.get("attacks") or [])
                ],
                "retreat": card.get("retreat"),
                "weaknesses": card.get("weaknesses") or [],
                "resistances": card.get("resistances") or [],
                "rarity": card.get("rarity"),
            }
        )

    if not has_basic_pokemon:
        raise InvalidDeckError("Deck must contain at least one Basic Pokémon.")
    if pool.focus_ids and not set(merged).intersection(pool.focus_ids):
        raise InvalidDeckError("Deck must include the requested focus Pokémon.")

    for stage_ids in pool.evolution_stage_ids:
        if not set(merged).intersection(stage_ids):
            names = sorted({cards_by_id[cid].get("name", "stage") for cid in stage_ids})
            raise InvalidDeckError(f"Missing evolution stage: {', '.join(names)}.")

    if pool.monotype:
        bad_pokemon = [
            c.get("name", "Unknown")
            for c, _ in selected
            if c.get("category") == "Pokemon"
            and c.get("types") != [pool.monotype]
        ]
        if bad_pokemon:
            raise InvalidDeckError(
                f"Non-{pool.monotype} Pokémon found: {', '.join(bad_pokemon)}."
            )

    supporting_species = {
        (c.get("name") or "").casefold()
        for c, _ in selected
        if c.get("category") == "Pokemon"
        and (c.get("name") or "").casefold() not in pool.focus_family_names
    }
    if len(supporting_species) < MIN_SUPPORTING_POKEMON_SPECIES:
        raise InvalidDeckError(
            "Include at least two distinct supporting Pokémon species outside the focus line."
        )

    focus_notice = (
        f"No Standard-legal card for {draft.name} was found in TCGdex; "
        f"this is a {' / '.join(pool.themed_types)}-type deck inspired by it."
        if pool.themed_types
        else None
    )

    return {
        "name": draft.name,
        "strategy": draft.strategy,
        "format": "Standard",
        "total_cards": total,
        "cards": result_cards,
        "focus_notice": focus_notice,
        "disclaimer": (
            "Card legality and availability can change. Check the current tournament "
            "rules and test the list before playing."
        ),
    }