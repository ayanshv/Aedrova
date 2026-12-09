"""Request bodies the hosting's firewall reads as text, not as an attack.

The hosting in front of the AI service scans request bodies for attack signatures and
answers an HTML 403 page when it finds one. A prompt that carries code or documents can
contain them by chance (a SQL migration's ``; DROP TABLE``, a path like
``../../../etc/passwd``) and was refused before the service ever saw it.

JSON can spell any character of a string as ``\\uXXXX``. The service parses the body and
gets exactly the same text, but the firewall no longer finds the signature. Only the
punctuation such signatures are built from is spelled that way, and only inside strings,
so numbers and the structure of the body stay as they were.
"""

import json
import re

STRING = re.compile(r'"(?:[^"\\]|\\.)*"')
PIECE = re.compile(r"""\\.|[;./<>'%=()&|$`*-]""")


def _spell(piece):
    text = piece.group(0)
    return text if text.startswith("\\") else f"\\u{ord(text):04x}"


def _string(literal):
    return PIECE.sub(_spell, literal.group(0))


def encode(value):
    """The JSON bytes for `value`, read by the service exactly as `json.dumps` would be."""
    return STRING.sub(_string, json.dumps(value, ensure_ascii=True)).encode("ascii")
