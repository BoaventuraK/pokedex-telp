import json
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from typing import Any
from urllib.parse import quote

import requests
from langchain_core.exceptions import OutputParserException
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_google_genai.chat_models import ChatGoogleGenerativeAIError
from pydantic import BaseModel, Field

TCGDEX_API_URL = "https://api.tcgdex.net/v2/en"
MAX_DECK_REPAIR_ATTEMPTS = 2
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


class DeckRequest(BaseModel):
    focus: str = Field(min_length=2, max_length=80)
    play_style: str = Field(default="", max_length=500)


class DeckSelection(BaseModel):
    card_id: str = Field(min_length=1, max_length=40)
    quantity: int = Field(ge=1, le=60)
    role: str = Field(min_length=1, max_length=100)


class DeckDraft(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    strategy: str = Field(min_length=1, max_length=1000)
    cards: list[DeckSelection] = Field(min_length=1)


class TCGdexApiError(RuntimeError):
    pass


class InvalidDeckError(RuntimeError):
    pass


class DeckGenerationError(RuntimeError):
    pass


@lru_cache(maxsize=1)
def _get_deck_model():
    model = ChatGoogleGenerativeAI(model="gemini-3.5-flash-lite", temperature=0)
    return model.with_structured_output(DeckDraft)


def _request_tcgdex(path: str, params: dict[str, str] | None = None) -> Any:
    try:
        response = requests.get(f"{TCGDEX_API_URL}/{path}", params=params, timeout=15)
        response.raise_for_status()
    except requests.RequestException as exc:
        raise TCGdexApiError("Could not retrieve cards from the TCGdex API.") from exc

    try:
        return response.json()
    except ValueError as exc:
        raise TCGdexApiError("The TCGdex API returned invalid JSON.") from exc


def _search_card_briefs(name: str) -> list[dict[str, Any]]:
    data = _request_tcgdex("cards", {"name": name})
    if not isinstance(data, list):
        raise TCGdexApiError("The TCGdex API returned an invalid card list.")
    return [item for item in data if isinstance(item, dict) and item.get("id")]


@lru_cache(maxsize=512)
def _get_card_details(card_id: str) -> dict[str, Any]:
    data = _request_tcgdex(f"cards/{quote(card_id, safe='')}")
    if not isinstance(data, dict) or data.get("id") != card_id:
        raise TCGdexApiError(f"The TCGdex API returned invalid data for card {card_id}.")
    return data


def _details_for_briefs(
    briefs: list[dict[str, Any]],
    limit: int,
) -> list[dict[str, Any]]:
    unique_briefs = list({brief["id"]: brief for brief in briefs}.values())[:limit]
    with ThreadPoolExecutor(max_workers=8) as executor:
        return list(executor.map(_get_card_details, (brief["id"] for brief in unique_briefs)))


def _legal_cards_by_name(
    name: str,
    *,
    limit: int,
    exact_name: bool = True,
    candidate_limit: int = 80,
) -> list[dict[str, Any]]:
    briefs = _search_card_briefs(name)
    if exact_name:
        briefs = [
            brief
            for brief in briefs
            if isinstance(brief.get("name"), str)
            and brief["name"].casefold() == name.casefold()
        ]
    details = _details_for_briefs(briefs, limit=candidate_limit)
    legal_cards = [
        card for card in details
        if (card.get("legal") or {}).get("standard") is True
    ]
    legal_cards.sort(
        key=lambda card: card.get("regulationMark") or "",
        reverse=True,
    )
    return legal_cards[:limit]


def _card_for_prompt(card: dict[str, Any]) -> dict[str, Any]:
    category = card.get("category")
    stage = card.get("stage")
    subtypes = []
    if category == "Pokemon" and stage:
        subtypes.append(stage)
    elif category == "Trainer" and card.get("trainerType"):
        subtypes.append(card["trainerType"])
    if (card.get("rarity") or "").upper().startswith("ACE SPEC"):
        subtypes.append("ACE SPEC")
    abilities = card.get("abilities") or []
    attacks = card.get("attacks") or []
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
        "effect": (card.get("effect") or "")[:360],
        "abilities": [
            {"name": ability.get("name"), "text": ability.get("effect", "")[:240]}
            for ability in abilities[:2]
        ],
        "attacks": [
            {
                "name": attack.get("name"),
                "cost": attack.get("cost", []),
                "damage": attack.get("damage"),
                "text": attack.get("effect", "")[:240],
            }
            for attack in attacks[:2]
        ],
        "set": (card.get("set") or {}).get("name"),
        "number": card.get("localId"),
    }


def _is_basic_energy(card: dict[str, Any]) -> bool:
    return (
        card.get("category") == "Energy"
        and card.get("energyType") == "Normal"
        and not card.get("effect")
    )


def generate_deck(focus: str, play_style: str) -> dict[str, Any]:
    focus = focus.strip()
    if not focus:
        raise ValueError("Enter a Pokémon or card name to build around.")

    focus_cards = _legal_cards_by_name(focus, limit=8)
    if not focus_cards:
        raise TCGdexApiError(
            "No Standard-legal cards with that exact name were found. Try a different focus."
        )

    cards_by_id = {card["id"]: card for card in focus_cards}
    parent_names = {
        card["evolveFrom"]
        for card in focus_cards
        if card.get("evolveFrom")
    }
    for _ in range(2):
        next_parents: set[str] = set()
        for parent_name in parent_names:
            for card in _legal_cards_by_name(
                parent_name,
                limit=4,
                candidate_limit=24,
            ):
                cards_by_id[card["id"]] = card
                if card.get("evolveFrom"):
                    next_parents.add(card["evolveFrom"])
        parent_names = next_parents

    for trainer_name in TRAINER_STAPLES:
        for card in _legal_cards_by_name(
            trainer_name,
            limit=1,
            candidate_limit=18,
        ):
            cards_by_id[card["id"]] = card

    energy_types = {card_type for card in focus_cards for card_type in (card.get("types") or [])}
    for energy_type in energy_types:
        for card in _legal_cards_by_name(
            f"{energy_type} Energy",
            limit=3,
            exact_name=False,
            candidate_limit=30,
        ):
            if _is_basic_energy(card):
                cards_by_id[card["id"]] = card
                break

    cards = list(cards_by_id.values())
    prompt = (
        "Build a practical Pokémon Trading Card Game deck in English. Use only the "
        "provided card pool and return the exact card IDs. The main-deck rules are "
        "exactly 60 cards total (sum every entry's quantity before responding), "
        "no more than 4 cards with the same name (across different "
        "printings too), except Basic Energy which has no copy limit, and at least "
        "one Basic Pokémon. Include at most one ACE SPEC card. Prefer a coherent "
        "evolution line, useful Trainer cards, and Energy that matches the selected "
        "attacks. The pool was filtered using TCGdex's Standard legality field. "
        "Do not invent cards or IDs. "
        "Explain the strategy briefly and assign a concise role to each selected entry.\n\n"
        f"Deck focus: {focus}\n"
        f"Player preference: {play_style.strip() or 'No extra preference'}\n\n"
        f"Available cards:\n{json.dumps([_card_for_prompt(card) for card in cards], ensure_ascii=False)}"
    )
    model = _get_deck_model()
    for attempt in range(MAX_DECK_REPAIR_ATTEMPTS + 1):
        try:
            draft = model.invoke(prompt)
        except (ChatGoogleGenerativeAIError, OutputParserException, ValueError) as exc:
            raise DeckGenerationError(
                "Gemini could not return a valid deck. Check the API key and quota, then try again."
            ) from exc

        try:
            return _validate_and_format_deck(draft, cards_by_id)
        except InvalidDeckError as exc:
            if attempt == MAX_DECK_REPAIR_ATTEMPTS:
                raise
            prompt = (
                f"{prompt}\n\nYour previous draft was invalid: {exc}\n"
                "Correct the previous draft using only the available card pool. "
                "Return a complete replacement deck, and verify that the sum of "
                "all card quantities is exactly 60 before responding. Keep every "
                "other deck-building rule valid."
            )

    raise DeckGenerationError("Gemini could not return a valid deck.")


def _validate_and_format_deck(
    draft: DeckDraft,
    cards_by_id: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    merged: dict[str, DeckSelection] = {}
    for selection in draft.cards:
        if selection.card_id not in cards_by_id:
            raise InvalidDeckError(
                f"The AI selected a card outside the verified card pool: {selection.card_id}."
            )
        existing = merged.get(selection.card_id)
        if existing:
            merged[selection.card_id] = existing.model_copy(
                update={"quantity": existing.quantity + selection.quantity}
            )
        else:
            merged[selection.card_id] = selection

    selected_cards = [
        (cards_by_id[card_id], selection)
        for card_id, selection in merged.items()
    ]
    total = sum(selection.quantity for _, selection in selected_cards)
    if total != 60:
        raise InvalidDeckError(f"The AI returned {total} cards instead of exactly 60.")

    copies_by_name: dict[str, int] = {}
    has_basic_pokemon = False
    ace_spec_count = 0
    result_cards = []
    for card, selection in selected_cards:
        category = card.get("category")
        stage = card.get("stage")
        trainer_type = card.get("trainerType")
        is_ace_spec = (card.get("rarity") or "").upper().startswith("ACE SPEC")
        subtypes = [value for value in (stage, trainer_type) if value]
        if category == "Pokemon" and stage == "Basic":
            has_basic_pokemon = True
        if is_ace_spec:
            ace_spec_count += selection.quantity
            if ace_spec_count > 1:
                raise InvalidDeckError("A deck can contain at most one ACE SPEC card.")
        if not _is_basic_energy(card):
            name = card.get("name", "").casefold()
            copies_by_name[name] = copies_by_name.get(name, 0) + selection.quantity
            if copies_by_name[name] > 4:
                raise InvalidDeckError(
                    f"The AI selected more than four copies of {card.get('name')}."
                )

        if is_ace_spec:
            subtypes.append("ACE SPEC")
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
                "url": f"{TCGDEX_API_URL}/cards/{quote(card['id'], safe='')}",
                "basic_energy": _is_basic_energy(card),
            }
        )

    if not has_basic_pokemon:
        raise InvalidDeckError("The AI deck does not contain a Basic Pokémon.")

    return {
        "name": draft.name,
        "strategy": draft.strategy,
        "format": "Standard",
        "total_cards": total,
        "cards": result_cards,
        "disclaimer": (
            "Card legality and availability can change. Check the current tournament "
            "rules and test the list before playing."
        ),
    }
