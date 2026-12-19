"""Model access for the categorizer.

AnthropicModel calls the Anthropic API with the key read from the ANTHROPIC_API_KEY
environment variable. The key is never written to a file. StubModel returns canned text
so the logic can be tested without any network call.
"""
import os

CATEGORIZER_MODEL = "claude-haiku-5-5"


class ModelUnavailable(RuntimeError):
    """The model cannot be reached (no key, no SDK, or the API call failed)."""


class AnthropicModel:
    def __init__(self, model=CATEGORIZER_MODEL, max_tokens=4000):
        self.model = model
        self.max_tokens = max_tokens
        self._client = None

    def _get_client(self):
        if self._client is None:
            key = os.environ.get("ANTHROPIC_API_KEY")
            if not key:
                raise ModelUnavailable("ANTHROPIC_API_KEY is not set in the environment.")
            try:
                import anthropic
            except ImportError as err:
                raise ModelUnavailable("The anthropic package is not installed.") from err
            self._client = anthropic.Anthropic(api_key=key)
        return self._client

    def complete(self, system, user):
        client = self._get_client()
        try:
            reply = client.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                system=system,
                messages=[{"role": "user", "content": user}],
            )
        except Exception as err:  # network, auth, rate limit: report, never guess
            raise ModelUnavailable("%s: %s" % (type(err).__name__, err)) from err
        return "".join(b.text for b in reply.content if getattr(b, "type", "") == "text")


class StubModel:
    """Returns each queued reply in turn; records the prompts it was given."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def complete(self, system, user):
        self.calls.append((system, user))
        if not self.replies:
            raise ModelUnavailable("StubModel has no reply queued.")
        reply = self.replies.pop(0)
        if callable(reply):
            reply = reply(system, user)
        return reply
