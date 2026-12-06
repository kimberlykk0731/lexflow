"""Tool layer: statute search, version lookup, arithmetic and rule analysis.

Tools are declared once in a :class:`ToolRegistry` (name, argument schema,
handler, cacheability) instead of an ``if name == ...`` chain.  Arguments are
validated *before* the handler runs, so a typo becomes a structured
``invalid_args`` error rather than an uncaught ``TypeError``.  Every call is
still cached with an explicit fact-dependency list, but the cache is scoped to
one session.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Callable

from . import rules
from .config import Budget, BudgetExceeded
from .corpus import StatuteCorpus
from .memory import CaseState, MemoryStore

__all__ = ["BudgetExceeded", "ToolBox", "ToolCall", "ToolError", "ToolRegistry", "ToolSpec"]


class ToolError(Exception):
    """A structured tool failure (unknown tool or invalid arguments)."""

    def __init__(self, code: str, tool: str, detail: str = ""):
        self.code = code
        self.tool = tool
        self.detail = detail
        super().__init__(f"{code}: {tool}" + (f" ({detail})" if detail else ""))


@dataclass(frozen=True)
class ToolSpec:
    name: str
    handler: Callable[..., dict]
    required: tuple[str, ...]
    optional: tuple[str, ...] = ()
    cacheable: bool = True
    deps: tuple[str, ...] = ()

    @property
    def args(self) -> tuple[str, ...]:
        return self.required + self.optional


class ToolRegistry:
    """Declarative tool table with start-up validation and argument checks."""

    def __init__(self) -> None:
        self._specs: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        if not spec.name or not callable(spec.handler):
            raise ValueError("tool needs a name and a callable handler")
        if spec.name in self._specs:
            raise ValueError(f"duplicate tool: {spec.name}")
        overlap = set(spec.required) & set(spec.optional)
        if overlap:
            raise ValueError(f"tool {spec.name} lists args twice: {sorted(overlap)}")
        self._specs[spec.name] = spec

    def get(self, name: str) -> ToolSpec:
        spec = self._specs.get(name)
        if spec is None:
            raise ToolError("unknown_tool", name, f"available: {','.join(sorted(self._specs))}")
        return spec

    def validate_args(self, spec: ToolSpec, args: dict) -> None:
        if not isinstance(args, dict):
            raise ToolError("invalid_args", spec.name, "arguments must be a mapping")
        missing = [key for key in spec.required if key not in args]
        extra = [key for key in args if key not in spec.args]
        if missing or extra:
            parts = []
            if missing:
                parts.append("missing " + ",".join(missing))
            if extra:
                parts.append("unexpected " + ",".join(extra))
            raise ToolError("invalid_args", spec.name, "; ".join(parts))

    def names(self) -> list[str]:
        return sorted(self._specs)

    def specs(self) -> dict[str, ToolSpec]:
        return dict(self._specs)


@dataclass
class ToolCall:
    name: str
    args: dict
    cached: bool
    ok: bool
    elapsed_ms: float
    evidence_ids: list[str]
    error: str = ""
    error_code: str = ""

    def to_dict(self) -> dict:
        return self.__dict__.copy()


class ToolBox:
    def __init__(self, corpus: StatuteCorpus, store: MemoryStore, state: CaseState,
                 budget: Budget | None = None):
        self.corpus = corpus
        self.store = store
        self.state = state
        self.budget = budget or Budget()
        self.calls: list[ToolCall] = []
        self.n_executed = 0
        self.n_cached = 0
        self.n_miss = 0
        self.registry = self._build_registry()

    def _build_registry(self) -> ToolRegistry:
        registry = ToolRegistry()
        for spec in (
            ToolSpec("search_statute", self._search_statute, ("query",),
                     ("as_of", "law_hints", "k")),
            ToolSpec("get_article", self._get_article, ("article_id",)),
            ToolSpec("check_limitation", self._check_limitation, ("case_type", "anchor"),
                     ("today",)),
            ToolSpec("compute_compensation", self._compute_compensation, ("facts",),
                     ("pay_type", "extra_notice")),
            ToolSpec("analyse", self._analyse, ("case_type", "facts"),
                     ("today", "revision")),
            ToolSpec("analyse_many", self._analyse_many, ("claims", "facts"),
                     ("today", "revision")),
            ToolSpec("read_document", self._read_document, ("text",), cacheable=False),
            ToolSpec("statute_versions", self._statute_versions, ("law_id", "article_no")),
        ):
            registry.register(spec)
        return registry

    def call(self, name: str, args: dict, deps: list[str] | None = None) -> dict:
        deps = deps or []
        try:
            spec = self.registry.get(name)
            self.registry.validate_args(spec, args)
        except ToolError as exc:
            self.calls.append(ToolCall(name, args if isinstance(args, dict) else {}, False,
                                       False, 0.0, [], str(exc), exc.code))
            return {"ok": False, "error": str(exc), "error_code": exc.code, "cached": False}

        key = self.store.cache_key(name, args, deps, self.state)
        started = time.perf_counter()
        cached = self.store.cache_get(key, self.state) if spec.cacheable else None
        if spec.cacheable and cached is None:
            self.n_miss += 1
        if cached is not None:
            self.n_cached += 1
            self.calls.append(ToolCall(name, args, True, True, 0.0,
                                       cached.get("evidence_ids", [])))
            return {**cached, "cached": True}

        if self.n_executed >= self.budget.max_tool_calls:
            raise BudgetExceeded("tool_calls", self.budget.max_tool_calls, name)
        try:
            result = spec.handler(**args)
        except Exception as exc:  # a failing tool must not crash the consultation
            elapsed = round((time.perf_counter() - started) * 1000, 2)
            self.calls.append(ToolCall(name, args, False, False, elapsed, [],
                                       f"{type(exc).__name__}: {exc}", "tool_error"))
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}",
                    "error_code": "tool_error", "cached": False}
        self.n_executed += 1
        elapsed = round((time.perf_counter() - started) * 1000, 2)
        result["cached"] = False
        if spec.cacheable:
            self.store.cache_set(key, name, result, deps, self.state,
                                 ttl=self.budget.cache_ttl_seconds)
        self.calls.append(ToolCall(name, args, False, True, elapsed,
                                   result.get("evidence_ids", [])))
        return result

    # ------------------------------------------------------------- tools
    def _search_statute(self, query: str, as_of: str | None = None,
                        law_hints: list[str] | None = None, k: int = 5) -> dict:
        hits = self.corpus.search(query, as_of=as_of, law_ids=law_hints, k=k)
        return {"ok": True, "query": query, "as_of": as_of,
                "results": hits, "evidence_ids": [h["id"] for h in hits]}

    def _get_article(self, article_id: str) -> dict:
        art = self.corpus.get(article_id)
        if not art:
            return {"ok": False, "error": f"article not found: {article_id}"}
        return {"ok": True, "article": art.to_dict(), "evidence_ids": [art.id]}

    def _statute_versions(self, law_id: str, article_no: str) -> dict:
        versions = self.corpus.versions(law_id, article_no)
        return {"ok": True, "versions": [v.to_dict() for v in versions],
                "evidence_ids": [v.id for v in versions]}

    def _check_limitation(self, case_type: str, anchor: str, today: str | None = None) -> dict:
        res = rules.check_limitation(case_type, anchor, today)
        return {"ok": res.get("ok", False), "data": res,
                "evidence_ids": [res["basis"]] if res.get("basis") else []}

    def _compute_compensation(self, facts: dict, pay_type: str = "N",
                              extra_notice: bool = False) -> dict:
        res = rules.compute_compensation(facts, pay_type, extra_notice)
        return {"ok": res.get("ok", False), "data": res,
                "evidence_ids": res.get("cites", [])}

    def _analyse(self, case_type: str, facts: dict, today: str | None = None,
                 revision: int = 0) -> dict:
        analysis = rules.analyse(case_type, facts, today, revision)
        cites: list[str] = []
        for f in analysis.findings:
            cites.extend(f.cites)
        return {"ok": True, "analysis": analysis.to_dict(),
                "evidence_ids": list(dict.fromkeys(cites))}

    def _analyse_many(self, claims: list[str], facts: dict, today: str | None = None,
                      revision: int = 0) -> dict:
        analysis = rules.analyse_many(claims, facts, today, revision)
        cites: list[str] = []
        for f in analysis.findings:
            cites.extend(f.cites)
        return {"ok": True, "analysis": analysis.to_dict(),
                "evidence_ids": list(dict.fromkeys(cites))}

    def _read_document(self, text: str) -> dict:
        dates = re.findall(r"(\d{4})\s*[年\-/.]\s*(\d{1,2})\s*[月\-/.]?\s*(\d{1,2})?", text)
        amounts = re.findall(r"([\d,，]+(?:\.\d+)?)\s*元", text)
        keywords = [k for k in ("解除", "辞退", "违纪", "规章制度", "公示", "工会", "赔偿",
                                "补偿", "仲裁", "保险", "伤残", "事故") if k in text]
        return {"ok": True, "dates": dates, "amounts": amounts,
                "keywords": keywords, "evidence_ids": []}

    # ------------------------------------------------------------- summary
    def summary(self) -> dict:
        return {
            "executed": self.n_executed,
            "cached": self.n_cached,
            "missed": self.n_miss,
            "total": self.n_executed + self.n_cached,
            "calls": [c.to_dict() for c in self.calls],
        }
