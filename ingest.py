import time
import requests
from dotenv import load_dotenv
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_google_genai import GoogleGenerativeAIEmbeddings

load_dotenv()

POKEAPI_BASE = "https://pokeapi.co/api/v2"
GEN1_IDS = list(range(1, 152))  # #1 Bulbasaur até #151 Mew
BATCH_SIZE = 25


def build_pokemon_docs(ids: list[int]) -> list[Document]:
    docs: list[Document] = []
    session = requests.Session()

    for poke_id in ids:
        resp = session.get(f"{POKEAPI_BASE}/pokemon/{poke_id}", timeout=10)
        resp.raise_for_status()
        data = resp.json()

        types = [t["type"]["name"] for t in data["types"]]
        stats = {s["stat"]["name"]: s["base_stat"] for s in data["stats"]}
        moves = [m["move"]["name"] for m in data["moves"][:6]]

        content = (
            f"Nome: {data['name']} (#{data['id']})\n"
            f"Tipos: {', '.join(types)}\n"
            f"Stats base: HP={stats.get('hp')}, ATK={stats.get('attack')}, "
            f"DEF={stats.get('defense')}, SPA={stats.get('special-attack')}, "
            f"SPD={stats.get('speed')}\n"
            f"Golpes de amostra: {', '.join(moves)}"
        )
        docs.append(
            Document(
                id=f"pokemon-{data['id']}",
                page_content=content,
                metadata={
                    "pokemon_id": data["id"],
                    "name": data["name"],
                    "types": ",".join(types),
                    "generation": 1,
                    "source": "pokeapi_v2",
                },
            )
        )
        print(f"Baixado #{data['id']:03d} - {data['name']}")

    return docs


def main() -> None:
    embeddings = GoogleGenerativeAIEmbeddings(model="models/gemini-embedding-001")
    vector_store = Chroma(
        collection_name="pokedex_telp",
        embedding_function=embeddings,
        persist_directory="./chroma_db",
    )

    docs = build_pokemon_docs(GEN1_IDS)

    for i in range(0, len(docs), BATCH_SIZE):
        batch = docs[i : i + BATCH_SIZE]
        batch_ids = [doc.id for doc in batch]
        vector_store.add_documents(documents=batch, ids=batch_ids)
        print(f"Indexados {min(i + BATCH_SIZE, len(docs))}/{len(docs)} no Chroma...")
        time.sleep(1)

    print(f"Concluído! {len(docs)} Pokémon da 1ª geração indexados em ./chroma_db")


if __name__ == "__main__":
    main()
