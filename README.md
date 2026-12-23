# BRUNO

**A voice-first personal AI assistant that runs its language model on your own laptop.**

Say "Bruno", ask for something, and it works out what you want, picks a tool, does the job and answers aloud. It reads and drafts Gmail, manages your calendar and reminders, controls Spotify, tracks flights, plans trips, makes PDF, Word, Excel and PowerPoint files, and remembers what you told it last week.

The language model (Llama 3.1 8B through Ollama), speech recognition and memory all run locally. Only online tools such as Gmail or weather, and the default Edge TTS voice, use the internet.

## How a request flows

```
voice / terminal / web dashboard
            |
            v
   Router      regex rules first, local LLM only for what they miss
            |
            v
   Planner     turns the intent into steps, with dependencies between them
            |
            v
   Executor    runs tools from the registry, asks before risky actions
            |
            v
   Response    composed from tool results + retrieved memory
```

There is no agent framework: the loop is written by hand in `core/`.

| Part | What it does | Where |
| --- | --- | --- |
| Router | 20+ intents, answers in well under a millisecond when a rule matches | `core/router.py` |
| Planner and executor | multi-step plans; the output of one step feeds the next | `core/planner.py`, `core/executor.py` |
| Tools | 23 tools behind one `BaseTool` interface and a registry that can switch each one off | `tools/` |
| Memory (RAG) | ChromaDB vector search with MiniLM embeddings, SQLite history, a user profile and automatic summaries | `memory/` |
| Voice | wake word, faster-whisper speech-to-text, Edge TTS or Piper; you can interrupt it while it talks | `voice/` |
| Proactive engine | watches calendar, mail, birthdays and reminders and speaks up by itself | `proactive/` |
| Interfaces | voice, terminal, and a FastAPI + WebSocket dashboard | `main.py`, `frontend/` |

## Design choices

- **Rules before the model.** An 8B model on a laptop takes seconds. "Pause" or "what's the weather" should not. The LLM classifies only what the rules cannot.
- **Ask before acting.** Sending mail, and adding, moving or deleting calendar events, wait for a yes.
- **Retrieval, not a longer prompt.** Only memories above a similarity threshold go into the context, next to the profile and recent turns.
- **Fallbacks.** llama.cpp stands behind Ollama, Vosk behind Whisper, and flight tracking tries several data sources.

## Evaluation

`evals/` holds 52 labelled everyday requests, written to include phrasings the rules were not built for.

```
python evals/router_eval.py          # rules only
python evals/router_eval.py --llm    # rules, then the local LLM
```

Rules only: **37 of 52 (71%)** at about 0.1 ms per request. 14 of the 15 misses matched no rule, which is exactly what the LLM step is for ("do I need an umbrella today"). The other one is a real bug: "why does this loop never end in java" goes to music, because of the word "loop".

## Run it

Last run on Windows with Python 3.13. Needs [Ollama](https://ollama.com) and about 8 GB of free memory for the 8B model (`llama3.2:3b` works with less).

```bash
git clone https://github.com/Devanshu-Parmar/bruno.git
cd bruno
python -m venv venv && source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
ollama pull llama3.1:8b

python main.py --mode cli         # text
python main.py --mode dashboard   # web
python main.py --mode voice       # say "Bruno"
```

Gmail, Calendar and Spotify need your own keys in `.env` and `auth/credentials/`. Both are ignored by git.

```bash
pytest tests
```

## Limits

- A personal project, run on one Windows laptop for one user.
- Answers are only as good as an 8B model; noisy rooms hurt speech recognition.
- Automated tests cover the router, tool registry and short-term memory, not the external services.

## Licence

MIT
