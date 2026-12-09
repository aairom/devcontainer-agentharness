# Local LLM and environment
- Ollama and llama.cpp are installed locally.
- llama.cpp OpenAI-compatible base URL: `http://localhost:9931/v1`.
- Verified 2026-12-09 (ST-1): llama.cpp listens on **9931**; 8080 is unused. Ollama listens on 11434. Read the URL from `.env` (`LLM_BASE_URL`), never hard-code it.
