import unittest
from unittest.mock import Mock, patch

import tools


class ProjectPokemonScopeTests(unittest.TestCase):
    def test_rejects_non_first_generation_names_and_ids_before_api_lookup(self):
        options = [{"id": 25, "name": "pikachu"}, {"id": 151, "name": "mew"}]
        with (
            patch.object(tools, "_POKEMON_OPTIONS", options),
            patch.object(tools, "_CACHE", {}),
            patch.object(tools.requests, "get") as request,
        ):
            for identifier in ("terapagos", "152"):
                with self.subTest(identifier=identifier):
                    with self.assertRaisesRegex(ValueError, "first-generation"):
                        tools._get_pokemon_data(identifier)

        request.assert_not_called()

    def test_accepts_project_names_and_normalizes_pokedex_numbers(self):
        options = [{"id": 25, "name": "pikachu"}, {"id": 151, "name": "mew"}]
        pokemon_data = {"id": 25, "name": "pikachu"}
        response = Mock()
        response.json.return_value = pokemon_data

        with (
            patch.object(tools, "_POKEMON_OPTIONS", options),
            patch.object(tools, "_CACHE", {}),
            patch.object(tools.requests, "get", return_value=response) as request,
        ):
            self.assertEqual(tools._get_pokemon_data("025"), pokemon_data)

        request.assert_called_once_with(f"{tools.POKEAPI_BASE}/pokemon/25", timeout=8)


if __name__ == "__main__":
    unittest.main()
