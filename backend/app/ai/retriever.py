"""Pick the tables relevant to a question.

Small schemas are sent whole. Larger ones use vector search (pgvector) when embeddings
exist, otherwise lexical matching. Either way the selection is then expanded along the
foreign-key graph so the tables needed to JOIN the hits are included.
"""

from __future__ import annotations

import logging
import re
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from app.connectors.base import SchemaSnapshot, TableInfo

logger = logging.getLogger(__name__)

TableKey = tuple[str, str]  # (schema, name)
VectorSearch = Callable[[str, int], Awaitable[list[TableKey]]]

_WORD = re.compile(r"[a-z0-9]+")
_STOPWORDS = {
    "the",
    "a",
    "an",
    "of",
    "in",
    "on",
    "for",
    "to",
    "by",
    "and",
    "or",
    "with",
    "per",
    "is",
    "are",
    "was",
    "were",
    "what",
    "which",
    "who",
    "how",
    "many",
    "much",
    "show",
    "list",
    "me",
    "give",
    "find",
    "top",
    "most",
    "each",
    "all",
    "from",
    "that",
    "have",
    "has",
    "do",
    "does",
    "their",
    "its",
    "than",
    "more",
    "less",
    "number",
    "count",
    "total",
    "average",
    "sum",
}


@dataclass(frozen=True)
class Retrieval:
    tables: list[TableInfo]
    method: str  # full | vector | lexical
    matched: int  # tables found directly, before foreign-key expansion


class SchemaRetriever:
    def __init__(
        self,
        snapshot: SchemaSnapshot,
        *,
        top_k: int,
        full_schema_max_tables: int,
        vector_search: VectorSearch | None = None,
    ) -> None:
        self.snapshot = snapshot
        self.top_k = top_k
        self.full_schema_max_tables = full_schema_max_tables
        self.vector_search = vector_search
        self._by_key = {(t.schema, t.name): t for t in snapshot.tables}

    async def retrieve(self, question: str) -> Retrieval:
        if len(self.snapshot.tables) <= self.full_schema_max_tables:
            return Retrieval(self.snapshot.tables, "full", len(self.snapshot.tables))

        method = "lexical"
        hits: list[TableKey] = []
        if self.vector_search is not None:
            try:
                hits = [k for k in await self.vector_search(question, self.top_k) if k in self._by_key]
            except Exception:  # embeddings service down: degrade to lexical, don't fail the question
                logger.warning("Vector search failed; using lexical retrieval", exc_info=True)
                hits = []
            method = "vector" if hits else method
        if not hits:
            hits = self.lexical(question, self.top_k)
        if not hits:  # nothing matched at all: fall back to the most connected tables
            hits = self._most_connected(self.top_k)

        expanded = self.expand_join_paths(hits, max_tables=self.top_k * 2)
        return Retrieval([self._by_key[k] for k in expanded], method, len(hits))

    def lexical(self, question: str, k: int) -> list[TableKey]:
        terms = {_stem(w) for w in _WORD.findall(question.lower()) if w not in _STOPWORDS}
        if not terms:
            return []
        scored: list[tuple[float, TableKey]] = []
        for t in self.snapshot.tables:
            name_tokens = {_stem(w) for w in _WORD.findall(t.name.lower())}
            col_tokens = {_stem(w) for c in t.columns for w in _WORD.findall(c.name.lower())}
            desc_tokens = {_stem(w) for w in _WORD.findall((t.description or "").lower())}
            score = 3 * len(terms & name_tokens) + len(terms & col_tokens) + len(terms & desc_tokens)
            if score:
                scored.append((score, (t.schema, t.name)))
        scored.sort(key=lambda s: (-s[0], s[1]))
        return [key for _, key in scored[:k]]

    def expand_join_paths(self, hits: list[TableKey], *, max_tables: int) -> list[TableKey]:
        """Add the tables on the shortest FK path between each pair of hits."""
        graph = self._graph()
        result = list(dict.fromkeys(hits))
        for i, a in enumerate(hits):
            for b in hits[i + 1 :]:
                for node in _shortest_path(graph, a, b):
                    if node not in result:
                        if len(result) >= max_tables:
                            return result
                        result.append(node)
        return result

    def _graph(self) -> dict[TableKey, set[TableKey]]:
        graph: dict[TableKey, set[TableKey]] = {k: set() for k in self._by_key}
        for r in self.snapshot.relations:
            a, b = (r.from_schema, r.from_table), (r.to_schema, r.to_table)
            if a in graph and b in graph and a != b:
                graph[a].add(b)
                graph[b].add(a)
        return graph

    def _most_connected(self, k: int) -> list[TableKey]:
        graph = self._graph()
        return sorted(graph, key=lambda key: (-len(graph[key]), key))[:k]


def _stem(word: str) -> str:
    """Tiny plural folding so 'customers' matches 'customer' and 'invoices' 'invoice'."""
    for suffix, repl in (("ies", "y"), ("ses", "s"), ("s", "")):
        if word.endswith(suffix) and len(word) > len(suffix) + 2:
            return word[: -len(suffix)] + repl
    return word


def _shortest_path(graph: dict[TableKey, set[TableKey]], start: TableKey, goal: TableKey) -> list[TableKey]:
    if start == goal:
        return [start]
    previous: dict[TableKey, TableKey | None] = {start: None}
    queue = deque([start])
    while queue:
        node = queue.popleft()
        for nxt in graph.get(node, ()):
            if nxt not in previous:
                previous[nxt] = node
                if nxt == goal:
                    path = [goal]
                    while previous[path[-1]] is not None:
                        path.append(previous[path[-1]])  # type: ignore[arg-type]
                    return path[::-1]
                queue.append(nxt)
    return []
