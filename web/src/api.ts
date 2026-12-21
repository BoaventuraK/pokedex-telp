import type {
  ApiHealth,
  BattleResult,
  ChatResponse,
  TcgDeck,
  ConversationDetail,
  ConversationSummary,
  PokemonOption,
  PokemonProfile,
} from "./types";

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...init?.headers,
    },
  });

  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as
      | { detail?: string }
      | null;
    throw new Error(body?.detail ?? `Request failed (${response.status}).`);
  }

  return response.json() as Promise<T>;
}

export const api = {
  health: () => request<ApiHealth>("/api/health"),
  pokemonOptions: () => request<PokemonOption[]>("/api/pokemon-options"),
  pokemon: (nameOrId: string) =>
    request<PokemonProfile>(`/api/pokemon/${encodeURIComponent(nameOrId)}`),
  pokemonMoves: (nameOrId: string) =>
    request<string[]>(`/api/pokemon/${encodeURIComponent(nameOrId)}/moves`),
  conversations: () => request<ConversationSummary[]>("/api/conversations"),
  createConversation: () =>
    request<ConversationDetail>("/api/conversations", { method: "POST" }),
  conversation: (conversationId: string) =>
    request<ConversationDetail>(`/api/conversations/${encodeURIComponent(conversationId)}`),
  deleteConversation: (conversationId: string) =>
    request<{ deleted: boolean; conversation_id: string }>(
      `/api/conversations/${encodeURIComponent(conversationId)}`,
      { method: "DELETE" },
    ),
  chat: (message: string, conversationId: string | null) =>
    request<ChatResponse>("/api/chat", {
      method: "POST",
      body: JSON.stringify({ message, conversation_id: conversationId }),
    }),
  battle: (payload: {
    attacker: string;
    defender: string;
    move_name: string;
    seed: number;
  }) =>
    request<BattleResult>("/api/battles/simulate", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  generateDeck: (payload: { focus: string; play_style: string }) =>
    request<TcgDeck>("/api/decks/generate", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};
