"""Step 6 agent loop.

Sends the goal and history to the model, runs any tool it requests, returns the result, and
repeats until the model finishes or the step limit is reached. Every tool call is logged to
the audit log. When confidence is low or rules conflict, ask_owner marks the run as waiting
for the owner; the agent never produces a confident answer in that state.
"""
import json
import os
from dataclasses import dataclass, field

from src import db
from src.agent import figures
from src.agent.prompts import DEFAULT_GOAL, SYSTEM_PROMPT, language_line
from src.agent.tools import TOOLS, Toolbox, flagged_items
from src.categorize.model import ModelUnavailable

AGENT_MODEL = "claude-sonnet-5-5"
FALLBACK_MODEL = "claude-haiku-5-5"
STEP_LIMIT = 10
FALLBACK_STEP_LIMIT = 6


@dataclass
class Reply:
    stop_reason: str
    blocks: list = field(default_factory=list)


class AnthropicAgentModel:
    """Tool-use calls to Anthropic. Falls back to Haiku if the main model is not available."""

    def __init__(self, model=AGENT_MODEL, fallback=FALLBACK_MODEL, max_tokens=4000):
        self.model, self.fallback, self.max_tokens = model, fallback, max_tokens
        self.using_fallback = False
        self._client = None

    def _get_client(self):
        if self._client is None:
            key = os.environ.get("ANTHROPIC_API_KEY")
            if not key:
                raise ModelUnavailable("ANTHROPIC_API_KEY is not set in the environment.")
            import anthropic
            self._client = anthropic.Anthropic(api_key=key)
        return self._client

    def step(self, system, tools, messages):
        client = self._get_client()
        model = self.fallback if self.using_fallback else self.model
        try:
            raw = client.messages.create(model=model, max_tokens=self.max_tokens,
                                         system=system, tools=tools, messages=messages)
        except Exception as err:
            if type(err).__name__ == "NotFoundError" and not self.using_fallback:
                self.using_fallback = True
                return self.step(system, tools, messages)
            raise ModelUnavailable("%s: %s" % (type(err).__name__, err)) from err
        blocks = []
        for b in raw.content:
            if b.type == "text":
                blocks.append({"type": "text", "text": b.text})
            elif b.type == "tool_use":
                blocks.append({"type": "tool_use", "id": b.id, "name": b.name, "input": b.input})
        return Reply(raw.stop_reason, blocks)


class ScriptedAgentModel:
    """Plays back prepared replies (used by tests). Each reply is a Reply or a callable."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.seen_messages = []
        self.systems = []

    def step(self, system, tools, messages):
        self.systems.append(system)
        self.seen_messages.append(list(messages))
        if not self.replies:
            raise ModelUnavailable("ScriptedAgentModel has no reply queued.")
        reply = self.replies.pop(0)
        return reply(messages) if callable(reply) else reply


def tool_use(call_id, name, **args):
    return {"type": "tool_use", "id": call_id, "name": name, "input": args}


def run_agent(conn, model=None, goal=DEFAULT_GOAL, step_limit=None, categorizer_model=None,
              bank=None, actor="agent", lang="en"):
    model = model if model is not None else AnthropicAgentModel()
    if step_limit is None:
        step_limit = STEP_LIMIT
    box = Toolbox(conn, categorizer_model=categorizer_model, bank=bank, actor=actor)
    db.append_audit(conn, actor, "agent.run.start", None, {"goal": goal, "step_limit": step_limit, "lang": lang})
    system = SYSTEM_PROMPT + language_line(lang)
    messages = [{"role": "user", "content": goal}]
    status, summary, steps = "step_limit", "", 0
    while steps < step_limit:
        steps += 1
        if getattr(model, "using_fallback", False):
            step_limit = min(step_limit, FALLBACK_STEP_LIMIT)
        reply = model.step(system, TOOLS, messages)
        messages.append({"role": "assistant", "content": reply.blocks})
        calls = [b for b in reply.blocks if b["type"] == "tool_use"]
        text = "\n".join(b["text"] for b in reply.blocks if b["type"] == "text").strip()
        if not calls:
            status, summary = ("waiting_for_owner" if box.waiting_for_owner else "done"), text
            break
        results = []
        for c in calls:
            result, error = box.call(c["name"], c["input"])
            results.append({"type": "tool_result", "tool_use_id": c["id"],
                            "content": json.dumps(result, ensure_ascii=False, default=str),
                            "is_error": error is not None})
        messages.append({"role": "user", "content": results})
    if status == "step_limit":
        summary = ("Stopped at the step limit (%d steps) before the agent finished. Review the "
                   "flagged items and run the check again." % step_limit)
    unsupported = figures.unsupported_figures(summary, box.seen) if status != "step_limit" else []
    result = {
        "status": status,
        "summary": summary,
        "steps": steps,
        "tool_calls": [c["tool"] for c in box.calls],
        "tool_errors": [c for c in box.calls if c["error"]],
        "flagged": flagged_items(conn),
        "waiting_for_owner": box.waiting_for_owner,
        "questions": box.questions,
        "drafts": db.list_drafts(conn),
        "unsupported_figures_in_summary": unsupported,
    }
    db.append_audit(conn, actor, "agent.run.end", None, {
        "status": status, "steps": steps, "tool_calls": result["tool_calls"],
        "flagged_items": len(result["flagged"]), "unsupported_figures": unsupported})
    return result
