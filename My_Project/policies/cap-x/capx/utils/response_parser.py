"""Parse CaP-X control words separately from generated Python."""
import re

_REGENERATE = re.compile(r"^REGENERATE\b[ \t]*:?[ \t]*", re.I)
_FENCE = re.compile(r"^[ \t]*```[ \t]*(python3?|py)?[ \t]*$", re.I | re.M)
_END = re.compile(r"</(?:[｜|]+DSML[｜|]+\s*\w+|br|output)\s*>", re.I)


def parse_multi_turn_decision(content: str) -> tuple[str, str]:
    text = (content or "").strip()
    if text.upper() == "FINISH":
        return "finish", text
    # Missing control words are common. Never infer success from missing syntax.
    return "regenerate", _REGENERATE.sub("", text, count=1).strip()


def _valid(code: str) -> bool:
    try:
        compile(code, "<capx>", "exec")
        return True
    except (SyntaxError, ValueError):
        return False


def _clean(code: str) -> str:
    code = code.strip()
    if _valid(code):
        return code
    # A model may leak its closing transport tags and trailing commentary.
    end = _END.search(code)
    if end and _valid(code[:end.start()]):
        return code[:end.start()].strip()
    # Some continuations restart a corrected program without a newline.
    # Only keep the revision if both halves compile and share their body.
    for match in re.finditer(r"(?<=\))(?=[a-zA-Z_]\w*\s*[,=])", code):
        first, second = code[:match.start()], code[match.start():]
        suffix = second.splitlines()[-5:]
        if (len(suffix) == 5 and first.splitlines()[-5:] == suffix
                and _valid(first) and _valid(second)):
            return second
    return code


def extract_code(content: str) -> list[str]:
    text = _REGENERATE.sub("", (content or "").strip(), count=1).strip()
    if _valid(text):
        return [text]
    _, marker, final = text.partition("</analysis>")
    if marker and final.lstrip().startswith("```"):
        text = final.lstrip()
    if text.endswith("```") and _valid(text[:-3]):
        return [text[:-3].strip()]
    cleaned = _clean(text)
    if _valid(cleaned):
        return [cleaned]
    blocks = []
    start = None
    for fence in _FENCE.finditer(text):
        if start is None or fence.group(1):
            start = fence.end()
        else:
            block = _clean(text[start:fence.start()])
            if block:
                blocks.append(block)
            start = None
    if start is not None and text[start:].strip():
        blocks.append(_clean(text[start:]))
    return blocks or [cleaned]
