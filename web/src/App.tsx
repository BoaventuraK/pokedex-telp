import { useEffect, useMemo, useRef, useState } from "react";
import type { FormEvent } from "react";
import { api } from "./api";
import { formatAssistantResponse } from "./chat-format";
import type {
  ApiHealth,
  BattleResult,
  PokemonOption,
  PokemonProfile,
  TcgDeckCard,
  TcgDeck,
  ToolCall,
} from "./types";

type Screen = "pokedex" | "assistant" | "arena" | "deckbuilder";
type ChatMessage = { role: "user" | "assistant"; text: string; tools?: ToolCall[] };
type ConversationSession = {
  id: string;
  title: string;
  messages: ChatMessage[];
  synced: boolean;
};

const typeLabels: Record<string, string> = {
  bug: "Bug",
  dark: "Dark",
  dragon: "Dragon",
  electric: "Electric",
  fairy: "Fairy",
  fighting: "Fighting",
  fire: "Fire",
  flying: "Flying",
  ghost: "Ghost",
  grass: "Grass",
  ground: "Ground",
  ice: "Ice",
  normal: "Normal",
  poison: "Poison",
  psychic: "Psychic",
  rock: "Rock",
  steel: "Steel",
  water: "Water",
};

const statLabels: Record<string, string> = {
  hp: "HP",
  attack: "Attack",
  defense: "Defense",
  special_attack: "Sp. Attack",
  special_defense: "Sp. Defense",
  speed: "Speed",
};

const toolLabels: Record<string, string> = {
  buscar_lore_rag: "Pokédex knowledge search",
  consultar_pokeapi_ao_vivo: "Live PokéAPI lookup",
  simular_turno_batalha: "Battle damage simulator",
};

const initialPrompt: ChatMessage[] = [
  {
    role: "assistant" as const,
    text: "Hello, Trainer! I can search the Pokédex, look up live data, or help simulate a battle.",
  },
];

const deckLoadingSteps = [
  "Searching TCGdex for matching cards...",
  "Checking card legality and finding Pokémon support...",
  "Professor Oak is building your 60-card strategy...",
  "Validating the deck rules and card counts...",
];

function createLocalConversation(title = "New conversation"): ConversationSession {
  const id = typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : `local-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
  return {
    id,
    title,
    messages: [...initialPrompt],
    synced: false,
  };
}

function prettyName(value: string) {
  return value.replaceAll("-", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function App() {
  const [screen, setScreen] = useState<Screen>("pokedex");
  const [pokemon, setPokemon] = useState<PokemonProfile | null>(null);
  const [pokemonOptions, setPokemonOptions] = useState<PokemonOption[]>([]);
  const [pokemonOptionsError, setPokemonOptionsError] = useState("");
  const [search, setSearch] = useState("");
  const [profileError, setProfileError] = useState("");
  const [loadingProfile, setLoadingProfile] = useState(false);
  const [conversations, setConversations] = useState<ConversationSession[]>(() => [
    createLocalConversation(),
  ]);
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null);
  const [chatInput, setChatInput] = useState("");
  const [chatLoading, setChatLoading] = useState(false);

  const activeConversation = conversations.find((item) => item.id === activeConversationId)
    ?? conversations[0]
    ?? null;
  const chatMessages = activeConversation?.messages ?? initialPrompt;
  const [battle, setBattle] = useState<BattleResult | null>(null);
  const [battleLoading, setBattleLoading] = useState(false);
  const [battleError, setBattleError] = useState("");
  const [attacker, setAttacker] = useState("charizard");
  const [defender, setDefender] = useState("blastoise");
  const [attackerProfile, setAttackerProfile] = useState<PokemonProfile | null>(null);
  const [defenderProfile, setDefenderProfile] = useState<PokemonProfile | null>(null);
  const [attackerMoves, setAttackerMoves] = useState<string[]>([]);
  const [moveName, setMoveName] = useState("");
  const [seed, setSeed] = useState(7);
  const [speechRate, setSpeechRate] = useState(1);
  const [speechStatus, setSpeechStatus] = useState("");
  const [speaking, setSpeaking] = useState(false);
  const [paused, setPaused] = useState(false);
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([]);
  const [systemHealth, setSystemHealth] = useState<ApiHealth | null>(null);
  const searchRequestId = useRef(0);
  const attackerRequestId = useRef(0);
  const defenderRequestId = useRef(0);
  const [deckFocus, setDeckFocus] = useState("");
  const [deckPlayStyle, setDeckPlayStyle] = useState("");
  const [deck, setDeck] = useState<TcgDeck | null>(null);
  const [deckLoading, setDeckLoading] = useState(false);
  const [deckProgressStep, setDeckProgressStep] = useState(0);
  const [deckError, setDeckError] = useState("");
  const [selectedDeckCard, setSelectedDeckCard] = useState<TcgDeckCard | null>(null);

  useEffect(() => {
    if (!deckLoading) {
      setDeckProgressStep(0);
      return;
    }

    const progressInterval = window.setInterval(() => {
      setDeckProgressStep((step) => Math.min(step + 1, deckLoadingSteps.length - 1));
    }, 3500);
    return () => window.clearInterval(progressInterval);
  }, [deckLoading]);

  useEffect(() => {
    if (!selectedDeckCard) return;
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") setSelectedDeckCard(null);
    };
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [selectedDeckCard]);

  const descriptionVoice = useMemo(() => {
    const language = pokemon?.description_language || "en";
    return voices.find((voice) => voice.lang.toLowerCase() === language)
      ?? voices.find((voice) => voice.lang.toLowerCase().startsWith(language.split("-")[0]));
  }, [voices, pokemon?.description_language]);

  const assistantStatus = systemHealth?.status !== "ok"
    ? "API OFFLINE"
    : systemHealth.gemini_configured
      ? "GEMINI READY"
      : "SET UP GEMINI";

  const backendStatus = systemHealth?.status !== "ok"
    ? "API offline"
    : systemHealth.gemini_configured
      ? "API online · Gemini ready"
      : "API online · set up Gemini";

  useEffect(() => {
    const updateHealth = () => {
      void api.health().then(setSystemHealth).catch(() => setSystemHealth(null));
    };
    updateHealth();
    void api.pokemonOptions()
      .then(setPokemonOptions)
      .catch((error: unknown) => setPokemonOptionsError(
        error instanceof Error ? error.message : "Could not load the Pokémon list.",
      ));
    void api.conversations()
      .then((items) => {
        if (!items.length) return;
        setConversations((current) => {
          const loaded: ConversationSession[] = items.map((item) => {
            const existing = current.find((conv) => conv.id === item.conversation_id);
            return {
              id: item.conversation_id,
              title: item.title,
              messages: existing?.messages ?? [...initialPrompt],
              synced: Boolean(existing?.synced),
            };
          });
          return loaded;
        });
        setActiveConversationId((current) => current ?? items[0].conversation_id);
      })
      .catch(() => {
        // Keep the local starter session if the API is offline.
      });
    const healthInterval = window.setInterval(updateHealth, 15000);
    return () => window.clearInterval(healthInterval);
  }, []);

  useEffect(() => {
    if (!activeConversationId && conversations.length > 0) {
      setActiveConversationId(conversations[0].id);
    }
  }, [activeConversationId, conversations]);

  useEffect(() => {
    void loadPokemon("pikachu", false);
    if (!("speechSynthesis" in window)) return;

    const updateVoices = () => setVoices(window.speechSynthesis.getVoices());
    updateVoices();
    window.speechSynthesis.addEventListener("voiceschanged", updateVoices);
    return () => {
      window.speechSynthesis.removeEventListener("voiceschanged", updateVoices);
      window.speechSynthesis.cancel();
    };
  }, []);

  async function loadPokemon(identifier: string, autoSpeak = true) {
    const query = identifier.trim();
    if (!query) return;
    const requestId = ++searchRequestId.current;
    stopSpeech();
    setLoadingProfile(true);
    setPokemon(null);
    setProfileError("");
    setSpeechStatus("");
    try {
      const profile = await api.pokemon(query);
      if (requestId !== searchRequestId.current) return;
      setPokemon(profile);
      setSearch(query);
      if (autoSpeak) speakDescription(profile);
    } catch (error) {
      if (requestId === searchRequestId.current) {
        setProfileError(error instanceof Error ? error.message : "Could not load this Pokémon.");
      }
    } finally {
      if (requestId === searchRequestId.current) setLoadingProfile(false);
    }
  }

  function stopSpeech() {
    if ("speechSynthesis" in window) window.speechSynthesis.cancel();
    setSpeaking(false);
    setPaused(false);
  }

  function speakDescription(profile: PokemonProfile | null = pokemon) {
    if (!profile?.description) {
      setSpeechStatus("There is no description available to read aloud.");
      return;
    }
    if (!("speechSynthesis" in window)) {
      setSpeechStatus("This browser does not support speech synthesis.");
      return;
    }
    const language = profile.description_language || "en";
    const availableVoices = window.speechSynthesis.getVoices();
    const voice = availableVoices.find((item) => item.lang.toLowerCase() === language)
      ?? availableVoices.find((item) => item.lang.toLowerCase().startsWith(language.split("-")[0]));

    stopSpeech();
    const utterance = new SpeechSynthesisUtterance(profile.description);
    utterance.lang = language;
    if (voice) utterance.voice = voice;
    utterance.rate = speechRate;
    utterance.onstart = () => {
      setSpeaking(true);
      setPaused(false);
      setSpeechStatus(
        voice
          ? `Reading aloud in ${voice.lang}.`
          : `No ${language.toUpperCase()} voice was listed; using the browser's default voice.`,
      );
    };
    utterance.onend = () => {
      setSpeaking(false);
      setPaused(false);
    };
    utterance.onerror = (event) => {
      setSpeaking(false);
      setPaused(false);
      setSpeechStatus(
        `Speech could not be played (${event.error}). Check that your browser or operating system has a speech voice installed.`,
      );
    };
    window.speechSynthesis.speak(utterance);
  }

  function togglePause() {
    if (!("speechSynthesis" in window) || !speaking) return;
    if (paused) {
      window.speechSynthesis.resume();
      setPaused(false);
    } else {
      window.speechSynthesis.pause();
      setPaused(true);
    }
  }

  async function handleNewConversation() {
    if (chatLoading) return;
    try {
      const created = await api.createConversation();
      const nextSession: ConversationSession = {
        id: created.conversation_id,
        title: created.title || "New conversation",
        messages: [...initialPrompt],
        synced: true,
      };
      setConversations((current) => [nextSession, ...current]);
      setActiveConversationId(nextSession.id);
    } catch {
      const nextSession = createLocalConversation();
      setConversations((current) => [nextSession, ...current]);
      setActiveConversationId(nextSession.id);
    }
    setChatInput("");
  }

  async function handleSelectConversation(id: string) {
    setActiveConversationId(id);
    const target = conversations.find((item) => item.id === id);
    if (!target || target.synced) return;
    try {
      const detail = await api.conversation(id);
      const loadedMessages: ChatMessage[] = detail.messages.length
        ? detail.messages.map((msg) => ({ role: msg.role, text: msg.content }))
        : [...initialPrompt];
      setConversations((current) =>
        current.map((item) =>
          item.id === id
            ? { ...item, title: detail.title, messages: loadedMessages, synced: true }
            : item
        )
      );
    } catch {
      // Conversation may not exist on the backend yet; keep local messages.
    }
  }

  async function handleDeleteConversation(id: string) {
    try {
      await api.deleteConversation(id);
    } catch {
      // Ignore 404 or offline errors and still remove from the UI list.
    }
    setConversations((current) => {
      const remaining = current.filter((item) => item.id !== id);
      if (remaining.length === 0) {
        const fallback = createLocalConversation();
        setActiveConversationId(fallback.id);
        return [fallback];
      }
      if (activeConversationId === id) {
        setActiveConversationId(remaining[0].id);
      }
      return remaining;
    });
  }

  async function sendMessage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const message = chatInput.trim();
    if (!message || chatLoading) return;

    let targetId = activeConversation?.id ?? null;
    if (!targetId) {
      const created = createLocalConversation(message.slice(0, 48));
      setConversations((current) => [created, ...current]);
      setActiveConversationId(created.id);
      targetId = created.id;
    }

    const requestConvId = targetId;
    setChatInput("");
    setConversations((current) =>
      current.map((item) =>
        item.id === requestConvId
          ? {
              ...item,
              title: item.title === "New conversation" ? message.slice(0, 48) : item.title,
              messages: [...item.messages, { role: "user", text: message }],
            }
          : item
      )
    );
    setChatLoading(true);
    try {
      const response = await api.chat(message, requestConvId);
      setConversations((current) =>
        current.map((item) =>
          item.id === requestConvId
            ? {
                ...item,
                id: response.conversation_id,
                title: response.title || item.title,
                messages: [
                  ...item.messages,
                  { role: "assistant", text: response.answer, tools: response.tools },
                ],
                synced: true,
              }
            : item
        )
      );
      if (response.conversation_id !== requestConvId) {
        setActiveConversationId((curr) => (curr === requestConvId ? response.conversation_id : curr));
      }
    } catch (error) {
      setConversations((current) =>
        current.map((item) =>
          item.id === requestConvId
            ? {
                ...item,
                messages: [
                  ...item.messages,
                  {
                    role: "assistant",
                    text: error instanceof Error ? error.message : "The assistant did not respond. Check the API.",
                  },
                ],
              }
            : item
        )
      );
    } finally {
      setChatLoading(false);
    }
  }

  async function simulateBattle(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBattleLoading(true);
    setBattleError("");
    setBattle(null);
    if (!attackerMoves.includes(moveName)) {
      setBattleError("Load the attacker's Pokémon data and choose one of its moves.");
      setBattleLoading(false);
      return;
    }
    try {
      setBattle(
        await api.battle({
          attacker: attacker.trim(),
          defender: defender.trim(),
          move_name: moveName,
          seed,
        }),
      );
    } catch (error) {
      setBattleError(error instanceof Error ? error.message : "Could not simulate the battle.");
    } finally {
      setBattleLoading(false);
    }
  }

  async function loadBattlePokemon(identifier: string, side: "attacker" | "defender") {
    const query = identifier.trim();
    if (!query) return;
    const requestId = side === "attacker"
      ? ++attackerRequestId.current
      : ++defenderRequestId.current;
    setBattleError("");
    try {
      const profile = await api.pokemon(query);
      const moves = side === "attacker" ? await api.pokemonMoves(query) : [];
      const latestRequestId = side === "attacker"
        ? attackerRequestId.current
        : defenderRequestId.current;
      if (requestId !== latestRequestId) return;

      if (side === "attacker") {
        setAttackerProfile(profile);
        setAttackerMoves(moves);
        setMoveName((current) => moves.includes(current) ? current : moves[0] ?? "");
      } else {
        setDefenderProfile(profile);
      }
    } catch (error) {
      const latestRequestId = side === "attacker"
        ? attackerRequestId.current
        : defenderRequestId.current;
      if (requestId === latestRequestId) {
        setBattleError(error instanceof Error ? error.message : "Could not load this Pokémon.");
      }
    }
  }

  function updateBattlePokemon(identifier: string, side: "attacker" | "defender") {
    if (side === "attacker") {
      setAttacker(identifier);
      setAttackerProfile(null);
      setAttackerMoves([]);
      setMoveName("");
      attackerRequestId.current += 1;
    } else {
      setDefender(identifier);
      setDefenderProfile(null);
      defenderRequestId.current += 1;
    }
    setBattle(null);
    setBattleError("");
  }

  useEffect(() => {
    if (screen !== "arena") return;
    void loadBattlePokemon(attacker, "attacker");
    void loadBattlePokemon(defender, "defender");
  }, [screen]);

  async function generateDeck(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setDeckProgressStep(0);
    setDeckLoading(true);
    setDeckError("");
    setDeck(null);
    try {
      setDeck(await api.generateDeck({
        focus: deckFocus.trim(),
        play_style: deckPlayStyle.trim(),
      }));
    } catch (error) {
      setDeckError(error instanceof Error ? error.message : "Could not generate a deck.");
    } finally {
      setDeckLoading(false);
    }
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a className="brand" href="#" onClick={() => setScreen("pokedex")}>
          <span className="brand-mark"><span /></span>
          <span className="brand-copy"><span>POKÉDEX <b>TELP</b></span><small>KANTO FIELD GUIDE</small></span>
        </a>
        <div className="nav-caption">YOUR POKÉMON LAB</div>
        <nav className="navigation" aria-label="Main navigation">
          <NavButton active={screen === "pokedex"} onClick={() => setScreen("pokedex")} icon="◉" label="Pokédex" />
          <NavButton active={screen === "assistant"} onClick={() => setScreen("assistant")} icon="✦" label="Professor Oak" />
          <NavButton active={screen === "deckbuilder"} onClick={() => setScreen("deckbuilder")} icon="▤" label="Deck Builder" />
          <NavButton active={screen === "arena"} onClick={() => setScreen("arena")} icon="⚔" label="Battle Arena" />
        </nav>
        <div className="sidebar-bottom">
          <span className="status-dot" />
          <span>KANTO DEX <b>#001—151</b></span>
        </div>
      </aside>

      <main className="main-content">
        <header className="topbar">
          <div className="breadcrumbs"><span className="crumb-ball">◉</span> KANTO REGION <span>/</span> {screenTitle(screen)}</div>
          <div className="topbar-right"><span className={`online-indicator ${systemHealth?.status === "ok" ? "" : "offline"}`} /> {backendStatus} <span className="topbar-project">· PROFESSOR OAK'S LAB</span></div>
        </header>

        {screen === "pokedex" && (
          <section className="page">
            <div className="page-heading">
              <div>
                <div className="eyebrow">KANTO REGION · NATIONAL DEX 001—151</div>
                <h1>Pokédex <span>explorer</span></h1>
                <p>Field notes, stories, and discoveries from the original Pokémon region.</p>
              </div>
              <div className="generation-badge"><span className="badge-ball">◉</span> KANTO <b>GENERATION I</b></div>
            </div>

            <form className="search-bar" onSubmit={(event) => { event.preventDefault(); void loadPokemon(search); }}>
              <span className="search-icon">⌕</span>
              <input
                type="text"
                list="pokemon-options"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                aria-label="Choose a Pokémon"
                placeholder="Type a Pokémon name..."
                autoComplete="off"
                required
              />
              <datalist id="pokemon-options">
                {pokemonOptions.map(({ id, name }) => (
                  <option value={name} label={`#${String(id).padStart(3, "0")} · ${prettyName(name)}`} key={id} />
                ))}
              </datalist>
              <kbd>ENTER</kbd>
              <button type="submit" className="button button-primary" disabled={loadingProfile}>{loadingProfile ? "Searching..." : "Search"}</button>
            </form>

            {pokemonOptionsError && <div className="notice notice-error" role="alert">{pokemonOptionsError}</div>}
            {profileError && <div className="notice notice-error" role="alert">{profileError}</div>}
            {pokemon && (
              <>
                <div className="profile-grid">
                  <article className={`pokemon-card type-${pokemon.types[0] ?? "normal"}`}>
                    <div className="card-orbit orbit-one" /><div className="card-orbit orbit-two" />
                    <div className="pokemon-card-top"><span>✦ WILD POKÉMON ENCOUNTER</span><span className="pokedex-number">KANTO NO. {String(pokemon.id).padStart(3, "0")}</span></div>
                    <div className="pokemon-art">
                      <div className="art-glow" />
                      {pokemon.sprite ? <img src={pokemon.sprite} alt={`Illustration of ${prettyName(pokemon.name)}`} /> : <div className="art-placeholder">?</div>}
                    </div>
                    <div className="pokemon-card-info">
                      <div className="pokemon-name-line"><h2>{prettyName(pokemon.name)}</h2><span className="dex-id">#{String(pokemon.id).padStart(3, "0")}</span></div>
                      <div className="type-list">{pokemon.types.map((type) => <span className={`type-pill type-pill-${type}`} key={type}>{typeLabels[type] ?? prettyName(type)}</span>)}</div>
                      <div className="pokemon-measures"><div><span>HEIGHT</span><b>{(pokemon.height / 10).toFixed(1)} m</b></div><i /><div><span>WEIGHT</span><b>{(pokemon.weight / 10).toFixed(1)} kg</b></div></div>
                    </div>
                  </article>

                  <article className="panel stats-panel">
                    <div className="panel-heading"><div><div className="eyebrow">TRAINER'S NOTES</div><h3>Base Stats</h3></div><span className="panel-icon">✦</span></div>
                    <div className="stats-list">
                      {Object.entries(pokemon.stats).map(([key, value]) => (
                        <div className="stat-row" key={key}>
                          <span>{statLabels[key] ?? key}</span>
                          <b>{value}</b>
                          <div className="stat-track"><span style={{ width: `${Math.min(value / 2.55, 100)}%` }} /></div>
                        </div>
                      ))}
                    </div>
                    <div className="stats-footnote"><span>●</span> Data retrieved from PokéAPI</div>
                  </article>
                </div>

                <div className="lower-grid">
                  <article className="panel description-panel">
                    <div className="panel-heading"><div><div className="eyebrow">POKÉDEX ENTRY · FIELD RECORD</div><h3>Pokémon Story</h3></div><span className="quote-mark">“</span></div>
                    {pokemon.description ? (
                      <>
                        <p className="description-text">{pokemon.description}</p>
                        <div className="description-source">{pokemon.description_source} · {pokemon.description_language.toUpperCase()}</div>
                        <div className="audio-controls">
                          <div className="audio-buttons">
                            <button className="button button-audio" onClick={() => speakDescription()} type="button" disabled={speaking && !paused}><span>▶</span> Read description</button>
                            <button className="button button-icon" onClick={togglePause} type="button" aria-label={paused ? "Resume narration" : "Pause narration"} disabled={!speaking}>{paused ? "▶" : "Ⅱ"}</button>
                            <button className="button button-icon" onClick={stopSpeech} type="button" aria-label="Stop narration" disabled={!speaking}>■</button>
                          </div>
                          <label className="rate-control">SPEED <select value={speechRate} onChange={(event) => setSpeechRate(Number(event.target.value))}><option value={0.8}>0.8×</option><option value={1}>1×</option><option value={1.2}>1.2×</option></select></label>
                        </div>
                        <div className={`speech-status ${speechStatus.startsWith("No ") || speechStatus.startsWith("This browser") || speechStatus.startsWith("Your browser") ? "status-warning" : ""}`} aria-live="polite">
                          <span className="sound-bars">▮ ▮ ▮</span>
                          {speechStatus || (descriptionVoice ? `Available voice: ${descriptionVoice.name} (${descriptionVoice.lang})` : `A ${pokemon.description_language.toUpperCase()} voice depends on the voices installed in your browser.`)}
                        </div>
                      </>
                    ) : <p className="muted-copy">The PokéAPI has no description available for this Pokémon.</p>}
                  </article>
                  <article className="panel moves-panel">
                    <div className="panel-heading"><div><div className="eyebrow">MOVE INDEX</div><h3>Known Moves</h3></div><span className="moves-count">{pokemon.moves.length}</span></div>
                    <div className="move-list">{pokemon.moves.slice(0, 6).map((move, index) => <div className="move-item" key={`${move}-${index}`}><span className="move-index">{String(index + 1).padStart(2, "0")}</span><b>{prettyName(move)}</b><span className="move-arrow">↗</span></div>)}</div>
                    <button className="text-link" onClick={() => setScreen("arena")} type="button">Go to battle arena <span>→</span></button>
                  </article>
                </div>
              </>
            )}
          </section>
        )}

        {screen === "assistant" && (
          <section className="page assistant-page">
            <div className="page-heading">
              <div><div className="eyebrow">LANGCHAIN · AGENT, TOOLS & RAG</div><h1>Pokédex <span>Assistant</span></h1><p>Ask about Pokémon or request a battle simulation. The agent chooses which tools to use.</p></div>
              <div className={`ai-badge ${systemHealth?.gemini_configured ? "" : "ai-badge-warn"}`}><span>✦</span> {assistantStatus}</div>
            </div>
            {systemHealth && !systemHealth.rag_indexed && <div className="notice notice-error">The RAG index has not been created yet. Run <code>python ingest.py</code> from the project root to enable local search.</div>}
            <div className="chat-layout">
              <aside className="conversation-sidebar panel" aria-label="Conversations">
                <div className="conversation-sidebar-head">
                  <span>CONVERSATIONS</span>
                  <span>{conversations.length}</span>
                </div>
                <button
                  className="button button-primary conversation-new-btn"
                  onClick={() => void handleNewConversation()}
                  type="button"
                  disabled={chatLoading}
                >
                  + New conversation
                </button>
                <div className="conversation-list">
                  {conversations.map((conv) => (
                    <div
                      className={`conversation-item ${conv.id === activeConversation?.id ? "active" : ""}`}
                      key={conv.id}
                    >
                      <button
                        className="conversation-select"
                        onClick={() => void handleSelectConversation(conv.id)}
                        type="button"
                        title={conv.title}
                      >
                        {conv.title}
                      </button>
                      <button
                        className="conversation-delete"
                        onClick={() => void handleDeleteConversation(conv.id)}
                        type="button"
                        aria-label={`Delete conversation ${conv.title}`}
                        title="Delete conversation"
                      >
                        ×
                      </button>
                    </div>
                  ))}
                  {!conversations.length && <div className="conversation-empty">No conversations yet.</div>}
                </div>
              </aside>
              <div className="chat-panel panel">
                <div className="chat-head"><div className="assistant-avatar">✦</div><div><b>{activeConversation?.title || "Professor Oak"}</b><span>Kanto region researcher · ready to help</span></div><button className="text-link" onClick={() => void handleNewConversation()} type="button">New conversation +</button></div>
              <div className="chat-messages" aria-live="polite">
                {chatMessages.map((message, index) => (
                  <div className={`chat-message ${message.role}`} key={`${index}-${message.text.slice(0, 16)}`}>
                    {message.role === "assistant" && <div className="message-avatar">✦</div>}
                    <div className="message-content"><div className="message-label">{message.role === "assistant" ? "PROFESSOR OAK" : "TRAINER"}</div>
                      {message.role === "assistant" ? formatAssistantResponse(message.text) : <p>{message.text}</p>}
                      {!!message.tools?.length && <div className="tool-chips"><span>TOOLS USED</span>{message.tools.map((tool, toolIndex) => <code key={`${tool.name}-${toolIndex}`}>{toolLabels[tool.name] ?? tool.name}</code>)}</div>}
                    </div>
                  </div>
                ))}
                {chatLoading && <div className="typing-indicator"><span /><span /><span /> Checking the lab…</div>}
              </div>
              <form className="chat-form" onSubmit={(event) => void sendMessage(event)}>
                <input value={chatInput} onChange={(event) => setChatInput(event.target.value)} placeholder="Ask Professor Oak something..." maxLength={2000} aria-label="Message for the assistant" />
                <button className="button button-primary" type="submit" disabled={chatLoading || !chatInput.trim()} aria-label="Send message">Send <span>↗</span></button>
              </form>
                <div className="chat-disclaimer">Answers use tools and external data. Verify important information with its sources.</div>
              </div>
            </div>
            <div className="suggestion-row"><span>TRY ASKING</span>{["Compare Pikachu and Raichu", "Simulate Charizard vs. Blastoise", "Which types are strong against Gengar?"].map((prompt) => <button key={prompt} onClick={() => { setChatInput(prompt); }} type="button">{prompt} <span>↗</span></button>)}</div>
          </section>
        )}

        {screen === "deckbuilder" && (
          <section className="page deck-page">
            <div className="page-heading">
              <div><div className="eyebrow">POKÉMON TRADING CARD GAME · AI DECK LAB</div><h1>Deck <span>Builder</span></h1><p>Describe your focus and let Professor Oak draft a 60-card Standard list from real cards.</p></div>
              <div className="ai-badge"><span>✦</span> {assistantStatus}</div>
            </div>
            <div className="deck-layout">
              <form className="panel deck-form" onSubmit={(event) => void generateDeck(event)}>
                <div className="panel-heading"><div><div className="eyebrow">START WITH AN IDEA</div><h3>What do you want to play?</h3></div><span className="panel-icon">▤</span></div>
                <label className="field-label">POKÉMON OR CARD TO BUILD AROUND
                  <input type="text" list="deck-pokemon-options" value={deckFocus} onChange={(event) => setDeckFocus(event.target.value)} required minLength={2} maxLength={80} placeholder="e.g. Charizard, Gardevoir, Pikachu" autoComplete="off" />
                </label>
                <datalist id="deck-pokemon-options">
                  {pokemonOptions.map(({ id, name }) => (
                    <option value={name} label={`#${String(id).padStart(3, "0")} · ${prettyName(name)}`} key={id} />
                  ))}
                </datalist>
                <label className="field-label">PLAY STYLE OR OTHER PREFERENCES <span className="label-note">OPTIONAL</span>
                  <textarea value={deckPlayStyle} onChange={(event) => setDeckPlayStyle(event.target.value)} maxLength={500} placeholder="e.g. Build around my chosen Pokémon, include useful support Pokémon, and keep the strategy easy to play." rows={4} />
                </label>
                <button className="button button-primary simulate-button deck-submit-button" type="submit" disabled={deckLoading || !deckFocus.trim() || !systemHealth?.gemini_configured}>
                  {deckLoading && <span className="deck-button-spinner" aria-hidden="true" />}
                  {deckLoading ? "Building your deck..." : "Ask AI to build my deck"} {!deckLoading && <span>✦</span>}
                </button>
                {!systemHealth?.gemini_configured && <p className="deck-help">Set up GOOGLE_API_KEY to use the AI deck builder.</p>}
                {deckError && <div className="notice notice-error" role="alert">{deckError}</div>}
                <div className="formula-note">Uses cards listed as Standard legal by TCGdex. Review the current rules and test the list before playing.</div>
              </form>

              {deckLoading ? (
                <div className="panel deck-loading-panel" role="status" aria-live="polite">
                  <div className="deck-loader-art" aria-hidden="true">
                    <span className="deck-loader-orbit deck-loader-orbit-one" />
                    <span className="deck-loader-orbit deck-loader-orbit-two" />
                    <span className="deck-loader-card deck-loader-card-back">?</span>
                    <span className="deck-loader-card deck-loader-card-front">✦</span>
                  </div>
                  <div className="eyebrow">PROFESSOR OAK IS ON IT</div>
                  <h2>Building your deck</h2>
                  <p key={deckProgressStep} className="deck-loading-message">
                    {deckLoadingSteps[deckProgressStep]}
                  </p>
                  <div className="deck-progress-track" aria-hidden="true"><span /></div>
                  <small>Large card pools can take a little while to check.</small>
                </div>
              ) : deck ? (
                <div className="deck-result">
                  {deck.focus_notice && (
                    <div className="notice deck-focus-notice" role="status">
                      <b>Requested card unavailable in Standard</b>
                      <span>{deck.focus_notice}</span>
                    </div>
                  )}
                  <article className="panel deck-summary">
                    <div className="deck-summary-top"><div><div className="eyebrow">AI-GENERATED · {deck.format.toUpperCase()} FORMAT</div><h2>{deck.name}</h2></div><span className="deck-total">{deck.total_cards}<small>CARDS</small></span></div>
                    <p>{deck.strategy}</p>
                    <div className="deck-counts">
                      {["Pokémon", "Trainer", "Energy"].map((kind) => {
                        const count = deck.cards.filter((card) => card.supertype === kind).reduce((sum, card) => sum + card.quantity, 0);
                        return <span key={kind}>{kind}<b>{count}</b></span>;
                      })}
                    </div>
                  </article>
                  {["Pokémon", "Trainer", "Energy"].map((kind) => {
                    const cards = deck.cards.filter((card) => card.supertype === kind);
                    if (!cards.length) return null;
                    return (
                      <section className="panel deck-card-section" key={kind}>
                        <div className="panel-heading"><div><div className="eyebrow">DECK LIST</div><h3>{kind}</h3></div><span className="moves-count">{cards.reduce((sum, card) => sum + card.quantity, 0)}</span></div>
                        <div className="deck-card-list">
                          {cards.map((card) => (
                            <button className="deck-card-row" type="button" onClick={() => setSelectedDeckCard(card)} aria-label={`View details for ${card.name}`} key={card.id}>
                              <CardArtwork
                                src={card.image}
                                fallbackSrc={null}
                                alt={`${card.name} card`}
                                className="deck-card-image"
                                placeholderClassName="deck-card-placeholder"
                              />
                              <span className="deck-card-info"><b>{card.name}</b><small>{card.role} · {card.set_name}</small></span>
                              <span className="deck-card-quantity">×{card.quantity}</span>
                              <span className="deck-card-open" aria-hidden="true">↗</span>
                            </button>
                          ))}
                        </div>
                      </section>
                    );
                  })}
                  <p className="deck-disclaimer">{deck.disclaimer}</p>
                </div>
              ) : (
                <div className="panel deck-empty"><span>▤</span><h2>Your deck list will appear here</h2><p>Every card is checked against the live card pool. The builder enforces the 60-card total, copy limits, at least one Basic Pokémon, and the ACE SPEC limit.</p></div>
              )}
            </div>
          </section>
        )}

        {screen === "arena" && (
          <section className="page">
            <div className="page-heading">
              <div><div className="eyebrow">POKÉMON BATTLE ARENA · KANTO REGION</div><h1>Battle <span>Arena</span></h1><p>Set up a matchup and see how Pokémon types and stats shape the outcome.</p></div>
              <div className="arena-badge">⚔ TRAINER CHALLENGE</div>
            </div>
            <div className="arena-layout">
              <form className="panel battle-form" onSubmit={(event) => void simulateBattle(event)}>
                <div className="panel-heading"><div><div className="eyebrow">BATTLE SETUP</div><h3>Choose your Pokémon</h3></div><span className="panel-icon">⚔</span></div>
                <label className="field-label">ATTACKER<input type="text" list="battle-pokemon-options" value={attacker} onChange={(event) => updateBattlePokemon(event.target.value, "attacker")} onBlur={() => void loadBattlePokemon(attacker, "attacker")} placeholder="Type a Pokémon name..." autoComplete="off" required /></label>
                <label className="field-label">DEFENDER<input type="text" list="battle-pokemon-options" value={defender} onChange={(event) => updateBattlePokemon(event.target.value, "defender")} onBlur={() => void loadBattlePokemon(defender, "defender")} placeholder="Type a Pokémon name..." autoComplete="off" required /></label>
                <datalist id="battle-pokemon-options">
                  {pokemonOptions.map(({ id, name }) => (
                    <option value={name} label={`#${String(id).padStart(3, "0")} · ${prettyName(name)}`} key={id} />
                  ))}
                </datalist>
                <label className="field-label">ATTACKER'S MOVE<select value={moveName} onChange={(event) => { setMoveName(event.target.value); setBattle(null); }} disabled={!attackerMoves.length} required>
                  {!attackerMoves.length && <option value="">Load the attacker first</option>}
                  {attackerMoves.map((move) => <option value={move} key={move}>{prettyName(move)}</option>)}
                </select></label>
                <label className="field-label">SEED <span className="label-note">Same seed = reproducible result</span><input type="number" value={seed} onChange={(event) => setSeed(Number(event.target.value))} /></label>
                <button className="button button-primary simulate-button" type="submit" disabled={battleLoading || !attackerProfile || !defenderProfile || !moveName}>{battleLoading ? "Calculating..." : "Simulate turn"} <span>→</span></button>
                {battleError && <div className="notice notice-error" role="alert">{battleError}</div>}
                {pokemonOptionsError && <div className="notice notice-error" role="alert">{pokemonOptionsError}</div>}
                <div className="formula-note">Academic estimate using a simplified type chart; it does not reproduce every rule from the official games.</div>
              </form>
              <div className="battle-result-area">
                <div className={`battle-stage panel ${battle ? "has-result" : ""}`}>
                  <div className="stage-topline"><span>INDIGO PLATEAU · BATTLEFIELD</span><span><i /> READY</span></div>
                  <div className="battle-visual">
                    <BattlePokemonCard profile={attackerProfile} label="ATTACKER" fallback="Your Pokémon" />
                    <div className="versus"><span>VS</span><i /></div>
                    <BattlePokemonCard profile={defenderProfile} label="DEFENDER" fallback="Opponent" />
                  </div>
                  {battle ? (
                    <div className="result-card">
                      <div><span>ESTIMATED DAMAGE</span><strong>{battle.estimated_damage}</strong></div>
                      <div className="result-details"><span>Move <b>{prettyName(battle.move_name)} · {battle.move_power} power</b></span><span>Type <b>{typeLabels[battle.move_type] ?? battle.move_type}</b></span><span>Effectiveness <b>×{battle.effectiveness}</b></span><span>Defender base HP <b>{battle.defender_base_hp}</b></span><span>Seed <b>{battle.seed}</b></span></div>
                      <div className="hp-track"><span style={{ width: `${Math.max(0, 100 - (battle.estimated_damage / battle.defender_base_hp) * 100)}%` }} /></div>
                    </div>
                  ) : <div className="stage-placeholder"><span>✧</span><b>{attackerProfile && defenderProfile ? "Matchup ready!" : "Trainers, choose your Pokémon!"}</b><p>{attackerProfile && defenderProfile ? "Choose an attacker's move and simulate the turn." : "Enter each Pokémon's name and load its data to see its stats."}</p></div>}
                </div>
                <div className="panel mechanics-card"><div className="mechanic-icon">i</div><div><b>How is damage calculated?</b><p>The simulator combines the attacker's Attack, the defender's Defense, move power, type effectiveness, and a pseudo-random variation reproducible with the seed.</p></div></div>
              </div>
            </div>
          </section>
        )}
      </main>
      {selectedDeckCard && (
        <div
          className="card-detail-backdrop"
          role="presentation"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) setSelectedDeckCard(null);
          }}
        >
          <section
            className="card-detail-dialog"
            role="dialog"
            aria-modal="true"
            aria-labelledby="card-detail-title"
          >
            <button
              className="card-detail-close"
              type="button"
              onClick={() => setSelectedDeckCard(null)}
              aria-label="Close card details"
            >
              ×
            </button>
            <div className="card-detail-art">
              <CardArtwork
                src={selectedDeckCard.image_large}
                fallbackSrc={selectedDeckCard.image}
                alt={`${selectedDeckCard.name} Pokémon TCG card`}
                className="card-detail-image"
                placeholderClassName="card-detail-image-placeholder"
              />
            </div>
            <div className="card-detail-content">
              <div className="eyebrow">{selectedDeckCard.supertype} · {selectedDeckCard.set_name} · #{selectedDeckCard.number}</div>
              <h2 id="card-detail-title">{selectedDeckCard.name}</h2>
              <p className="card-detail-meta">
                {selectedDeckCard.subtypes.join(" · ")}
                {selectedDeckCard.types.length ? ` · ${selectedDeckCard.types.join(" / ")}` : ""}
                {selectedDeckCard.hp ? ` · ${selectedDeckCard.hp} HP` : ""}
                {selectedDeckCard.rarity ? ` · ${selectedDeckCard.rarity}` : ""}
              </p>
              {selectedDeckCard.evolve_from && <p className="card-detail-evolution">Evolves from <b>{selectedDeckCard.evolve_from}</b></p>}
              {selectedDeckCard.effect && <p className="card-detail-effect">{selectedDeckCard.effect}</p>}
              {!!selectedDeckCard.abilities.length && (
                <section className="card-detail-section">
                  <h3>Abilities</h3>
                  {selectedDeckCard.abilities.map((ability) => (
                    <article className="card-detail-move" key={ability.name}>
                      <b>{ability.name}</b>
                      <p>{ability.effect || "No additional effect text."}</p>
                    </article>
                  ))}
                </section>
              )}
              {!!selectedDeckCard.attacks.length && (
                <section className="card-detail-section">
                  <h3>Attacks</h3>
                  {selectedDeckCard.attacks.map((attack, index) => (
                    <article className="card-detail-move" key={`${attack.name}-${index}`}>
                      <div className="card-detail-attack-heading">
                        <b>{attack.name}</b>
                        <span>{attack.cost.map(prettyName).join(" · ")}</span>
                        {attack.damage && <strong>{attack.damage}</strong>}
                      </div>
                      {attack.effect && <p>{attack.effect}</p>}
                    </article>
                  ))}
                </section>
              )}
              {(selectedDeckCard.weaknesses.length > 0
                || selectedDeckCard.resistances.length > 0
                || selectedDeckCard.retreat !== null) && (
                <div className="card-detail-combat">
                  {selectedDeckCard.weaknesses.map((item) => <span key={`weak-${item.type}`}>Weakness <b>{item.type} {item.value}</b></span>)}
                  {selectedDeckCard.resistances.map((item) => <span key={`resist-${item.type}`}>Resistance <b>{item.type} {item.value}</b></span>)}
                  {selectedDeckCard.retreat !== null && <span>Retreat <b>{selectedDeckCard.retreat} energy</b></span>}
                </div>
              )}
              <a className="card-detail-source" href={selectedDeckCard.url} target="_blank" rel="noreferrer">
                View card on TCGdex <span>↗</span>
              </a>
            </div>
          </section>
        </div>
      )}
    </div>
  );
}

function CardArtwork({
  src,
  fallbackSrc,
  alt,
  className,
  placeholderClassName,
}: {
  src: string | null;
  fallbackSrc: string | null;
  alt: string;
  className: string;
  placeholderClassName: string;
}) {
  const imageSources = [...new Set([src, fallbackSrc].filter((source): source is string => Boolean(source)))];
  const [sourceIndex, setSourceIndex] = useState(0);

  useEffect(() => {
    setSourceIndex(0);
  }, [src, fallbackSrc]);

  const imageSource = imageSources[sourceIndex];
  if (!imageSource) {
    return (
      <div className={placeholderClassName} role="img" aria-label={`${alt} unavailable`}>
        Card image unavailable
      </div>
    );
  }

  return (
    <img
      className={className}
      src={imageSource}
      alt={alt}
      loading="lazy"
      onError={() => setSourceIndex((index) => index + 1)}
    />
  );
}

function BattlePokemonCard({ profile, label, fallback }: { profile: PokemonProfile | null; label: string; fallback: string }) {
  return (
    <div className="battle-pokemon">
      {profile?.sprite
        ? <div className="battle-sprite"><img src={profile.sprite} alt={prettyName(profile.name)} /></div>
        : <div className="battle-avatar">{profile ? "?" : fallback}</div>}
      <span>{label}</span>
      <b>{profile ? prettyName(profile.name) : fallback}</b>
      {profile && (
        <div className="battle-stats" aria-label={`${prettyName(profile.name)} base stats`}>
          {Object.entries(profile.stats).map(([key, value]) => (
            <div className="battle-stat" key={key}><span>{statLabels[key] ?? key}</span><b>{value}</b></div>
          ))}
        </div>
      )}
    </div>
  );
}

function NavButton({ active, onClick, icon, label }: { active: boolean; onClick: () => void; icon: string; label: string }) {
  return <button className={`nav-item ${active ? "active" : ""}`} onClick={onClick} type="button"><span className="nav-icon">{icon}</span>{label}{active && <span className="nav-active-mark" />}</button>;
}

function screenTitle(screen: Screen) {
  return { pokedex: "POKÉDEX", assistant: "PROFESSOR OAK", arena: "BATTLE ARENA", deckbuilder: "DECK BUILDER" }[screen];
}

export default App;
