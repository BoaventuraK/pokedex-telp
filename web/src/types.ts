export type PokemonProfile = {
  id: number;
  name: string;
  types: string[];
  stats: Record<string, number>;
  height: number;
  weight: number;
  sprite: string | null;
  description: string;
  description_language: string;
  description_source: string;
  moves: string[];
};

export type PokemonOption = {
  id: number;
  name: string;
};

export type ToolCall = {
  name: string;
  args: Record<string, unknown>;
};

export type ChatResponse = {
  conversation_id: string;
  title?: string;
  answer: string;
  tools: ToolCall[];
};

export type ConversationSummary = {
  conversation_id: string;
  title: string;
  created_at: string;
  updated_at: string;
  message_count: number;
};

export type ConversationMessage = {
  role: "user" | "assistant";
  content: string;
};

export type ConversationDetail = {
  conversation_id: string;
  title: string;
  created_at: string;
  updated_at: string;
  messages: ConversationMessage[];
};

export type BattleResult = {
  attacker: string;
  defender: string;
  move_name: string;
  move_power: number;
  move_type: string;
  effectiveness: number;
  estimated_damage: number;
  defender_base_hp: number;
  seed: number;
};

export type ApiHealth = {
  status: string;
  rag_indexed: boolean;
  gemini_configured: boolean;
};
