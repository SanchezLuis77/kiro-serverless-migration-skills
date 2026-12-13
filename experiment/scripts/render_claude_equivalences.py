"""
render_claude_equivalences.py: genera la vista `experiment/claude_gap_equivalences.md` a partir de
`experiment/claude_gap_equivalences.json` (Tabla_Equivalencias, R19.8 a R19.14, D-20).

Solo biblioteca estándar. La vista lleva la procedencia (informe, modelo, alcance, nota de la
numeración y nota del esfuerzo en horas), la tabla con las 18 filas y la marca de revisión de cada
una. No calcula ni añade ninguna cifra: el esfuerzo se copia como texto, tal como lo declara el
Informe_Claude, y no se suma.

La vista se escribe en UTF-8 sin BOM y con saltos de línea CRLF, como el resto de los archivos del
repositorio. No se edita a mano: se cambia el JSON y se vuelve a generar.

Uso (desde la raíz del repositorio):
    python experiment/scripts/render_claude_equivalences.py            # escribe la vista
    python experiment/scripts/render_claude_equivalences.py --check    # falla si la vista no coincide
"""
import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
JSON_PATH = REPO / "experiment" / "claude_gap_equivalences.json"
MD_PATH = REPO / "experiment" / "claude_gap_equivalences.md"

NO_EQUIVALENT = "sin_equivalente"

TABLE_HEADER = (
    "| CL | Sev. | Descripción (Informe_Claude) | Horas | Destino | Capa y causa raíz | Justificación | Revisión |"
)
TABLE_RULE = "|----|------|------------------------------|-------|---------|-------------------|---------------|----------|"


def _cell(value) -> str:
    """Texto de una celda de tabla: una sola línea, con `|` y `*` escapados."""
    text = " ".join(str(value).split())
    return text.replace("|", "\\|").replace("*", "\\*")


def _classification(row: dict) -> str:
    layer = f"Capa: `{row['layer']}`"
    if row.get("layer_justification"):
        layer += f" ({row['layer_justification'].rstrip('.')})"
    origin = (
        f"Heredadas de {row['maps_to']}"
        if row["maps_to"] != NO_EQUIVALENT
        else "Clasificadas aquí, sin destino en la Matriz_Brechas"
    )
    return f"{layer}<br>Causa raíz: `{row['root_cause']}`<br>{origin}"


def _row_line(row: dict) -> str:
    destination = f"`{row['maps_to']}`" if row["maps_to"] == NO_EQUIVALENT else row["maps_to"]
    cells = [
        row["id"],
        row["claude_severity"],
        row["description"],
        row["claude_effort_hours"],
        destination,
        _classification(row),
        row["justification"],
        row["revision"],
    ]
    return "| " + " | ".join(_cell(c) for c in cells) + " |"


def render_text(data: dict) -> str:
    """Devuelve la vista en Markdown con saltos de línea LF; `render_bytes` la pasa a CRLF."""
    source = data["source"]
    lines = [
        "# Tabla de equivalencias entre las brechas de Claude y la Matriz_Brechas",
        "",
        "Vista generada por `experiment/scripts/render_claude_equivalences.py` desde "
        "`experiment/claude_gap_equivalences.json`. No se edita a mano: se cambia el JSON y se "
        "vuelve a generar.",
        "",
        "## Procedencia",
        "",
        f"- **Fuente**: {source['report']}.",
        f"- **Modelo**: {source['model']}.",
        f"- **Alcance**: {source['scope']}.",
        f"- **Numeración**: {source['numbering_note']}.",
        f"- **Matriz de destino**: `{data['target_matrix']}`. Conserva sus 14 brechas GAP-01 a GAP-14; "
        "esta tabla no añade brechas al catálogo.",
        f"- **Esfuerzo**: {data['effort_note']}",
        "- **Revisión**: cada asignación es una propuesta del agente. El investigador puede cambiar un "
        f"destino o pasarlo a `{NO_EQUIVALENT}` si la coincidencia no le parece clara; para ello edita el "
        "JSON y regenera esta vista.",
        "",
        "## Tabla",
        "",
        TABLE_HEADER,
        TABLE_RULE,
    ]
    lines.extend(_row_line(row) for row in data["equivalences"])
    return "\n".join(lines) + "\n"


def render_bytes(data: dict) -> bytes:
    """Vista en UTF-8 sin BOM con saltos de línea CRLF."""
    return render_text(data).replace("\n", "\r\n").encode("utf-8")


def load_data(path: Path = JSON_PATH) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Genera la vista Markdown de la Tabla_Equivalencias.")
    parser.add_argument("--check", action="store_true", help="no escribe; falla si la vista no coincide con el JSON")
    args = parser.parse_args(argv)

    expected = render_bytes(load_data())
    if args.check:
        current = MD_PATH.read_bytes() if MD_PATH.exists() else b""
        if current != expected:
            print(f"{MD_PATH.name} no coincide con {JSON_PATH.name}: regenerar sin --check", file=sys.stderr)
            return 1
        print(f"{MD_PATH.name} coincide con {JSON_PATH.name}")
        return 0

    MD_PATH.write_bytes(expected)
    print(f"escrito {MD_PATH.relative_to(REPO).as_posix()} ({len(expected)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
