import re

_FENCE = re.compile(r"```(?:tsx|jsx|typescript|ts|javascript|js)?[ \t]*\n(.*?)```", re.DOTALL)
_OPEN_FENCE = re.compile(r"```(?:tsx|jsx|typescript|ts|javascript|js)?[ \t]*\n(.*)", re.DOTALL)


class CodeExtractionError(ValueError):
    pass


def extract_code(text: str) -> str:
    """Returns the code from the model's answer: the longest fenced block, or the whole text."""
    blocks = _FENCE.findall(text)
    if blocks:
        code = max(blocks, key=len)
    elif match := _OPEN_FENCE.search(text):  # fence never closed
        code = match.group(1)
    else:
        code = text
    code = code.strip()
    if "export default" not in code:
        raise CodeExtractionError("The generated code has no default export (App component).")
    return code + "\n"
