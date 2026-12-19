"""Canon: the append-only source narration log and everything that indexes it (round 14).

log.py        NarrationLog (hash-chained JSONL, ids s<session>.t<turn>, verify, render)
importers.py  Claude Code JSONL / chat .md / .txt -> utterances (deduped)
index.py      FTS5 paragraph index (derived) + recall
ledger.py     open business (offers, promises, debts) citing narration ids
ops.py        Canon: recall, retcon, dossier, canon pack, check-draft, ideate, extraction, audit
capture.py    hook capture + the `capture` sweeper
hooks.py      canon parts of the Claude Code hooks (capture, errata, injection, compaction, guard)
bootstrap.py  `narr bootstrap` migration
cli.py        commands
"""
from .log import NarrationLog  # noqa: F401
from .ops import Canon  # noqa: F401
