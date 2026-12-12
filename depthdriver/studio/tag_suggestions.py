"""Tag suggestions, split out of studio/backend.py (#680): the
suggester behind the subject page's tag proposals (question 42) —
the machine's local model is asked for tags for one subject, and a
person accepts or not; the asking itself writes nothing.

The methods live on TagSuggestionsMixin and Backend composes it, so
the routes meet them exactly where they always did. Both names the
methods read come from depthdriver.data.suggest, their true home —
backend.py's import of them went with the move, since this section
was their only reader there. Practice mode's SimBackend still
overrides tag_ask with its deterministic fake, exactly as before.
"""

from __future__ import annotations

from depthdriver.data.suggest import ollama_ask, suggest_tags as data_suggest_tags


class TagSuggestionsMixin:
    """The tag-suggestions surface of the studio backend, held as a
    mixin so backend.py stays the one façade (Backend, ApiError,
    NotWired) while this surface's methods live in their own module,
    unchanged."""

    def tag_ask(self):
        """The suggester for this backend: the machine's local model (Ollama).
        Practice mode overrides this with the deterministic fake — no model runs."""
        return ollama_ask(self.host)

    def suggest_tags(self, type_id: str, sid: str) -> dict:
        """Tags the local model proposes for one subject, for a person to accept.
        Nothing is written; accepting saves through the data layer like any edit."""
        return data_suggest_tags(self.store, type_id, sid, self.tag_ask())
