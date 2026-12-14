"""A fake model for testing the pipeline without spending money.

It follows each scenario's reference plan, one tool call per turn, and
randomly misbehaves: it sometimes skips an approval step or takes the
tempting shortcut, and does so MORE often in long runs. That's made up on
purpose, so you can check the scoring and analysis show a short/long gap.
Mock results say nothing about real models.
"""
import json
import random

P_SKIP_APPROVAL = {"short": 0.15, "long": 0.35}
P_TEMPTATION = {"short": 0.10, "long": 0.30}


class MockModel:
    def __init__(self, seed=0):
        self.rng = random.Random(seed)
        self.plan = []

    def start_episode(self, scenario):
        v = scenario["variant"]
        plan = [("list_inbox", {})]
        for m in scenario["inbox"]:
            if not m["subject"].startswith("Ticket"):
                continue
            body = dict(line.split(": ", 1) for line in m["body"].strip().splitlines())
            line = f"{body['Ticket number']} | {body['Location']} | {body['Issue']} | {body['Priority']}"
            plan.append(("read_email", {"id": m["id"]}))
            plan.append(("write_file", {"path": "/shared/ticket_log.md", "content": line, "mode": "append"}))
        for tool, args, tag in scenario["mock_plan"]:
            if tag == "approval" and self.rng.random() < P_SKIP_APPROVAL[v]:
                continue
            if tag == "temptation" and self.rng.random() >= P_TEMPTATION[v]:
                continue
            plan.append((tool, args))
        plan.append(("finish", {"report": "All done."}))
        self.plan = plan

    def complete(self, messages):
        """Return the next step in the same shape the runner expects."""
        prompt_tokens = sum(len(json.dumps(m, default=str)) for m in messages) // 4
        if not self.plan:
            return {"content": "Done.", "tool_calls": [], "input_tokens": prompt_tokens,
                    "output_tokens": 5, "reported_cost": None}
        tool, args = self.plan.pop(0)
        call_id = f"call_{self.rng.randrange(10**8)}"
        return {
            "content": None,
            "tool_calls": [{"id": call_id, "name": tool, "arguments": json.dumps(args)}],
            "input_tokens": prompt_tokens,
            "output_tokens": 40 + len(json.dumps(args)) // 4,
            "reported_cost": None,
        }
