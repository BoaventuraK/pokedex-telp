import unittest
from unittest.mock import patch

import tcg_deck
from tcg_deck import CardPool, DeckDraft, DeckSelection, InvalidDeckError


def pokemon_card(card_id: str, name: str) -> dict:
    return {
        "id": card_id,
        "name": name,
        "category": "Pokemon",
        "stage": "Basic",
        "evolveFrom": None,
        "types": ["Lightning"],
    }


class DeckPokemonScopeTests(unittest.TestCase):
    def test_matches_card_variants_but_rejects_other_species(self):
        allowed = {"pikachu", "vulpix", "nidoran-f"}

        self.assertEqual(tcg_deck._pokemon_card_species("Pikachu ex", allowed), "pikachu")
        self.assertEqual(tcg_deck._pokemon_card_species("Alolan Vulpix", allowed), "vulpix")
        self.assertEqual(tcg_deck._pokemon_card_species("Nidoran♀", allowed), "nidoran-f")
        self.assertIsNone(tcg_deck._pokemon_card_species("Terapagos ex", allowed))

    def test_support_pool_excludes_pokemon_outside_project_pokedex(self):
        focus_card = pokemon_card("pikachu-card", "Pikachu")
        support_cards = [
            pokemon_card("bulbasaur-card", "Bulbasaur"),
            pokemon_card("terapagos-card", "Terapagos ex"),
        ]

        with (
            patch.object(
                tcg_deck,
                "get_pokemon_options",
                return_value=[{"name": "pikachu"}, {"name": "bulbasaur"}],
            ),
            patch.object(
                tcg_deck,
                "_resolve_focus_cards",
                return_value=("Pikachu", [focus_card], ()),
            ),
            patch.object(
                tcg_deck,
                "_recent_basic_pokemon_cards",
                return_value=tuple(support_cards),
            ),
            patch.object(tcg_deck, "_legal_cards_by_name", return_value=[]),
        ):
            _, pool = tcg_deck._build_card_pool(
                "Pikachu",
                wants_evolution_line=False,
                monotype=None,
            )

        self.assertEqual(
            {card["name"] for card in pool.cards_by_id.values() if card["category"] == "Pokemon"},
            {"Pikachu", "Bulbasaur"},
        )

    def test_rejects_out_of_scope_focus_pokemon(self):
        with (
            patch.object(
                tcg_deck,
                "get_pokemon_options",
                return_value=[{"name": "pikachu"}],
            ),
            patch.object(
                tcg_deck,
                "_resolve_focus_cards",
                return_value=("Terapagos", [pokemon_card("terapagos", "Terapagos")], ()),
            ),
        ):
            with self.assertRaisesRegex(ValueError, "original 151"):
                tcg_deck._build_card_pool(
                    "Terapagos",
                    wants_evolution_line=False,
                    monotype=None,
                )

    def test_output_validation_rejects_out_of_scope_pokemon(self):
        pikachu = pokemon_card("pikachu", "Pikachu")
        terapagos = pokemon_card("terapagos", "Terapagos")
        trainer = {"id": "trainer", "name": "Trainer", "category": "Trainer"}
        pool = CardPool(
            cards_by_id={"pikachu": pikachu, "terapagos": terapagos, "trainer": trainer},
            focus_ids=None,
            focus_family_names=set(),
            evolution_names=(),
            evolution_stage_ids=[],
            themed_types=(),
            wants_evolution_line=False,
            monotype=None,
            allowed_pokemon_names={"pikachu"},
        )
        draft = DeckDraft(
            name="Test deck",
            strategy="Test strategy",
            cards=[
                DeckSelection(card_id="pikachu", quantity=1, role="Focus"),
                DeckSelection(card_id="terapagos", quantity=1, role="Support"),
                DeckSelection(card_id="trainer", quantity=58, role="Trainer"),
            ],
        )

        with self.assertRaisesRegex(InvalidDeckError, "Terapagos"):
            tcg_deck._validate_and_format_deck(draft, pool)


if __name__ == "__main__":
    unittest.main()
