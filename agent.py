import json
from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain_google_genai import ChatGoogleGenerativeAI
from tools import buscar_lore_rag, consultar_pokeapi_ao_vivo, simular_turno_batalha

load_dotenv()

SYSTEM_PROMPT = (
    "Você é um assistente de Pokédex e Árbitro de Batalha para um trabalho acadêmico. "
    "Use 'buscar_lore_rag' para contexto local, 'consultar_pokeapi_ao_vivo' para dados "
    "atualizados da API e 'simular_turno_batalha' para qualquer cálculo de dano. "
    "Nunca invente multiplicadores ou valores numéricos fora das ferramentas. "
    "Se uma ferramenta falhar ou não achar o Pokémon, informe explicitamente."
)


def extract_text(content) -> str:
    """Extrai apenas o texto legível, ignorando metadados/assinaturas de blocos."""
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
    """Exibe no terminal quais ferramentas foram invocadas no turno."""
    seen: list[str] = []
    for msg in messages:
        tool_calls = getattr(msg, "tool_calls", None) or []
        for call in tool_calls:
            name = call.get("name", "tool")
            args = json.dumps(call.get("args", {}), ensure_ascii=False)
            seen.append(f"{name}({args})")
    if seen:
        print(f"[Tools usadas: {' | '.join(seen)}]")


def main() -> None:
    llm = ChatGoogleGenerativeAI(model="gemini-3.5-flash-lite")
    agent = create_agent(
        model=llm,
        tools=[buscar_lore_rag, consultar_pokeapi_ao_vivo, simular_turno_batalha],
        system_prompt=SYSTEM_PROMPT,
    )
    history: list[dict] = []

    print("Pokédex CLI pronta (Gemini)! Digite 'sair' para encerrar.")
    while True:
        user_input = input("\nVocê: ").strip()
        if not user_input or user_input.lower() in {"sair", "exit"}:
            break

        history.append({"role": "user", "content": user_input})
        result = agent.invoke({"messages": history})
        messages = result["messages"]
        history = messages

        print_tool_calls(messages)
        final_msg = messages[-1]
        texto = extract_text(final_msg.content).strip()
        print(f"\nÁrbitro:\n{texto}")


if __name__ == "__main__":
    main()
