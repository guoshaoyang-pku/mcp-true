"""Model choices for new mcp-true Codex execution turns."""

DEFAULT_MODEL = "gpt-6.2-astra"
HEAVY_DEVELOPMENT_MODEL = "gpt-6.2-sol"
MODELS = (DEFAULT_MODEL, HEAVY_DEVELOPMENT_MODEL)
MODEL_HELP = "Use Astra by default. Choose Sol for an explicitly implementation-heavy assignment."


def choose_model(value=None):
    if value is None:
        return DEFAULT_MODEL
    if value not in MODELS:
        raise ValueError("Codex model must be one of: " + ", ".join(MODELS))
    return value
