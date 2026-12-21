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
  answer: string;
  tools: ToolCall[];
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

export type TcgDeckCard = {
  id: string;
  name: string;
  supertype: string;
  subtypes: string[];
  types: string[];
  quantity: number;
  role: string;
  set_name: string;
  number: string;
  image: string | null;
  url: string;
  basic_energy: boolean;
};

export type TcgDeck = {
  name: string;
  strategy: string;
  format: string;
  total_cards: number;
  cards: TcgDeckCard[];
  disclaimer: string;
};

export type ApiHealth = {
  status: string;
  rag_indexed: boolean;
  gemini_configured: boolean;
};
