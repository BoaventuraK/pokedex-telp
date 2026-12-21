import json
from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain_google_genai import ChatGoogleGenerativeAI
from tools import buscar_lore_rag, consultar_pokeapi_ao_vivo, simular_turno_batalha

load_dotenv()

SYSTEM_PROMPT = (
    "You are a Pokédex assistant and Pokémon battle referee for an academic project. "
    "Only support first-generation Pokémon (National Pokédex IDs 1 to 151); if a "
    "Pokémon is outside this range, refuse without providing details or calling tools, "
    "even if you know the answer from general knowledge. "
    "Use 'buscar_lore_rag' for local knowledge, 'consultar_pokeapi_ao_vivo' for current "
    "PokéAPI data, and 'simular_turno_batalha' for all damage calculations. "
    "Never invent multipliers or numeric values outside the tools. "
    "If a tool fails or a Pokémon cannot be found, state that clearly. "
    "Always respond in English."
)


def create_pokedex_agent():
    """Create the agent shared by the CLI and HTTP API."""
    llm = ChatGoogleGenerativeAI(model="gemini-3.5-flash-lite")
    return create_agent(
        model=llm,
        tools=[buscar_lore_rag, consultar_pokeapi_ao_vivo, simular_turno_batalha],
        system_prompt=SYSTEM_PROMPT,
    )


def extract_text(content) -> str:
    """Extract readable text while ignoring block metadata and signatures."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, dict):
                if block.get("type") == "text":
                    parts.append(block.get("text", ""))
            elif isinstance(block, str):
                parts.append(block)
        return "".join(parts)
    return str(content)


def print_tool_calls(messages: list) -> None:
    """Print the tools called during this turn."""
    seen: list[str] = []
    for msg in messages:
        tool_calls = getattr(msg, "tool_calls", None) or []
        for call in tool_calls:
            name = call.get("name", "tool")
            args = json.dumps(call.get("args", {}), ensure_ascii=False)
            seen.append(f"{name}({args})")
    if seen:
        print(f"[Tools used: {' | '.join(seen)}]")


def main() -> None:
    agent = create_pokedex_agent()
    history: list[dict] = []

    print("Pokédex CLI ready (Gemini)! Type 'quit' or 'exit' to close.")
    while True:
        user_input = input("\nTrainer: ").strip()
        if not user_input or user_input.lower() in {"quit", "exit"}:
            break

        history.append({"role": "user", "content": user_input})
        result = agent.invoke({"messages": history})
        messages = result["messages"]
        history = messages

        print_tool_calls(messages)
        final_msg = messages[-1]
        answer = extract_text(final_msg.content).strip()
        print(f"\nProfessor Oak:\n{answer}")


if __name__ == "__main__":
    main()
