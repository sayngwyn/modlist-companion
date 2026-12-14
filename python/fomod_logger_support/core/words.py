"""The English text of sentences that core code builds, and the way a caller swaps in another language.

Core code never imports the translation layer (it is logic and data, tested in English). A function that builds a
sentence a person reads takes ``trf`` and ``trn`` arguments with the same shape as ``i18n.trf`` / ``i18n.trn`` and
defaults them to these, which give the English text unchanged. The window and the plugin pass the real ones.
Calls keep their English text as plain string literals, so the catalog extractor lists them for the translators.
"""

from __future__ import annotations

from typing import Any, Protocol


class Trf(Protocol):
    def __call__(self, source: str, context: str = "", /, **values: Any) -> str: ...


class Trn(Protocol):
    def __call__(self, count: int, one: str, other: str, context: str = "", /, **values: Any) -> str: ...


def english_trf(source: str, context: str = "", /, **values: Any) -> str:
    return source.format(**values)


def english_trn(count: int, one: str, other: str, context: str = "", /, **values: Any) -> str:
    return (one if count == 1 else other).format(n=count, **values)
