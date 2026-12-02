"""Applies search/replace edits from the patch and repair steps.

Models copy snippets almost, but not always exactly (indentation, trailing spaces). An edit
is applied when its `find` text matches exactly once, or failing that, exactly once with
whitespace runs treated as equivalent. Ambiguous or missing matches are reported, not guessed.
"""

import re
from dataclasses import dataclass, field

from app.agent.schemas import CodeEdit


@dataclass
class EditResult:
    code: str
    applied: list[CodeEdit] = field(default_factory=list)
    failed: list[tuple[CodeEdit, str]] = field(default_factory=list)  # (edit, why)


def _loose_pattern(snippet: str) -> re.Pattern[str]:
    tokens = snippet.split()
    return re.compile(r"\s+".join(re.escape(t) for t in tokens))


def apply_edits(code: str, edits: list[CodeEdit]) -> EditResult:
    result = EditResult(code=code)
    for edit in edits:
        find = edit.find
        if not find.strip():
            result.failed.append((edit, "empty find text"))
            continue
        count = result.code.count(find)
        if count == 1:
            result.code = result.code.replace(find, edit.replace, 1)
            result.applied.append(edit)
            continue
        if count > 1:
            result.failed.append((edit, f"find text matches {count} places"))
            continue
        matches = list(_loose_pattern(find).finditer(result.code))
        if len(matches) == 1:
            m = matches[0]
            result.code = result.code[: m.start()] + edit.replace + result.code[m.end() :]
            result.applied.append(edit)
        elif matches:
            result.failed.append((edit, f"find text matches {len(matches)} places"))
        else:
            result.failed.append((edit, "find text not found"))
    return result
