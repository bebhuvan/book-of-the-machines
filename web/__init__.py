"""Swiss Minimalist Static Web Monograph Compiler for The Book of the Machines."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from web.compiler import build_web_monograph as build_web_monograph

__all__ = ["build_web_monograph"]


def __getattr__(name: str) -> Any:
    if name == "build_web_monograph":
        from web.compiler import build_web_monograph

        return build_web_monograph
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
