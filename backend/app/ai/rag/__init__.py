"""RAG core (v0.7): evidence gate/selector, frozen prompt, citation validation,
and phase orchestration. Pure functions stay IO-free; the orchestrator only
wires the injected retriever and provider."""
