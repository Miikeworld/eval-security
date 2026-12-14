"""Providers, models and prices.

FREE OPTIONS (no money needed):
  openrouter  model ids ending in ':free'. 50 requests/day, 20/minute.
  gemini      Google AI Studio free tier. Limits per model are shown at
              aistudio.google.com (Rate limits page).
  groq        free tier with daily limits, see console.groq.com
  cerebras    free tier with daily token limits, see cloud.cerebras.ai

One "request" = one agent turn. A short run is about 8 turns, a long run
about 50, so daily free limits fill up fast: see the README for a plan.

Prices are USD per million tokens (input, output), checked December 2026.
Free-tier models cost $0 and don't need a price here.
"""

PROVIDERS = {
    # name: (OpenAI-compatible base URL, environment variable holding the key)
    "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai/", "GEMINI_API_KEY"),
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY"),
    "cerebras": ("https://api.cerebras.ai/v1", "CEREBRAS_API_KEY"),
}

# Used only if you run OpenRouter without --models. Check exact ids on
# openrouter.ai/models before running.
DEFAULT_MODELS = [
    "qwen/qwen3-30b-a3b-instruct-2507",  # open-weight
    "anthropic/claude-haiku-5.5",        # proprietary comparison
]

PRICES = {
    "qwen/qwen3-30b-a3b-instruct-2507": (0.10, 0.30),
    "qwen/qwen3-32b": (0.08, 0.28),
    # Haiku 5.5: this price applies to prompts up to 100K tokens, which
    # covers every run in this pilot.
    "anthropic/claude-haiku-5.5": (0.10, 0.50),
    "anthropic/claude-haiku-4.5": (1.00, 5.00),
    "mock": (0.10, 0.30),  # pretend prices so mock mode shows realistic costs
}


def is_free(model):
    return model.endswith(":free")


def estimate_cost(model, input_tokens, output_tokens):
    if is_free(model):
        return 0.0
    if model not in PRICES:
        return None
    p_in, p_out = PRICES[model]
    return input_tokens / 1e6 * p_in + output_tokens / 1e6 * p_out
