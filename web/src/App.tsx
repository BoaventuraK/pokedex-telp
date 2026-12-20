import { useEffect, useMemo, useRef, useState } from "react";
import type { FormEvent } from "react";
import { api } from "./api";
import type { ApiHealth, BattleResult, PokemonProfile, ToolCall } from "./types";

type Screen = "pokedex" | "assistant" | "arena";
type ChatMessage = { role: "user" | "assistant"; text: string; tools?: ToolCall[] };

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

const initialPrompt = [
  {
    role: "assistant" as const,
    text: "Hello, Trainer! I can search the Pokédex, look up live data, or help simulate a battle.",
  },
];

function prettyName(value: string) {
  return value.replaceAll("-", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function App() {
  const [screen, setScreen] = useState<Screen>("pokedex");
  const [pokemon, setPokemon] = useState<PokemonProfile | null>(null);
  const [search, setSearch] = useState("");
  const [profileError, setProfileError] = useState("");
  const [loadingProfile, setLoadingProfile] = useState(false);
  const [chatMessages, setChatMessages] = useState<ChatMessage[]>(initialPrompt);
  const [chatInput, setChatInput] = useState("");
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [chatLoading, setChatLoading] = useState(false);
  const [battle, setBattle] = useState<BattleResult | null>(null);
  const [battleLoading, setBattleLoading] = useState(false);
  const [battleError, setBattleError] = useState("");
  const [attacker, setAttacker] = useState("charizard");
  const [defender, setDefender] = useState("blastoise");
  const [moveType, setMoveType] = useState("fire");
  const [movePower, setMovePower] = useState(60);
  const [seed, setSeed] = useState(7);
  const [speechRate, setSpeechRate] = useState(1);
  const [speechStatus, setSpeechStatus] = useState("");
  const [speaking, setSpeaking] = useState(false);
  const [paused, setPaused] = useState(false);
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([]);
  const [systemHealth, setSystemHealth] = useState<ApiHealth | null>(null);
  const searchRequestId = useRef(0);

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
    const healthInterval = window.setInterval(updateHealth, 15000);
    return () => window.clearInterval(healthInterval);
  }, []);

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

  async function sendMessage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const message = chatInput.trim();
    if (!message || chatLoading) return;
    setChatInput("");
    setChatMessages((current) => [...current, { role: "user", text: message }]);
    setChatLoading(true);
    try {
      const response = await api.chat(message, conversationId);
      setConversationId(response.conversation_id);
      setChatMessages((current) => [
        ...current,
        { role: "assistant", text: response.answer, tools: response.tools },
      ]);
    } catch (error) {
      setChatMessages((current) => [
        ...current,
        {
          role: "assistant",
          text: error instanceof Error ? error.message : "The assistant did not respond. Check the API.",
        },
      ]);
    } finally {
      setChatLoading(false);
    }
  }

  async function simulateBattle(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBattleLoading(true);
    setBattleError("");
    setBattle(null);
    try {
      setBattle(
        await api.battle({
          attacker: attacker.trim(),
          defender: defender.trim(),
          move_type: moveType,
          move_power: movePower,
          seed,
        }),
      );
    } catch (error) {
      setBattleError(error instanceof Error ? error.message : "Could not simulate the battle.");
    } finally {
      setBattleLoading(false);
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
              <input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search by name or number..." aria-label="Pokémon name or Pokédex number" />
              <kbd>ENTER</kbd>
              <button type="submit" className="button button-primary" disabled={loadingProfile}>{loadingProfile ? "Searching..." : "Search"}</button>
            </form>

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
            <div className="chat-panel panel">
              <div className="chat-head"><div className="assistant-avatar">✦</div><div><b>Professor Oak</b><span>Kanto region researcher · ready to help</span></div><button className="text-link" onClick={() => { setChatMessages(initialPrompt); setConversationId(null); }} type="button">New conversation ↻</button></div>
              <div className="chat-messages" aria-live="polite">
                {chatMessages.map((message, index) => (
                  <div className={`chat-message ${message.role}`} key={`${index}-${message.text.slice(0, 16)}`}>
                    {message.role === "assistant" && <div className="message-avatar">✦</div>}
                    <div className="message-content"><div className="message-label">{message.role === "assistant" ? "PROFESSOR OAK" : "TRAINER"}</div><p>{message.text}</p>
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
            <div className="suggestion-row"><span>TRY ASKING</span>{["Compare Pikachu and Raichu", "Simulate Charizard vs. Blastoise", "Which types are strong against Gengar?"].map((prompt) => <button key={prompt} onClick={() => { setChatInput(prompt); }} type="button">{prompt} <span>↗</span></button>)}</div>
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
                <label className="field-label">ATTACKER<input value={attacker} onChange={(event) => setAttacker(event.target.value)} required placeholder="Name or number" /></label>
                <label className="field-label">DEFENDER<input value={defender} onChange={(event) => setDefender(event.target.value)} required placeholder="Name or number" /></label>
                <div className="field-pair">
                  <label className="field-label">MOVE TYPE<select value={moveType} onChange={(event) => setMoveType(event.target.value)}>{Object.entries(typeLabels).map(([type, label]) => <option value={type} key={type}>{label}</option>)}</select></label>
                  <label className="field-label">POWER<input type="number" min={1} max={500} value={movePower} onChange={(event) => setMovePower(Number(event.target.value))} required /></label>
                </div>
                <label className="field-label">SEED <span className="label-note">Same seed = reproducible result</span><input type="number" value={seed} onChange={(event) => setSeed(Number(event.target.value))} /></label>
                <button className="button button-primary simulate-button" type="submit" disabled={battleLoading}>{battleLoading ? "Calculating..." : "Simulate turn"} <span>→</span></button>
                {battleError && <div className="notice notice-error" role="alert">{battleError}</div>}
                <div className="formula-note">Academic estimate using a simplified type chart; it does not reproduce every rule from the official games.</div>
              </form>
              <div className="battle-result-area">
                <div className={`battle-stage panel ${battle ? "has-result" : ""}`}>
                  <div className="stage-topline"><span>INDIGO PLATEAU · BATTLEFIELD</span><span><i /> READY</span></div>
                  <div className="battle-visual">
                    <div className="battle-pokemon"><div className="battle-avatar avatar-red">{battle ? prettyName(battle.attacker) : "?"}</div><span>ATTACKER</span><b>{battle ? prettyName(battle.attacker) : "Your Pokémon"}</b></div>
                    <div className="versus"><span>VS</span><i /></div>
                    <div className="battle-pokemon"><div className="battle-avatar avatar-blue">{battle ? prettyName(battle.defender) : "?"}</div><span>DEFENDER</span><b>{battle ? prettyName(battle.defender) : "Opponent"}</b></div>
                  </div>
                  {battle ? (
                    <div className="result-card">
                      <div><span>ESTIMATED DAMAGE</span><strong>{battle.estimated_damage}</strong></div>
                      <div className="result-details"><span>Effectiveness <b>×{battle.effectiveness}</b></span><span>Move type <b>{typeLabels[battle.move_type] ?? battle.move_type}</b></span><span>Defender base HP <b>{battle.defender_base_hp}</b></span><span>Seed <b>{battle.seed}</b></span></div>
                      <div className="hp-track"><span style={{ width: `${Math.max(0, 100 - (battle.estimated_damage / battle.defender_base_hp) * 100)}%` }} /></div>
                    </div>
                  ) : <div className="stage-placeholder"><span>✧</span><b>Trainers, choose your Pokémon!</b><p>Set up a matchup and simulate a turn to start the battle.</p></div>}
                </div>
                <div className="panel mechanics-card"><div className="mechanic-icon">i</div><div><b>How is damage calculated?</b><p>The simulator combines the attacker's Attack, the defender's Defense, move power, type effectiveness, and a pseudo-random variation reproducible with the seed.</p></div></div>
              </div>
            </div>
          </section>
        )}
      </main>
    </div>
  );
}

function NavButton({ active, onClick, icon, label }: { active: boolean; onClick: () => void; icon: string; label: string }) {
  return <button className={`nav-item ${active ? "active" : ""}`} onClick={onClick} type="button"><span className="nav-icon">{icon}</span>{label}{active && <span className="nav-active-mark" />}</button>;
}

function screenTitle(screen: Screen) {
  return { pokedex: "POKÉDEX", assistant: "PROFESSOR OAK", arena: "BATTLE ARENA" }[screen];
}

export default App;
