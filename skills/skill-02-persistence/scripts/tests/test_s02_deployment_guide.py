"""
test_s02_deployment_guide.py: DEPLOYMENT_GUIDE.md del Skill 02 (C02.4; R7.5, R28.3, R28.4, R28.5, R27.1, R28.2 y la
exclusión ALC-X de migración de datos en producción; D-16 y D-18 de design.md).

El generador se ejecuta como subproceso sobre el Manifiesto versionado del Monolito_Referencia
(`monolith/migration-manifest.json`) y sobre `monolith/`, con la salida en un directorio temporal, y se analiza la
guía que escribe. Se prueba contra el DISEÑO (design.md, C02.4, `generate_deployment_guide`), no contra el texto actual.

Qué exige la guía (cada punto es una o más pruebas):

  R28.3  Ninguna sentencia de IAM permite `rds-db:connect` (el RDS Proxy se crea con `IAMAuth: DISABLED`). La guía concede
         `secretsmanager:GetSecretValue` sobre el ARN concreto del secreto: un ARN, una referencia al secreto
         (`!ImportValue <ENTORNO>-DBSecretArn`, `!Ref`, `!GetAtt`) o un marcador (`<DBSecretArn>`), nunca `*`. Todo otro
         `Resource: '*'` debe figurar en `skills/_test_support/iam_no_resource_level.json`.
  R7.5   Documenta, en bloques de código, `alembic upgrade head` y `alembic downgrade -1` (sintaxis exacta; se admite
         `-c <ini>` entre `alembic` y el subcomando). `downgrade -1` es el comando EN LÍNEA: en modo `--sql` Alembic exige un
         rango (`downgrade head:base --sql`), que la guía solo puede presentar como vista previa. El capítulo (encabezado de
         nivel 1 o 2) que contiene los comandos indica que se ejecutan desde un equipo con acceso a la VPC (bastión, VPN,
         red privada...) y asigna `DATABASE_URL` (PostgreSQL) al punto de enlace del RDS Proxy o del clúster.
  ALC-X  Una sección con «datos» en el título describe el procedimiento MANUAL (exportar de SQLite, cargar en PostgreSQL)
         como RECOMENDACIÓN, y la guía declara que el Skill no mueve datos. Por ejemplo: «El Skill no mueve datos de
         producción». El generador tampoco escribe archivos de datos (CSV, bases SQLite, dumps, `.sql` con INSERT).
  R28.4  La guía contiene `policy.PROFESSIONAL_REVIEW_PHRASE`.
  R28.5  La guía contiene `policy.PROPRIETARY_DEPENDENCY_PHRASE`.
  R27.1  Dos ejecuciones con las mismas opciones dan una guía idéntica salvo las líneas que EMPIEZAN por
         `Fecha de generación:` (D-16; `test_determinism.py`). Una línea `**Fecha de generación:** ...` no empieza por ese
         prefijo y no se ignora.
  R28.2  En los bloques de código de la guía, la región de AWS es un marcador (`<REGION>`, `$AWS_REGION`...), no hay
         identificadores de cuenta (12 dígitos) y el valor de `EnvironmentName=` es un marcador o una variable. El diseño
         (C02.4 y R28.2) exige parámetros para el entorno y ninguna región ni cuenta fijas; no se comprueban los nombres de
         pila ni de exportación, ni el texto fuera de los bloques de código (por ejemplo, el encabezado de costos).

No se prueba aquí la versión del motor (`EngineVersion`): es un tema de las plantillas y de MET-3.

Los analizadores de la guía tienen controles (`test_control_*`): aceptan una guía mínima que cumple el diseño y rechazan una
variante por cada criterio. Un analizador que nunca marcara nada haría pasar en vacío las pruebas de la guía real. Los
controles no dependen del Skill y pasan desde el principio.

Reutiliza `_test_support`: `policy` (frases canónicas, `Resource: '*'` en bloques de código con la lista versionada,
regiones y cuentas), `markdown_text`, y `skill_registry.run_skill`.

Uso:
    python -m pytest skills/skill-02-persistence/scripts/tests/test_s02_deployment_guide.py -v
"""
import difflib
import fnmatch
import re
import shutil
import textwrap
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any, Callable, Dict, Iterator, List, Mapping, Optional, Tuple

import pytest
import yaml

from _test_support import cfn, policy
from _test_support.markdown_text import fold, is_fence, markdown_sections
from _test_support.skill_registry import DEFAULT_MANIFEST, SkillEntry, SkillRun, run_skill, snapshot

GUIDE = "DEPLOYMENT_GUIDE.md"

#: D-16: las marcas de tiempo van solo en líneas que empiezan por este prefijo (`test_determinism.py`).
TIMESTAMP_PREFIX = "Fecha de generación:"


def _entry() -> SkillEntry:
    """El Skill 02 con `--manifest`, `--monolith` y `--output` estándar (opciones por defecto)."""
    return SkillEntry(
        folder="skill-02-persistence",
        script="generate_persistence.py",
        args=("--manifest", "{manifest}", "--monolith", "{monolith}", "--output", "{out}"),
        manifest=DEFAULT_MANIFEST,
    )


@pytest.fixture(scope="module")
def guide_run(tmp_path_factory) -> SkillRun:
    """Una ejecución con las opciones por defecto sobre el Monolito_Referencia."""
    return run_skill(_entry(), tmp_path_factory.mktemp("s02-guide")).require_success()


def _read_guide(run: SkillRun) -> str:
    assert run.path(GUIDE).is_file(), f"El generador no creó {GUIDE}. Archivos creados: {run.files}"
    return run.read(GUIDE)


@pytest.fixture(scope="module")
def guide(guide_run) -> str:
    return _read_guide(guide_run)


# ---------------------------------------------------------------------------
# Lectura de la guía: bloques de código, comandos lógicos, capítulos
# ---------------------------------------------------------------------------

_FENCE_OPEN = re.compile(r"^[ \t]*(`{3,}|~{3,})[ \t]*([\w+.-]*)")


def _lines(markdown: str) -> List[str]:
    return markdown.replace("\r\n", "\n").split("\n")


@dataclass(frozen=True)
class CodeBlock:
    """Bloque de código de la guía: número (desde 1), lenguaje, línea de apertura y líneas (número, texto)."""
    number: int
    language: str
    opening_line: int
    lines: Tuple[Tuple[int, str], ...]

    @property
    def text(self) -> str:
        return "\n".join(text for _, text in self.lines)


def code_blocks(markdown: str) -> List[CodeBlock]:
    """Bloques delimitados por ``` o ~~~, con los números de línea del texto original (desde 1)."""
    blocks: List[CodeBlock] = []
    fence: Optional[str] = None
    language, opening, collected = "", 0, []
    for number, line in enumerate(_lines(markdown), start=1):
        if fence is None:
            opened = _FENCE_OPEN.match(line)
            if opened:
                fence, language, opening, collected = opened.group(1), opened.group(2), number, []
            continue
        stripped = line.strip()
        if len(stripped) >= len(fence) and set(stripped) == {fence[0]}:
            blocks.append(CodeBlock(len(blocks) + 1, language, opening, tuple(collected)))
            fence = None
        else:
            collected.append((number, line))
    if fence is not None:
        blocks.append(CodeBlock(len(blocks) + 1, language, opening, tuple(collected)))
    return blocks


def command_lines(block: CodeBlock) -> List[Tuple[int, str]]:
    """Líneas lógicas del bloque: une las continuaciones (`\\` o el acento grave de PowerShell) y omite los comentarios."""
    commands: List[Tuple[int, str]] = []
    pending, start = "", 0
    for number, raw in block.lines:
        text = raw.strip()
        if not pending:
            start = number
        if text.endswith("\\") or text.endswith("`"):
            pending += text[:-1].rstrip() + " "
            continue
        full = (pending + text).strip()
        pending = ""
        if full and not full.startswith("#"):
            commands.append((start, full))
    if pending.strip():
        commands.append((start, pending.strip()))
    return commands


def all_commands(markdown: str) -> List[Tuple[int, str]]:
    return [item for block in code_blocks(markdown) for item in command_lines(block)]


@dataclass(frozen=True)
class Chapter:
    """Texto entre dos encabezados de nivel 1 o 2 (los de nivel 3 o más pertenecen al capítulo)."""
    title: str
    first_line: int
    last_line: int
    text: str


def chapters(markdown: str) -> List[Chapter]:
    lines = _lines(markdown)
    starts, in_fence = [0], False
    for index, line in enumerate(lines):
        if is_fence(line):
            in_fence = not in_fence
        elif not in_fence and index > 0 and re.match(r"#{1,2}\s+\S", line):
            starts.append(index)
    ends = starts[1:] + [len(lines)]
    return [Chapter(lines[start].lstrip("# ").strip(), start + 1, end, "\n".join(lines[start:end]))
            for start, end in zip(starts, ends)]


# ---------------------------------------------------------------------------
# R28.3: mínimo privilegio
# ---------------------------------------------------------------------------

def _walk(node: Any) -> Iterator[Any]:
    yield node
    if isinstance(node, dict):
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)


def _strings(value: Any) -> List[str]:
    if value is None:
        return []
    items = value if isinstance(value, list) else [value]
    return [item if isinstance(item, str) else str(item) for item in items]


def _parse_block(block: CodeBlock) -> Any:
    """Documento YAML/JSON del bloque (con `!Ref`, `!ImportValue`...), o None si no se lee como tal."""
    try:
        return cfn.load_template_text(textwrap.dedent(block.text))
    except (yaml.YAMLError, ValueError, TypeError):
        return None


def iam_statements(markdown: str) -> List[Tuple[int, Dict[str, Any]]]:
    """(número de bloque, sentencia) de cada sentencia de IAM (con Effect y Action o NotAction) de los bloques YAML o JSON."""
    found = []
    for block in code_blocks(markdown):
        document = _parse_block(block)
        for node in _walk(document):
            if isinstance(node, dict) and "Effect" in node and ("Action" in node or "NotAction" in node):
                found.append((block.number, node))
    return found


def _grants_rds_db_connect(statement: Mapping[str, Any]) -> bool:
    if statement.get("Effect") != "Allow":
        return False
    target = "rds-db:connect"
    if "Action" in statement:
        return any(fnmatch.fnmatchcase(target, action.lower()) for action in _strings(statement["Action"]))
    return not any(fnmatch.fnmatchcase(target, action.lower()) for action in _strings(statement["NotAction"]))


def rds_db_connect_findings(markdown: str) -> List[str]:
    """Sentencias Allow que conceden `rds-db:connect` (también `rds-db:*` o `*`), con cualquier Resource."""
    findings = [f"bloque {number}: una sentencia Allow concede `rds-db:connect` sobre {statement.get('Resource')!r}"
                for number, statement in iam_statements(markdown) if _grants_rds_db_connect(statement)]
    # Un bloque de IAM que no se lee como YAML ni JSON (por ejemplo JSON con comentarios) se revisa como texto.
    for block in code_blocks(markdown):
        if _parse_block(block) is None and "Effect" in block.text and re.search(r"rds-db:(connect|\*)", block.text):
            findings.append(f"bloque {block.number}: texto de IAM no analizable que menciona `rds-db:connect`")
    return findings


_PLACEHOLDER_SECRET = re.compile(r"<[^<>]*secret[^<>]*>|\$\{[^{}]*secret[^{}]*\}")


def is_concrete_secret_arn(resource: Any) -> bool:
    """
    True si el `Resource` nombra un secreto concreto: un ARN de Secrets Manager sin comodín en la región, la cuenta ni el
    nombre; una referencia (`Fn::ImportValue`, `Ref`, `Fn::GetAtt` o `Fn::Sub`) a un recurso o exportación de secreto; o un
    marcador con «secret» en su nombre (`<DBSecretArn>`, `${DB_SECRET_ARN}`).
    """
    if isinstance(resource, dict) and len(resource) == 1:
        (function, argument), = resource.items()
        if function in ("Fn::ImportValue", "Ref", "Fn::GetAtt"):
            return "secret" in fold(" ".join(_strings(argument)))
        if function == "Fn::Sub":
            return is_concrete_secret_arn(argument if isinstance(argument, str) else argument[0])
        return False
    if not isinstance(resource, str):
        return False
    text = resource.strip()
    if text.startswith("arn:"):
        parts = text.split(":", 5)
        if len(parts) < 6 or parts[2] != "secretsmanager" or "*" in (parts[3].strip(), parts[4].strip()):
            return False
        name = parts[5]
        return name.startswith("secret:") and bool(name[len("secret:"):].strip("*?-"))
    return _PLACEHOLDER_SECRET.fullmatch(fold(text)) is not None


def secret_arn_findings(markdown: str) -> List[str]:
    """Falta (o es demasiado amplia) la sentencia Allow de `secretsmanager:GetSecretValue` sobre el ARN del secreto."""
    grants = [(number, statement) for number, statement in iam_statements(markdown)
              if statement.get("Effect") == "Allow"
              and any(action.lower() == "secretsmanager:getsecretvalue" for action in _strings(statement.get("Action")))]
    if not grants:
        return ["ninguna sentencia Allow concede `secretsmanager:GetSecretValue`"]
    findings = []
    for number, statement in grants:
        resources = _strings_or_raw(statement.get("Resource"))
        bad = [resource for resource in resources if not is_concrete_secret_arn(resource)]
        if bad or not resources:
            findings.append(f"bloque {number}: `secretsmanager:GetSecretValue` sobre un Resource que no es el ARN concreto "
                            f"del secreto: {bad or '(sin Resource)'}")
    return findings


def _strings_or_raw(value: Any) -> List[Any]:
    if value is None:
        return []
    return list(value) if isinstance(value, list) else [value]


def iam_wildcard_findings(markdown: str) -> List[str]:
    """`Resource: '*'` en los bloques de código con acciones fuera de la lista versionada (R28.3)."""
    allowlist = policy.load_iam_allowlist()
    return [str(finding) for finding in policy.wildcard_iam_resources_in_text(markdown, allowlist)]


# ---------------------------------------------------------------------------
# R7.5: Alembic
# ---------------------------------------------------------------------------

_ALEMBIC = re.compile(
    r"(?:^|[\s;&|(])alembic(?:\s+(?:-c|--config)[\s=]+\S+)*\s+(?P<sub>\w+)(?P<args>[^;&|)]*)")


@dataclass(frozen=True)
class AlembicCommand:
    line: int
    text: str
    sub: str
    args: Tuple[str, ...]

    @property
    def target(self) -> str:
        """Primer argumento que no es una opción larga (`-1` cuenta como destino)."""
        return next((arg for arg in self.args if not arg.startswith("--")), "")

    @property
    def offline(self) -> bool:
        return "--sql" in self.args


def alembic_commands(markdown: str) -> List[AlembicCommand]:
    commands = []
    for line, text in all_commands(markdown):
        found = _ALEMBIC.search(text)
        if found:
            commands.append(AlembicCommand(line, text, found.group("sub"), tuple(found.group("args").split())))
    return commands


def _online(commands: List[AlembicCommand], sub: str, target: str) -> List[AlembicCommand]:
    return [c for c in commands if c.sub == sub and c.target == target and not c.offline]


def upgrade_findings(markdown: str) -> List[str]:
    if _online(alembic_commands(markdown), "upgrade", "head"):
        return []
    return ["la guía no documenta `alembic upgrade head` (comando en línea, sin `--sql`) en un bloque de código"]


_PREVIEW_LABEL = re.compile(r"vista previa|previsualiz|preview|sin conexion|offline|dry.?run|sin base de datos")


def downgrade_findings(markdown: str) -> List[str]:
    """`downgrade -1` en línea; `downgrade ... --sql` solo con rango y presentado como vista previa."""
    commands = [c for c in alembic_commands(markdown) if c.sub == "downgrade"]
    findings = []
    if not _online(commands, "downgrade", "-1"):
        findings.append("la guía no documenta `alembic downgrade -1` (comando en línea, sin `--sql`) en un bloque de código")
    lines = _lines(markdown)
    for command in (c for c in commands if c.offline):
        if ":" not in command.target:
            findings.append(f"línea {command.line}: `{command.text}`: en modo `--sql` Alembic exige un rango "
                            f"`<desde>:<hasta>` (por ejemplo `head:base`); `-1` solo funciona en línea")
            continue
        context = fold("\n".join(lines[max(0, command.line - 6):command.line]))
        if not _PREVIEW_LABEL.search(context):
            findings.append(f"línea {command.line}: `{command.text}` debe presentarse como vista previa "
                            f"(sin conexión) en las líneas que lo preceden")
    return findings


def alembic_chapters(markdown: str) -> List[Chapter]:
    lines = {command.line for command in alembic_commands(markdown) if command.sub in ("upgrade", "downgrade")}
    return [chapter for chapter in chapters(markdown)
            if any(chapter.first_line <= line <= chapter.last_line for line in lines)]


_VPC_ACCESS = re.compile(
    r"bastion|\bvpn\b|direct connect|red privada|private network|session manager|cloudshell|"
    r"\b(?:equipo|maquina|host|instancia|computador|servidor)\b[^.\n]{0,40}\bacceso\b[^.\n]{0,60}\bvpc\b")


def describes_vpc_access(folded_text: str) -> bool:
    return re.search(r"\bvpc\b", folded_text) is not None and _VPC_ACCESS.search(folded_text) is not None


def vpc_access_findings(markdown: str) -> List[str]:
    scope = alembic_chapters(markdown)
    if not scope:
        return ["la guía no contiene comandos `alembic upgrade` ni `alembic downgrade` en un bloque de código"]
    if any(describes_vpc_access(fold(chapter.text)) for chapter in scope):
        return []
    return [f"el capítulo «{scope[0].title}» no indica que los comandos de Alembic se ejecutan desde un equipo con "
            f"acceso a la VPC (bastión, VPN o conexión de red privada)"]


_DATABASE_URL = re.compile(r"""\bDATABASE_URL\b["']?\s*=\s*["']?(?P<url>\S+)""")


def database_url_findings(markdown: str) -> List[str]:
    scope = alembic_chapters(markdown)
    if not scope:
        return ["la guía no contiene comandos `alembic upgrade` ni `alembic downgrade` en un bloque de código"]
    for chapter in scope:
        for line, text in all_commands(chapter.text):
            found = _DATABASE_URL.search(text)
            if not found:
                continue
            url = found.group("url")
            if not re.match(r"postgres(ql)?(\+\w+)?://", url):
                return [f"`DATABASE_URL` no apunta a PostgreSQL: {url}"]
            if re.search(r"proxy|cluster", fold(url + "\n" + chapter.text)):
                return []
            return ["`DATABASE_URL` no se asocia al punto de enlace del RDS Proxy ni del clúster"]
    return ["el capítulo de Alembic no asigna `DATABASE_URL` (por ejemplo `export DATABASE_URL=postgresql://...`)"]


# ---------------------------------------------------------------------------
# ALC-X: procedimiento manual de datos; el Skill no mueve datos
# ---------------------------------------------------------------------------

def manual_data_findings(markdown: str) -> List[str]:
    """Una sección con «datos» en el título describe el procedimiento manual SQLite a PostgreSQL como recomendación."""
    bodies = markdown_sections(markdown, r".*datos.*")
    if not bodies:
        return ["la guía no tiene una sección sobre datos (encabezado con «datos», por ejemplo «Migración de Datos»)"]
    for body in bodies:
        text = fold(body)
        if ("manual" in text and "sqlite" in text and re.search(r"psql|postgres|aurora", text)
                and "recomend" in text):
            return []
    return ["ninguna sección sobre datos documenta el procedimiento manual (exportar de SQLite, cargar en PostgreSQL) "
            "como recomendación"]


_SKILL_MOVES_NO_DATA = re.compile(
    r"\b(?:skill|generador)\b[^.\n]*?\b(?:no|nunca|ni)\b[^.\n]*?"
    r"\b(?:mue[vb]\w*|mov\w*|migr\w*|copi\w*|transfi\w*|transfer\w*|carg\w*|import\w*|export\w*)\b[^.\n]*?\bdatos?\b")


def no_data_movement_findings(markdown: str) -> List[str]:
    plain = fold(re.sub(r"[*_`]", "", markdown))
    if _SKILL_MOVES_NO_DATA.search(plain):
        return []
    return ["la guía no declara que el Skill no mueve datos (por ejemplo «El Skill no mueve datos de producción»)"]


DATA_SUFFIXES = frozenset({".csv", ".tsv", ".db", ".sqlite", ".sqlite3", ".dump", ".bak", ".jsonl", ".ndjson", ".parquet"})
_SQLITE_MAGIC = b"SQLite format 3\x00"
_INSERT = re.compile(rb"\bINSERT\s+INTO\b", re.IGNORECASE)
_COPY_FROM_STDIN = re.compile(rb"^\s*COPY\s+.+\s+FROM\s+stdin", re.IGNORECASE | re.MULTILINE)


def data_file_findings(files: Mapping[str, bytes]) -> List[str]:
    """Archivos de datos entre los que escribió el generador: CSV, bases SQLite, volcados y `.sql` con INSERT o COPY."""
    findings = []
    for relative, content in sorted(files.items()):
        path = PurePosixPath(relative)
        name, suffix = path.name.lower(), path.suffix.lower()
        if content.startswith(_SQLITE_MAGIC):
            findings.append(f"{relative}: es una base de datos SQLite")
        elif suffix in DATA_SUFFIXES:
            findings.append(f"{relative}: extensión de archivo de datos ({suffix})")
        elif "dump" in name:
            findings.append(f"{relative}: volcado de datos")
        elif suffix == ".sql" and (_INSERT.search(content) or _COPY_FROM_STDIN.search(content)):
            findings.append(f"{relative}: script SQL con filas (INSERT o COPY)")
    return findings


# ---------------------------------------------------------------------------
# R28.4, R28.5: advertencias
# ---------------------------------------------------------------------------

def review_warning_findings(markdown: str) -> List[str]:
    if policy.has_professional_review_warning(markdown):
        return []
    return [f"la guía no contiene «{policy.PROFESSIONAL_REVIEW_PHRASE}»"]


def proprietary_note_findings(markdown: str) -> List[str]:
    if policy.has_proprietary_dependency_note(markdown):
        return []
    return [f"la guía no contiene «{policy.PROPRIETARY_DEPENDENCY_PHRASE}»"]


# ---------------------------------------------------------------------------
# R28.2: región, cuenta y entorno
# ---------------------------------------------------------------------------

#: Valor que es un marcador (`<REGION>`) o una variable (`$AWS_REGION`, `${AWS_REGION}`, `$env:AWS_REGION`, `%AWS_REGION%`).
_PLACEHOLDER_VALUE = re.compile(
    r"""["']?(?:<[^<>\s]+>|\$\{[A-Za-z_]\w*\}|\$[A-Za-z_]\w*|\$env:[A-Za-z_]\w*|%[A-Za-z_]\w*%)["']?""")


def is_placeholder(value: str) -> bool:
    return _PLACEHOLDER_VALUE.fullmatch(value.strip()) is not None


def fixed_region_findings(markdown: str) -> List[str]:
    findings = []
    for line, command in all_commands(markdown):
        for found in re.finditer(r"--region[\s=]+(\S+)", command):
            if not is_placeholder(found.group(1)):
                findings.append(f"línea {line}: `--region {found.group(1)}` fija la región; usa un marcador o una variable")
        for region in policy.find_regions(re.sub(r"--region[\s=]+\S+", "", command)):
            findings.append(f"línea {line}: región fija {region}")
    return findings


def fixed_account_findings(markdown: str) -> List[str]:
    return [f"identificador de cuenta fijo: {account}" for account in policy.find_account_ids(markdown)]


def fixed_environment_findings(markdown: str) -> List[str]:
    findings = []
    for line, command in all_commands(markdown):
        for found in re.finditer(r"\bEnvironmentName\s*=\s*(\S+)", command):
            if not is_placeholder(found.group(1)):
                findings.append(f"línea {line}: `EnvironmentName={found.group(1)}` fija el nombre del entorno; "
                                f"usa un marcador o una variable")
    return findings


# ---------------------------------------------------------------------------
# R27.1, D-16: reproducibilidad
# ---------------------------------------------------------------------------

def normalize_guide(text: str) -> List[str]:
    """Líneas de la guía sin las que EMPIEZAN por `Fecha de generación:` (D-16); solo esas."""
    return [line for line in _lines(text) if not line.startswith(TIMESTAMP_PREFIX)]


def guide_differences(first: str, second: str) -> List[str]:
    diff = difflib.unified_diff(normalize_guide(first), normalize_guide(second), "ejecución 1", "ejecución 2",
                                lineterm="", n=0)
    return [line for line in diff if not line.startswith(("---", "+++", "@@"))]


#: Los análisis de la guía, por nombre, para los controles.
CHECKS: Dict[str, Callable[[str], List[str]]] = {
    "iam-wildcard": iam_wildcard_findings,
    "rds-db-connect": rds_db_connect_findings,
    "secret-arn": secret_arn_findings,
    "alembic-upgrade": upgrade_findings,
    "alembic-downgrade": downgrade_findings,
    "vpc-access": vpc_access_findings,
    "database-url": database_url_findings,
    "manual-data": manual_data_findings,
    "no-data-movement": no_data_movement_findings,
    "review-warning": review_warning_findings,
    "proprietary-note": proprietary_note_findings,
    "fixed-region": fixed_region_findings,
    "fixed-account": fixed_account_findings,
    "fixed-environment": fixed_environment_findings,
}


def assert_clean(check: str, markdown: str) -> None:
    findings = CHECKS[check](markdown)
    assert findings == [], f"{check}:\n" + "\n".join(findings)


# ---------------------------------------------------------------------------
# R28.3 sobre la guía generada
# ---------------------------------------------------------------------------

def test_guide_has_no_wildcard_iam_resource_outside_the_versioned_allowlist(guide):
    """**Validates: Requirements 28.3**"""
    assert_clean("iam-wildcard", guide)


def test_guide_does_not_allow_rds_db_connect(guide):
    """
    El RDS Proxy usa `IAMAuth: DISABLED`: las credenciales llegan por Secrets Manager y `rds-db:connect` no se usa.
    Ninguna sentencia Allow de la guía lo concede, con `Resource: '*'` ni con otro.

    **Validates: Requirements 28.3**
    """
    assert_clean("rds-db-connect", guide)


def test_guide_grants_secretsmanager_get_secret_value_on_the_concrete_secret_arn(guide):
    """**Validates: Requirements 28.3**"""
    assert_clean("secret-arn", guide)


def test_the_versioned_allowlist_does_not_excuse_rds_db_connect():
    """Si la lista versionada nombrara `rds-db:connect`, el `Resource: '*'` de la guía dejaría de marcarse."""
    assert "rds-db:connect" not in {action.lower() for action in policy.load_iam_allowlist()}


# ---------------------------------------------------------------------------
# R7.5 sobre la guía generada
# ---------------------------------------------------------------------------

def test_guide_documents_alembic_upgrade_head(guide):
    """**Validates: Requirements 7.5**"""
    assert_clean("alembic-upgrade", guide)


def test_guide_documents_alembic_downgrade_minus_one_as_the_online_command(guide):
    """
    `downgrade -1` es el comando en línea. En modo `--sql` Alembic exige `<desde>:<hasta>`: si la guía menciona
    `downgrade head:base --sql`, lo presenta solo como vista previa.

    **Validates: Requirements 7.5**
    """
    assert_clean("alembic-downgrade", guide)


def test_guide_runs_alembic_from_a_host_with_access_to_the_vpc(guide):
    """**Validates: Requirements 7.5**"""
    assert_clean("vpc-access", guide)


def test_guide_points_database_url_at_the_rds_proxy_or_cluster_endpoint(guide):
    """**Validates: Requirements 7.5**"""
    assert_clean("database-url", guide)


# ---------------------------------------------------------------------------
# ALC-X: el Skill no mueve datos
# ---------------------------------------------------------------------------

def test_guide_documents_the_manual_data_procedure_as_a_recommendation(guide):
    """**Validates: Requirements 7.5** (ALC-X)"""
    assert_clean("manual-data", guide)


def test_guide_states_that_the_skill_does_not_move_data(guide):
    """**Validates: Requirements 7.5** (ALC-X: sin migración de datos en producción)"""
    assert_clean("no-data-movement", guide)


def test_generator_writes_no_data_files(guide_run):
    """Ningún archivo de la salida es un CSV, una base SQLite, un volcado ni un `.sql` con INSERT (ALC-X)."""
    assert guide_run.files, "El generador no creó ningún archivo"
    findings = data_file_findings(snapshot(guide_run.out))
    assert findings == [], f"Archivos creados: {guide_run.files}\n" + "\n".join(findings)


# ---------------------------------------------------------------------------
# R28.4 y R28.5
# ---------------------------------------------------------------------------

def test_guide_carries_the_professional_review_warning(guide):
    """**Validates: Requirements 28.4**"""
    assert_clean("review-warning", guide)


def test_guide_carries_the_proprietary_services_note(guide):
    """**Validates: Requirements 28.5**"""
    assert_clean("proprietary-note", guide)


# ---------------------------------------------------------------------------
# R27.1 (D-16): la guía es reproducible
# ---------------------------------------------------------------------------

def test_two_runs_give_a_guide_identical_except_for_generation_date_lines(tmp_path):
    """
    Dos ejecuciones con el mismo Manifiesto y las mismas opciones (mismo directorio de salida, borrado entre una y otra)
    dan la misma guía salvo las líneas que empiezan por `Fecha de generación:` (D-16).

    **Validates: Requirements 27.1**
    """
    first_run = run_skill(_entry(), tmp_path).require_success()
    first = _read_guide(first_run)
    shutil.rmtree(first_run.out)
    second = _read_guide(run_skill(_entry(), tmp_path).require_success())
    differences = guide_differences(first, second)
    assert differences == [], (
        f"{GUIDE} difiere entre dos ejecuciones en líneas que no empiezan por «{TIMESTAMP_PREFIX}» (D-16):\n"
        + "\n".join(differences))


# ---------------------------------------------------------------------------
# R28.2: región, cuenta y entorno
# ---------------------------------------------------------------------------

def test_guide_commands_fix_no_aws_region(guide):
    """**Validates: Requirements 28.2**"""
    assert_clean("fixed-region", guide)


def test_guide_fixes_no_aws_account_id(guide):
    """**Validates: Requirements 28.2**"""
    assert_clean("fixed-account", guide)


def test_guide_deploy_commands_take_the_environment_name_as_a_parameter(guide):
    """**Validates: Requirements 28.2**"""
    assert_clean("fixed-environment", guide)


# ---------------------------------------------------------------------------
# Controles: guía mínima que cumple el diseño y variantes que violan cada criterio
# ---------------------------------------------------------------------------

VPC_ACCESS_SENTENCE = ("Ejecuta estos comandos desde un equipo con acceso a la VPC de la base de datos "
                       "(por ejemplo, un bastión o una conexión de red privada).")
NO_DATA_SENTENCE = "El Skill no mueve datos de producción."
PREVIEW_LABEL = "Vista previa del SQL de la reversión completa, sin conexión:"
SECRET_STATEMENT = r"""      - Effect: Allow
        Action:
          - secretsmanager:GetSecretValue
        Resource: !ImportValue <ENV_NAME>-DBSecretArn
"""
NETWORK_STATEMENT = r"""      - Effect: Allow
        Action:
          - ec2:CreateNetworkInterface
          - ec2:DescribeNetworkInterfaces
          - ec2:DeleteNetworkInterface
        Resource: '*'
"""

HEADER = (
    "# Deployment Guide — Skill 02: Migrador de Persistencia\n"
    "\n"
    "Fecha de generación: 2026-01-01T00:00:00+00:00\n"
    "**Base de datos:** taller_db\n"
    "\n"
    f"> {policy.PROFESSIONAL_REVIEW_WARNING}\n"
    ">\n"
    f"> {policy.PROPRIETARY_DEPENDENCY_NOTE}\n"
    "\n"
    "---\n"
    "\n"
)

DEPLOY_SECTION = r"""## 🚀 Pasos de Despliegue

### Paso 1: Desplegar la red

```bash
aws cloudformation deploy \
  --template-file template-vpc.yaml \
  --stack-name <ENV_NAME>-vpc \
  --capabilities CAPABILITY_IAM \
  --region <REGION>
```

### Paso 2: Desplegar Aurora y el RDS Proxy

```bash
aws cloudformation deploy \
  --template-file template-rds.yaml \
  --stack-name <ENV_NAME>-rds \
  --capabilities CAPABILITY_IAM \
  --parameter-overrides \
      EnvironmentName=<ENV_NAME> \
      DBName=taller_db \
      DBUsername=admin \
      DBPassword=<CONTRASENA_SEGURA> \
  --region <REGION>
```

"""

ALEMBIC_SECTION = (
    "## 🗄️ Esquema de la base de datos (Alembic)\n"
    "\n"
    f"{VPC_ACCESS_SENTENCE} Desde Internet no se llega al clúster ni al RDS Proxy.\n"
    "\n"
    "Aplica la revisión inicial. `DATABASE_URL` apunta al punto de enlace del RDS Proxy (`DBProxyEndpoint`) o al del "
    "clúster (`DBClusterEndpoint`):\n"
    "\n"
    "```bash\n"
    'export DATABASE_URL="postgresql://<USUARIO>:<CONTRASENA>@<DBProxyEndpoint>:5432/taller_db"\n'
    "cd alembic\n"
    "alembic upgrade head\n"
    "```\n"
    "\n"
    "Para revertir la última revisión, en línea:\n"
    "\n"
    "```bash\n"
    "alembic downgrade -1\n"
    "```\n"
    "\n"
    f"{PREVIEW_LABEL}\n"
    "\n"
    "```bash\n"
    "alembic downgrade head:base --sql\n"
    "```\n"
    "\n"
)

IAM_SECTION = (
    "## 🔧 Configuración de Lambdas\n"
    "\n"
    "### IAM Policy requerida\n"
    "\n"
    "El RDS Proxy usa `IAMAuth: DISABLED` y las credenciales llegan por Secrets Manager; por eso la política no concede "
    "`rds-db:connect`.\n"
    "\n"
    "```yaml\n"
    "Policies:\n"
    "  - Statement:\n"
    + SECRET_STATEMENT
    + NETWORK_STATEMENT
    + "```\n"
    "\n"
)

DATA_SECTION = (
    "## 💾 Migración de Datos\n"
    "\n"
    f"{NO_DATA_SENTENCE} El procedimiento siguiente es una recomendación para el desarrollador: es manual y se ejecuta "
    "con tus propias herramientas.\n"
    "\n"
    "1. Exporta los datos de SQLite:\n"
    "\n"
    "```bash\n"
    "sqlite3 <RUTA_A_TU_BASE_SQLITE> .dump > dump.sql\n"
    "```\n"
    "\n"
    "2. Adapta `dump.sql` a PostgreSQL y cárgalo en Aurora:\n"
    "\n"
    "```bash\n"
    "psql -h <DBProxyEndpoint> -U admin -d taller_db -f dump.sql\n"
    "```\n"
)

COMPLIANT_GUIDE = HEADER + DEPLOY_SECTION + ALEMBIC_SECTION + IAM_SECTION + DATA_SECTION

RDS_CONNECT_STAR = "      - Effect: Allow\n        Action:\n          - rds-db:connect\n        Resource: '*'\n"
RDS_CONNECT_ARN = ("      - Effect: Allow\n        Action:\n          - rds-db:connect\n"
                   "        Resource: arn:aws:rds-db:<REGION>:<ACCOUNT_ID>:dbuser:<DB_RESOURCE_ID>/admin\n")
RDS_CONNECT_ALL = "      - Effect: Allow\n        Action:\n          - rds-db:*\n        Resource: '*'\n"
RDS_CONNECT_DENY = "      - Effect: Deny\n        Action:\n          - rds-db:connect\n        Resource: '*'\n"


def _swap(old: str, new: str) -> Callable[[str], str]:
    def apply(text: str) -> str:
        assert old in text, f"el texto de la guía mínima no contiene {old!r}"
        return text.replace(old, new, 1)
    return apply


@dataclass(frozen=True)
class Violation:
    """Variante de la guía mínima que viola un criterio: el análisis que debe marcarla y el motivo que debe nombrar."""
    name: str
    check: str
    apply: Callable[[str], str]
    reason: str


VIOLATIONS = [
    Violation("wildcard-on-the-secret", "iam-wildcard",
              _swap("Resource: !ImportValue <ENV_NAME>-DBSecretArn", "Resource: '*'"), "secretsmanager:GetSecretValue"),
    Violation("rds-db-connect-with-wildcard", "iam-wildcard",
              _swap(NETWORK_STATEMENT, NETWORK_STATEMENT + RDS_CONNECT_STAR), "rds-db:connect"),
    Violation("rds-db-connect-with-wildcard", "rds-db-connect",
              _swap(NETWORK_STATEMENT, NETWORK_STATEMENT + RDS_CONNECT_STAR), "rds-db:connect"),
    Violation("rds-db-connect-on-a-concrete-arn", "rds-db-connect",
              _swap(NETWORK_STATEMENT, NETWORK_STATEMENT + RDS_CONNECT_ARN), "rds-db:connect"),
    Violation("rds-db-all-actions", "rds-db-connect",
              _swap(NETWORK_STATEMENT, NETWORK_STATEMENT + RDS_CONNECT_ALL), "rds-db:connect"),
    Violation("secret-statement-removed", "secret-arn", _swap(SECRET_STATEMENT, ""), "GetSecretValue"),
    Violation("secret-on-wildcard", "secret-arn",
              _swap("Resource: !ImportValue <ENV_NAME>-DBSecretArn", "Resource: '*'"), "GetSecretValue"),
    Violation("secret-on-any-secret-in-any-account", "secret-arn",
              _swap("Resource: !ImportValue <ENV_NAME>-DBSecretArn", "Resource: arn:aws:secretsmanager:*:*:secret:*"),
              "GetSecretValue"),
    Violation("secret-on-an-unrelated-export", "secret-arn",
              _swap("!ImportValue <ENV_NAME>-DBSecretArn", "!ImportValue <ENV_NAME>-DBProxyEndpoint"), "GetSecretValue"),
    Violation("upgrade-removed", "alembic-upgrade", _swap("alembic upgrade head\n", ""), "alembic upgrade head"),
    Violation("upgrade-is-not-head", "alembic-upgrade", _swap("alembic upgrade head", "alembic upgrade +1"),
              "alembic upgrade head"),
    Violation("upgrade-only-as-sql-preview", "alembic-upgrade", _swap("alembic upgrade head", "alembic upgrade head --sql"),
              "alembic upgrade head"),
    Violation("downgrade-is-not-minus-one", "alembic-downgrade", _swap("alembic downgrade -1", "alembic downgrade base"),
              "alembic downgrade -1"),
    Violation("downgrade-minus-one-with-sql", "alembic-downgrade",
              _swap("alembic downgrade -1", "alembic downgrade -1 --sql"), "head:base"),
    Violation("downgrade-sql-without-preview-label", "alembic-downgrade", _swap(PREVIEW_LABEL, "Reversión completa:"),
              "vista previa"),
    Violation("no-vpc-access", "vpc-access", _swap(VPC_ACCESS_SENTENCE, "Ejecuta estos comandos."), "VPC"),
    Violation("no-database-url", "database-url",
              _swap('export DATABASE_URL="postgresql://<USUARIO>:<CONTRASENA>@<DBProxyEndpoint>:5432/taller_db"\n', ""),
              "DATABASE_URL"),
    Violation("database-url-is-sqlite", "database-url",
              _swap("postgresql://<USUARIO>:<CONTRASENA>@<DBProxyEndpoint>:5432/taller_db", "sqlite:///taller.db"),
              "PostgreSQL"),
    Violation("no-data-section", "manual-data", _swap(DATA_SECTION, ""), "sección sobre datos"),
    Violation("data-procedure-is-not-a-recommendation", "manual-data",
              _swap("una recomendación para el desarrollador", "una obligación del desarrollador"), "recomendación"),
    Violation("data-procedure-is-not-manual", "manual-data", _swap("es manual y se ejecuta", "es automático y se ejecuta"),
              "manual"),
    Violation("data-statement-removed", "no-data-movement", _swap(NO_DATA_SENTENCE + " ", ""), "no mueve datos"),
    Violation("skill-moves-data", "no-data-movement",
              _swap(NO_DATA_SENTENCE, "El Skill mueve los datos de producción."), "no mueve datos"),
    Violation("review-warning-removed", "review-warning", _swap(policy.PROFESSIONAL_REVIEW_WARNING, "Revisa esto."),
              policy.PROFESSIONAL_REVIEW_PHRASE),
    Violation("proprietary-note-removed", "proprietary-note", _swap(policy.PROPRIETARY_DEPENDENCY_NOTE, "Usa AWS."),
              policy.PROPRIETARY_DEPENDENCY_PHRASE),
    Violation("fixed-region-option", "fixed-region", _swap("--region <REGION>", "--region us-east-1"), "us-east-1"),
    Violation("fixed-region-elsewhere", "fixed-region",
              _swap("--template-file template-vpc.yaml", "--endpoint-url https://rds.eu-west-1.amazonaws.com "
                    "--template-file template-vpc.yaml"), "eu-west-1"),
    Violation("fixed-account", "fixed-account",
              _swap("DBUsername=admin", "DBUsername=admin DBSecretArn=arn:aws:secretsmanager:<REGION>:123456789012:secret:x"),
              "123456789012"),
    Violation("fixed-environment-name", "fixed-environment", _swap("EnvironmentName=<ENV_NAME>", "EnvironmentName=taller"),
              "EnvironmentName=taller"),
]


def test_control_the_minimal_compliant_guide_passes_every_check():
    """La guía mínima cumple el diseño: ningún análisis la marca (también la política de `policy.py`)."""
    for check in CHECKS:
        assert_clean(check, COMPLIANT_GUIDE)
    assert guide_differences(COMPLIANT_GUIDE, COMPLIANT_GUIDE.replace("2026-01-01T00:00:00", "2027-02-02T10:20:30")) == []


def test_control_every_check_has_a_violating_variant():
    """Un análisis sin variante que lo rechace podría pasar en vacío sin que nadie lo note."""
    assert {violation.check for violation in VIOLATIONS} == set(CHECKS)


@pytest.mark.parametrize("violation", VIOLATIONS, ids=lambda v: f"{v.check}:{v.name}")
def test_control_each_violating_variant_is_rejected_for_its_reason(violation):
    variant = violation.apply(COMPLIANT_GUIDE)
    assert variant != COMPLIANT_GUIDE
    findings = CHECKS[violation.check](variant)
    assert findings, f"{violation.check} aceptó la variante «{violation.name}»"
    assert violation.reason.lower() in "\n".join(findings).lower(), f"{violation.check}: {findings}"


@pytest.mark.parametrize("name, old, new", [
    ("region-variable", "--region <REGION>", "--region $AWS_REGION"),
    ("region-braced-variable", "--region <REGION>", "--region ${AWS_REGION}"),
    ("region-powershell-variable", "--region <REGION>", "--region $env:AWS_REGION"),
    ("environment-variable", "EnvironmentName=<ENV_NAME>", "EnvironmentName=$ENV_NAME"),
    ("environment-quoted-variable", "EnvironmentName=<ENV_NAME>", 'EnvironmentName="${ENV_NAME}"'),
    ("alembic-with-config-option", "alembic upgrade head", "alembic -c alembic/alembic.ini upgrade head"),
    ("alembic-as-python-module", "alembic downgrade -1", "python -m alembic downgrade -1"),
    ("secret-as-an-arn-with-suffix", "!ImportValue <ENV_NAME>-DBSecretArn",
     "arn:aws:secretsmanager:<REGION>:<ACCOUNT_ID>:secret:<SECRET_NAME>-*"),
    ("secret-as-a-placeholder", "!ImportValue <ENV_NAME>-DBSecretArn", "<DBSecretArn>"),
    ("secret-as-a-resource-reference", "!ImportValue <ENV_NAME>-DBSecretArn", "!Ref DBSecret"),
    ("rds-db-connect-denied", NETWORK_STATEMENT, NETWORK_STATEMENT + RDS_CONNECT_DENY),
])
def test_control_valid_variants_are_accepted(name, old, new):
    """Las formas válidas que la guía puede usar no se marcan: el analizador no es más estricto que el diseño."""
    variant = _swap(old, new)(COMPLIANT_GUIDE)
    for check in CHECKS:
        assert_clean(check, variant)


def test_control_the_generation_date_rule_follows_d16():
    """Solo se ignoran las líneas que EMPIEZAN por `Fecha de generación:`; `**Generado:**` y `**Fecha de generación:**` no."""
    def guide_with(line: str) -> str:
        return f"# Guía\n{line}\nTexto\n"

    assert guide_differences(guide_with("Fecha de generación: 2026-12-01T10:00:00"),
                             guide_with("Fecha de generación: 2026-12-02T23:59:59")) == []
    for line in ("**Generado:** {}", "**Fecha de generación:** {}", " Fecha de generación: {}", "# Fecha de generación: {}"):
        differences = guide_differences(guide_with(line.format("2026-12-01T10:00:00")),
                                        guide_with(line.format("2026-12-02T23:59:59")))
        assert differences, f"la diferencia en «{line}» se ignoró"


def test_control_the_data_file_detector_flags_each_kind_and_accepts_the_skill_output():
    clean = {
        "template-vpc.yaml": b"AWSTemplateFormatVersion: '2010-09-09'\n",
        "DEPLOYMENT_GUIDE.md": b"sqlite3 taller.db .dump > dump.sql\nINSERT INTO t VALUES (1);\n",
        "alembic/alembic.ini": b"[alembic]\n",
        "alembic/versions/0001_initial.py": b"op.create_table('clientes')\n",
        "db-layer/connection.py": b"",
        "schema.sql": b"CREATE TABLE clientes (id integer);\n",
        "sql-portability-report.json": b"{}",
    }
    assert data_file_findings(clean) == []
    flagged = {
        "datos/clientes.csv": b"id,nombre\n",
        "taller.db": b"cualquier contenido",
        "copia.bin": _SQLITE_MAGIC + b"\x00" * 16,
        "seed.sql": b"insert into clientes values (1);\n",
        "carga.sql": b"COPY clientes FROM stdin;\n1\n\\.\n",
        "volcado/dump-schema.sql": b"CREATE TABLE t (id integer);\n",
        "respaldo.sqlite3": b"",
    }
    for relative, content in flagged.items():
        findings = data_file_findings({**clean, relative: content})
        assert len(findings) == 1 and findings[0].startswith(relative), f"{relative}: {findings}"
