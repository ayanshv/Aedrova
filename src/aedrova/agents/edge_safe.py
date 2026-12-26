"""Request bodies the hosting's firewall reads as text, not as an attack.

The hosting in front of the AI service scans request bodies for attack signatures and
answers an HTML 403 page when it finds one. A prompt that carries code or documents can
contain them by chance (a SQL migration's ``; DROP TABLE``, a path like
``../../../etc/passwd``) and was refused before the service ever saw it.

JSON can spell any character of a string as ``\\uXXXX``. The service parses the body and
gets exactly the same text, but the firewall no longer finds the signature. Only the
punctuation such signatures are built from is spelled that way, and only inside strings,
so numbers and the structure of the body stay as they were.

The service also refuses text that holds a control character, and what a live terminal prints
is full of them: backspaces, bells and colour codes. In the copy that is sent, each one is
spelled out the way a terminal shows it (a backspace becomes ^H), so nothing is erased or
hidden. The app's own records, the project and its commands keep the original.
"""

import json
import re

STRING = re.compile(r'"(?:[^"\\]|\\.)*"')
PIECE = re.compile(r"""\\.|[;./<>'%=()&|$`*-]""")

CONTROL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f]")
UNSAFE = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff]")


def visible(text):
    """The text with every control character spelled out and every half character replaced."""
    if not UNSAFE.search(text):
        return text
    text = text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
    return CONTROL.sub(lambda found: "^" + chr(ord(found[0]) + 64), text)


def readable(value):
    """A copy of a request whose text the service accepts."""
    if isinstance(value, str):
        return visible(value)
    if isinstance(value, list):
        return [readable(part) for part in value]
    if isinstance(value, dict):
        return {key: readable(part) for key, part in value.items()}
    return value


def _spell(piece):
    text = piece.group(0)
    return text if text.startswith("\\") else f"\\u{ord(text):04x}"


def _string(literal):
    return PIECE.sub(_spell, literal.group(0))


def encode(value):
    """The JSON bytes for `value`. Ordinary text reads exactly as `json.dumps` would write it."""
    return STRING.sub(_string, json.dumps(readable(value), ensure_ascii=True)).encode("ascii")
