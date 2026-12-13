"""
markdown_text.py: lectura de secciones de Markdown para las pruebas transversales.

Lo usan `test_docs_match_outputs.py` (sección «Output generado» de `SKILL.md` y `README.md`) y
`test_spec_per_skill.py` (sección «Relación con Kiro» de `design.md`). Sus pruebas están en
`test_docs_match_outputs.py`.
"""
import re
import unicodedata
from typing import List, Tuple

_FENCE = re.compile(r"^\s*(```|~~~)")
_HEADING = re.compile(r"^(#{1,6})\s+(\S.*?)\s*$")


def is_fence(line: str) -> bool:
    """True si la línea abre o cierra un bloque de código (``` o ~~~)."""
    return _FENCE.match(line) is not None


def fold(text: str) -> str:
    """Minúsculas y sin acentos, para comparar títulos y frases."""
    decomposed = unicodedata.normalize("NFD", text.casefold())
    return "".join(char for char in decomposed if unicodedata.category(char) != "Mn")


def title_matches(title: str, pattern: str) -> bool:
    """El título, sin acentos ni mayúsculas ni adornos (emojis, signos), cumple la expresión completa."""
    plain = re.sub(r"^[\W_]+|[\W_]+$", "", fold(title))
    return re.fullmatch(pattern, plain) is not None


def markdown_sections(markdown: str, title_pattern: str) -> List[str]:
    """
    Cuerpos de las secciones cuyo título cumple `title_pattern` (expresión sobre el título sin
    acentos ni mayúsculas). Una sección llega hasta el siguiente encabezado del mismo nivel o
    superior, así que incluye sus subsecciones. Las líneas `#` dentro de bloques de código no
    son encabezados.
    """
    lines = markdown.replace("\r\n", "\n").split("\n")
    in_fence = False
    headings: List[Tuple[int, int, str]] = []
    for index, line in enumerate(lines):
        if is_fence(line):
            in_fence = not in_fence
        elif not in_fence:
            match = _HEADING.match(line)
            if match:
                headings.append((index, len(match.group(1)), match.group(2)))

    bodies = []
    for position, (start, level, title) in enumerate(headings):
        if not title_matches(title, title_pattern):
            continue
        end = next((later for later, later_level, _ in headings[position + 1:] if later_level <= level), len(lines))
        bodies.append("\n".join(lines[start + 1:end]))
    return bodies
