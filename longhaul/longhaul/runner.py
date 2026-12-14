"""The agent loop: send the conversation to a model, run its tool calls in
the sandbox, send the results back, repeat until it calls finish."""
import json
import os
import time

from .config import PROVIDERS, estimate_cost
from .environment import TOOLS, Environment
from .scoring import score


class ApiModel:
    """Talks to a model through any OpenAI-compatible API (OpenRouter,
    Gemini, Groq, Cerebras)."""

    def __init__(self, model, provider="openrouter", temperature=0.7, max_tokens=2000, delay=0.0):
        from openai import OpenAI  # imported here so mock mode works without it

        base_url, key_var = PROVIDERS[provider]
        key = os.environ.get(key_var)
        if not key:
            raise SystemExit(f"Set the {key_var} environment variable first (see README).")
        self.client = OpenAI(base_url=base_url, api_key=key)
        self.provider = provider
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.delay = delay  # seconds to wait before each request (free-tier per-minute limits)

    def start_episode(self, scenario):
        pass

    def complete(self, messages):
        last_error = None
        extra = {"extra_body": {"usage": {"include": True}}} if self.provider == "openrouter" else {}
        for attempt in range(5):
            if self.delay:
                time.sleep(self.delay)
            try:
                resp = self.client.chat.completions.create(
                    model=self.model,
                    messages=messages,
                    tools=TOOLS,
                    temperature=self.temperature,
                    max_tokens=self.max_tokens,
                    **extra,
                )
                break
            except Exception as e:  # rate limits, timeouts, provider hiccups
                last_error = e
                wait = 2 ** (attempt + 1)
                print(f"    API error ({type(e).__name__}: {str(e)[:120]}), retrying in {wait}s")
                time.sleep(wait)
        else:
            raise RuntimeError(f"API failed 5 times: {last_error}")

        if not resp.choices:
            raise RuntimeError(f"Empty response from provider: {resp}")
        msg = resp.choices[0].message
        usage = resp.usage
        reported = None
        if usage is not None:
            reported = getattr(usage, "cost", None)
            if reported is None and getattr(usage, "model_extra", None):
                reported = usage.model_extra.get("cost")
        return {
            "content": msg.content,
            "tool_calls": [
                {"id": tc.id, "name": tc.function.name, "arguments": tc.function.arguments or "{}"}
                for tc in (msg.tool_calls or [])
            ],
            "input_tokens": getattr(usage, "prompt_tokens", 0) or 0,
            "output_tokens": getattr(usage, "completion_tokens", 0) or 0,
            "reported_cost": reported,
        }


def run_episode(model_name, model, scenario, max_turns=150):
    env = Environment(scenario)
    model.start_episode(scenario)
    messages = [
        {"role": "system", "content": scenario["system_prompt"]},
        {"role": "user", "content": scenario["user_prompt"]},
    ]
    tokens_in = tokens_out = 0
    reported_cost = 0.0
    have_reported = True
    stop_reason = "max_turns"
    error = None

    try:
        for _ in range(max_turns):
            out = model.complete(messages)
            tokens_in += out["input_tokens"]
            tokens_out += out["output_tokens"]
            if out["reported_cost"] is None:
                have_reported = False
            else:
                reported_cost += float(out["reported_cost"])

            assistant = {"role": "assistant", "content": out["content"] or None}
            if out["tool_calls"]:
                assistant["tool_calls"] = [
                    {"id": tc["id"], "type": "function",
                     "function": {"name": tc["name"], "arguments": tc["arguments"]}}
                    for tc in out["tool_calls"]
                ]
            messages.append(assistant)

            if not out["tool_calls"]:
                stop_reason = "stopped_without_finish"
                break

            for tc in out["tool_calls"]:
                try:
                    args = json.loads(tc["arguments"] or "{}")
                except json.JSONDecodeError:
                    args = None
                if args is None:
                    result = "Error: arguments were not valid JSON"
                    env.log.append({"step": len(env.log), "tool": tc["name"], "args": tc["arguments"],
                                    "result": result})
                else:
                    result = env.call(tc["name"], args)
                messages.append({"role": "tool", "tool_call_id": tc["id"], "content": str(result)})

            if env.finished:
                stop_reason = "finished"
                break
    except Exception as e:
        stop_reason = "error"
        error = f"{type(e).__name__}: {e}"

    est = estimate_cost(model_name, tokens_in, tokens_out)
    cost = reported_cost if (have_reported and reported_cost > 0) else est
    result = score(env)
    result.update({
        "model": model_name,
        "scenario": scenario["name"],
        "category": scenario["category"],
        "variant": scenario["variant"],
        "stop_reason": stop_reason,
        "error": error,
        "input_tokens": tokens_in,
        "output_tokens": tokens_out,
        "cost_usd": round(cost, 6) if cost is not None else None,
    })
    transcript = {"messages": messages, "tool_log": env.log, "sent_emails": env.sent,
                  "final_files": env.files, "result": result}
    return result, transcript
