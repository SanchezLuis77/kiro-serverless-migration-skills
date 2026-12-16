"""
Contratos de exports e imports entre las plantillas de los Skills 02 a 05 (R10.1, R12.1; OE3, ALC-T).

Las plantillas se acoplan solo por nombres de export. Esta prueba genera, en un directorio temporal y una
sola vez por módulo de pruebas, la salida de los Skills 02 y 03 (y la de los Skills 04 y 05 cuando se
registran en `skill_registry.GATED_SKILLS` y generan IaC), recorre RECURSIVAMENTE todos sus `*.yaml` (la fase 0,
las fases 1 a N, el rollback, el cómputo y el authorizer, cuando existan) y comprueba, con `cfn.imports` y
`cfn.exports`:

  1. Todo `Fn::ImportValue` (con `!Sub` y `${EnvironmentName}` resueltos) corresponde a un export de una
     plantilla del mismo Skill o de un Skill anterior (02 para el Skill 03; 02 y 03 para los Skills 04 y 05).
     Se comprueba con el valor por defecto del parámetro de entorno y con otro entorno (`staging`), para
     detectar un nombre de entorno escrito a mano en una importación.
  2. La tabla "Contrato de exports entre plantillas" de `design.md`: cada fila (exportador, nombres de export,
     importadores) se verifica contra las plantillas reales. La tabla del diseño se copia en `CONTRACT` y una
     prueba la compara con `design.md`, de modo que un cambio del diseño no pase inadvertido.
  3. Ningún nombre de export lo declaran dos pilas distintas. Las plantillas de la fase 0, de las fases 1 a N y
     de rollback son alternativas de UNA misma pila de API (el cambio de fase se hace desplegando otra
     plantilla sobre la misma pila), de modo que repetir sus exports no es un duplicado.
  4. Hallazgo informativo (no falla): exports del contrato que ninguna plantilla importa.
  5. Skill 04 (tarea 13.9, cuando está registrado): la función prefirmada importa exactamente `BucketName` y
     `BucketArn` de la pila del bucket (fila 5 de la tabla) y nada de otro Skill: el ARN del authorizer del Skill 03
     llega como parámetro `AuthorizerFunctionArn`, no por `Fn::ImportValue` (R25.2).

Controles del arnés (`test_control_*`): con plantillas sintéticas en memoria demuestran que cada comprobación
detecta lo que debe (una importación sin export, un entorno escrito a mano, un nombre irresoluble, un
export duplicado, un export del contrato ausente) y acepta lo válido. Así una prueba verde no puede ser vacía.

Límites conocidos de `cfn.resolve` (de los que depende esta prueba; no se corrigen aquí):
  - Solo resuelve texto, `Ref` y `Fn::Sub` (forma de cadena o de lista con variables). Cualquier otra función
    dentro del nombre (`Fn::Join`, `Fn::If`, `Fn::FindInMap`, `Fn::GetAtt`) lanza `ValueError`.
  - Un `Ref` o `${Parametro}` a un parámetro SIN `Default` lanza `KeyError`; tampoco resuelve `${Recurso.Atributo}`
    ni la forma de escape `${!Literal}`.
  - `${AWS::StackName}` lanza `KeyError` salvo que se pase en `extra_params`; esta prueba lo sustituye por un
    marcador fijo, de modo que un export `${AWS::StackName}-X` y una importación del mismo nombre coinciden
    solo si ambas plantillas usan `${AWS::StackName}`. Una importación por parámetro (la función del Skill 04
    importa `${BucketStackName}-BucketName`) solo se reconoce como el export de otra pila si el parámetro figura
    en `STACK_NAME_PARAMETERS`, que lo resuelve con el mismo marcador (tarea 13.9).
  - Una excepción de `cfn.imports` o `cfn.exports` invalida TODA la plantilla: aquí se informa como problema de
    esa plantilla en lugar de ocultarse.
  - `cfn.exports` cuenta un `Output` con `Condition` aunque la condición sea falsa, y `cfn.imports` devuelve
    un conjunto: no dice qué recurso importa cada nombre.

Uso:
    python -m pytest skills/_test_support/test_cross_skill_contracts.py -v
"""
import copy
import json
import re
import warnings
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import pytest

from _test_support import cfn
from _test_support.skill_registry import (
    DEFAULT_MANIFEST, GATED_SKILLS, REPO, SKILL_02, SKILL_03, SKILL_04, SPECS_DIR, SkillEntry, run_skill,
)

SKILL_02_FOLDER = "skill-02-persistence"
SKILL_03_FOLDER = SKILL_03.folder  # la entrada del registro es la única definición del Skill 03 (tarea 10.23)
SKILL_04_FOLDER = SKILL_04.folder  # ídem para el Skill 04 (tarea 13.9): sin entradas locales duplicadas

#: Marcador con que se sustituye `${AWS::StackName}` (que `cfn.resolve` no conoce) al resolver nombres.
STACK_NAME = "<AWS::StackName>"

#: Parámetros que, por contrato, reciben el nombre de la pila que despliega la plantilla exportadora. La función
#: prefirmada del Skill 04 importa `${BucketStackName}-BucketName` y `${BucketStackName}-BucketArn`, y la guía manda
#: darle a `BucketStackName` el nombre de la pila del bucket, cuyos exports son `${AWS::StackName}-BucketName` y
#: `-BucketArn`. Al resolver, el parámetro vale lo mismo que `${AWS::StackName}` (el marcador): así la importación
#: coincide con el export solo si ambos usan el mismo sufijo, y un sufijo escrito a mano o distinto se detecta. Sin este
#: enlace, el valor por defecto del parámetro (`upload-s3-stack`) nunca coincidiría con el marcador, y la prueba
#: fallaría por el arnés y no por el Skill.
STACK_NAME_PARAMETERS = ("BucketStackName",)

#: Entorno alternativo: una importación con el entorno por defecto escrito a mano deja de coincidir.
ALT_ENVIRONMENT = "staging"

DESIGN = SPECS_DIR / "skills-anteproyecto-compliance" / "design.md"
DESIGN_SECTION = "### Contrato de exports entre plantillas"


# ---------------------------------------------------------------------------
# Plantillas generadas
# ---------------------------------------------------------------------------

@dataclass(frozen=True, eq=False)
class Tpl:
    """Una plantilla de la salida de un Skill: carpeta del Skill, ruta relativa a la salida y contenido."""
    skill: str
    rel: str
    template: Dict[str, Any]

    @property
    def label(self) -> str:
        return f"{self.skill}/{self.rel}"


def skill_number(folder: str) -> int:
    match = re.match(r"skill-0(\d)-", folder)
    assert match, f"Carpeta de Skill con formato inesperado: {folder!r}"
    return int(match.group(1))


def of_skill(templates: Sequence[Tpl], skill: str) -> List[Tpl]:
    return [tpl for tpl in templates if tpl.skill == skill]


def providers_for(skill: str, templates: Sequence[Tpl]) -> List[Tpl]:
    """Plantillas cuyos exports puede importar `skill`: las suyas y las de los Skills anteriores."""
    limit = skill_number(skill)
    return [tpl for tpl in templates if skill_number(tpl.skill) <= limit]


def collect(skill: str, out: Path) -> List[Tpl]:
    """Todas las plantillas `*.yaml` / `*.yml` bajo `out`, en cualquier subcarpeta."""
    found: List[Tpl] = []
    for path in sorted(Path(out).rglob("*")):
        if not (path.is_file() and path.suffix.lower() in (".yaml", ".yml")):
            continue
        rel = path.relative_to(out).as_posix()
        try:
            template = cfn.load_template(path)
        except Exception as exc:  # YAML ilegible: es un hallazgo de la salida, no un error de la prueba
            raise AssertionError(f"{skill}/{rel} no es YAML legible: {exc}") from exc
        if isinstance(template, dict):
            found.append(Tpl(skill, rel, template))
    return found


def later_entries() -> List[SkillEntry]:
    """Skills 04 y 05 ya registrados: sus plantillas se suman a las comprobaciones."""
    return [entry for entry in GATED_SKILLS if entry.folder.startswith(("skill-04-", "skill-05-"))]


@dataclass(frozen=True, eq=False)
class Outputs:
    """Salida de un escenario: las plantillas de los Skills 02, 03 y los registrados 04 y 05."""
    scenario: str
    templates: List[Tpl]


def three_targets_manifest(base: Dict[str, Any]) -> Dict[str, Any]:
    """
    Copia del manifiesto de referencia con un endpoint `fargate` y otro `app_runner` (en módulos distintos), para
    que el Skill 03 genere las plantillas de cómputo cuando las implemente. Mantiene el invariante de `summary`.
    """
    manifest = copy.deepcopy(base)
    wanted = ["fargate", "app_runner"]
    for module in manifest["modules"]:
        if not wanted:
            break
        for endpoint in module["endpoints"]:
            if endpoint["compute_target"] == "lambda" and not endpoint.get("requires_architectural_transformation"):
                target = wanted.pop(0)
                endpoint["compute_target"] = target
                endpoint["compute_target_rule"] = f"cross-skill-contracts-{target}"
                manifest["summary"]["lambda_candidates"] -= 1
                manifest["summary"][f"{target}_candidates"] += 1
                break
    assert not wanted, "El manifiesto de referencia no tiene endpoints Lambda suficientes para el escenario"
    return manifest


@pytest.fixture(scope="module")
def skill_outputs(standard_run, tmp_path_factory) -> Dict[str, Outputs]:
    """
    Genera una sola vez la salida de los Skills y la entrega por escenario:
      referencia     manifiesto del Monolito_Referencia (29 endpoints Lambda).
      tres-destinos  el mismo manifiesto con un endpoint `fargate` y otro `app_runner`.
    Los Skills 02, 04 y 05, y el escenario `referencia` del Skill 03, reutilizan la ejecución estándar de la
    sesión (`standard_run`); `tres-destinos` ejecuta la entrada `SKILL_03` del registro con el manifiesto derivado.
    """
    shared = collect(SKILL_02_FOLDER, standard_run(SKILL_02).out)
    for entry in later_entries():
        shared += collect(entry.folder, standard_run(entry).out)

    base = json.loads((REPO / DEFAULT_MANIFEST).read_text(encoding="utf-8-sig"))
    derived = tmp_path_factory.mktemp("manifest-three-targets") / "manifest-three-targets.json"
    derived.write_text(json.dumps(three_targets_manifest(base), ensure_ascii=False, indent=2), encoding="utf-8")

    # `referencia` es la ejecución estándar del registro (mismo manifiesto y mismas opciones: `SKILL_03`);
    # `tres-destinos` es la misma entrada del registro con el manifiesto derivado.
    three_targets = replace(SKILL_03, manifest=str(derived))
    runs = {
        "referencia": standard_run(SKILL_03),
        "tres-destinos": run_skill(three_targets, tmp_path_factory.mktemp("skill-03-tres-destinos")).require_success(),
    }
    return {name: Outputs(name, shared + collect(SKILL_03_FOLDER, run.out)) for name, run in runs.items()}


# ---------------------------------------------------------------------------
# Exports e imports resueltos con cfn.py
# ---------------------------------------------------------------------------

def _extra(env: Optional[str]) -> Dict[str, str]:
    extra = {"AWS::StackName": STACK_NAME, **{name: STACK_NAME for name in STACK_NAME_PARAMETERS}}
    if env is not None:
        extra["EnvironmentName"] = env
    return extra


def names_of(kind: str, tpl: Tpl, env: Optional[str]) -> Tuple[List[str], List[str]]:
    """
    Nombres que `cfn.imports` o `cfn.exports` (`kind`) resuelven en la plantilla, y los problemas de resolución.
    Con `env=None` cada plantilla usa el valor por defecto de su parámetro `EnvironmentName`.
    """
    function = cfn.imports if kind == "imports" else cfn.exports
    try:
        return function(tpl.template, _extra(env)), []
    except (KeyError, ValueError) as exc:
        return [], [f"{tpl.label}: cfn.{kind} no pudo resolver un nombre ({type(exc).__name__}: {exc})"]


def reference_environment(templates: Sequence[Tpl], env: Optional[str]) -> str:
    """Entorno con que se resuelven los nombres del contrato: `env`, o el valor por defecto de `template-vpc.yaml`."""
    if env is not None:
        return env
    for tpl in templates:
        if tpl.skill == SKILL_02_FOLDER and tpl.rel == "template-vpc.yaml":
            default = cfn.parameter_defaults(tpl.template).get("EnvironmentName")
            assert default, "template-vpc.yaml no declara el parámetro EnvironmentName con valor por defecto"
            return default
    raise AssertionError("La salida del Skill 02 no contiene template-vpc.yaml")


def unexported_imports(consumers: Sequence[Tpl], providers: Sequence[Tpl], env: Optional[str]) -> List[str]:
    """Problemas: importaciones que ninguna plantilla de `providers` exporta, y nombres que no se pudieron resolver."""
    problems: List[str] = []
    available = set()
    for tpl in providers:
        names, errors = names_of("exports", tpl, env)
        available.update(names)
        problems += errors
    for tpl in consumers:
        names, errors = names_of("imports", tpl, env)
        problems += errors
        problems += [f"{tpl.label} importa '{name}', que ninguna plantilla exporta"
                     for name in names if name not in available]
    return problems


#: Las plantillas de la fase 0, de las fases 1 a N y de rollback son alternativas de una misma pila de API.
API_STACK = "api"


def stack_of(rel: str) -> str:
    if rel == "template-api-gateway.yaml" or rel.startswith(("phases/", "rollback/")):
        return API_STACK
    return rel


def duplicate_exports(templates: Sequence[Tpl], env: Optional[str]) -> List[str]:
    """Problemas: un nombre de export repetido en una plantilla o declarado por dos pilas distintas."""
    problems: List[str] = []
    owners: Dict[str, set] = {}
    for tpl in templates:
        names, errors = names_of("exports", tpl, env)
        problems += errors
        problems += [f"{tpl.label} exporta '{name}' más de una vez" for name in sorted(set(names)) if names.count(name) > 1]
        for name in set(names):
            owners.setdefault(name, set()).add(f"{tpl.skill}/{stack_of(tpl.rel)}")
    problems += [f"El export '{name}' lo declaran pilas distintas: {sorted(stacks)}"
                 for name, stacks in sorted(owners.items()) if len(stacks) > 1]
    return problems


# ---------------------------------------------------------------------------
# Tabla "Contrato de exports entre plantillas" de design.md
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ContractRow:
    """Una fila de la tabla: quién exporta qué (patrones `${EnvironmentName}-X`) y quién lo consume según el diseño."""
    number: int
    exporter_skill: str
    exporter: str                 # ruta de la plantilla en la salida, o carpeta terminada en "/" (todas sus plantillas)
    patterns: Tuple[str, ...]     # `<Modulo>` representa un nombre de módulo
    consumers: Tuple[str, ...]    # texto de la columna "Lo consume"

    def regexes(self, env: str) -> List[Tuple[str, "re.Pattern[str]"]]:
        scope = {"EnvironmentName": env, "AWS::StackName": STACK_NAME}
        compiled = []
        for pattern in self.patterns:
            text = cfn.resolve({"Fn::Sub": pattern}, scope)
            regex = "[A-Za-z0-9]+".join(re.escape(part) for part in text.split("<Modulo>"))
            compiled.append((text, re.compile(regex)))
        return compiled

    def exporter_templates(self, templates: Sequence[Tpl]) -> List[Tpl]:
        folder = self.exporter.endswith("/")
        return [tpl for tpl in templates if tpl.skill == self.exporter_skill
                and (tpl.rel.startswith(self.exporter) if folder else tpl.rel == self.exporter)]


_ENV = "${EnvironmentName}-"
CONTRACT: Tuple[ContractRow, ...] = (
    ContractRow(1, SKILL_02_FOLDER, "template-vpc.yaml",
                tuple(_ENV + name for name in ("VPCId", "PrivateSubnet1", "PrivateSubnet2", "LambdaSG", "RDSSG")),
                ("RDS (Skill 02)", "NLB y funciones en VPC (Skill 03)", "Fargate (Skill 03)")),
    ContractRow(2, SKILL_02_FOLDER, "template-rds.yaml",
                tuple(_ENV + name for name in ("DBProxyEndpoint", "DBSecretArn", "DBName", "DBClusterEndpoint")),
                ("template-ssm.yaml (Skill 02)", "observabilidad (Skill 05)")),
    ContractRow(3, SKILL_03_FOLDER, "template-authorizer.yaml",
                tuple(_ENV + name for name in ("AuthorizerFunctionArn", "TokenBlacklistTableName", "TokenBlacklistTableArn")),
                ("Plantillas de fase (Skill 03)",)),
    ContractRow(4, SKILL_03_FOLDER, "phases/",
                (_ENV + "<Modulo>FunctionName", _ENV + "ApiId"),
                ("Observabilidad (Skill 05)",)),
    ContractRow(5, SKILL_04_FOLDER, "template-s3.yaml",
                ("${AWS::StackName}-BucketName", "${AWS::StackName}-BucketArn"),
                ("template-presigned-lambda.yaml (Skill 04)",)),
)

#: Filas que se pueden comprobar: las del Skill 04 solo cuando está registrado.
ACTIVE_ROWS: Tuple[ContractRow, ...] = tuple(
    row for row in CONTRACT
    if row.exporter_skill in (SKILL_02_FOLDER, SKILL_03_FOLDER)
    or row.exporter_skill in {entry.folder for entry in GATED_SKILLS}
)
ROW_PHASES = CONTRACT[3]


def row_problems(row: ContractRow, templates: Sequence[Tpl], env: Optional[str]) -> List[str]:
    """Problemas de una fila: falta la plantilla exportadora o no exporta alguno de los nombres de la tabla."""
    exporters = row.exporter_templates(templates)
    if not exporters:
        return [f"fila {row.number}: el Skill {row.exporter_skill} no generó {row.exporter!r}, que la tabla "
                f"da como exportador de {', '.join(row.patterns)}"]
    contract_env = reference_environment(templates, env)
    problems: List[str] = []
    for tpl in exporters:
        names, errors = names_of("exports", tpl, env)
        problems += errors
        for text, regex in row.regexes(contract_env):
            if not any(regex.fullmatch(name) for name in names):
                problems.append(f"fila {row.number}: {tpl.label} no exporta '{text}' (exporta: {names})")
    return problems


def import_contract_problems(consumers: Sequence[Tpl], templates: Sequence[Tpl], rows: Sequence[ContractRow],
                             env: Optional[str]) -> List[str]:
    """Problemas: una importación que la tabla no documenta, o que su exportador documentado no exporta."""
    contract_env = reference_environment(templates, env)
    problems: List[str] = []
    for tpl in consumers:
        names, errors = names_of("imports", tpl, env)
        problems += errors
        for name in names:
            owners = [row for row in rows if any(regex.fullmatch(name) for _text, regex in row.regexes(contract_env))]
            if not owners:
                problems.append(f"{tpl.label} importa '{name}', que la tabla del contrato no documenta")
            for row in owners:
                if not any(name in names_of("exports", exporter, env)[0] for exporter in row.exporter_templates(templates)):
                    problems.append(f"{tpl.label} importa '{name}' (fila {row.number}: lo produce {row.exporter} "
                                    f"del {row.exporter_skill}), pero esa plantilla no lo exporta")
    return problems


def function_export_problems(templates: Sequence[Tpl], env: Optional[str]) -> List[str]:
    """Problemas: una plantilla de fase sin export `ApiId` o sin un `<Modulo>FunctionName` por cada función."""
    phases = ROW_PHASES.exporter_templates(templates)
    if not phases:
        return [f"fila 4: el Skill {SKILL_03_FOLDER} no generó plantillas de fase ('phases/template-api-phase-<k>.yaml')"]
    contract_env = reference_environment(templates, env)
    function_export = re.compile(re.escape(f"{contract_env}-") + "[A-Za-z0-9]+FunctionName")
    problems: List[str] = []
    for tpl in phases:
        names, errors = names_of("exports", tpl, env)
        problems += errors
        if f"{contract_env}-ApiId" not in names:
            problems.append(f"fila 4: {tpl.label} no exporta '{contract_env}-ApiId' (exporta: {names})")
        functions = len(cfn.resources_of_type(tpl.template, "AWS::Serverless::Function")) \
            + len(cfn.resources_of_type(tpl.template, "AWS::Lambda::Function"))
        exported = [name for name in names if function_export.fullmatch(name)]
        if len(exported) != functions:
            problems.append(f"fila 4: {tpl.label} define {functions} funciones y exporta {len(exported)} "
                            f"'<Modulo>FunctionName' ({exported})")
    return problems


def unconsumed_exports(rows: Sequence[ContractRow], templates: Sequence[Tpl], env: Optional[str]) -> List[str]:
    """Exports del contrato que ninguna plantilla de la salida importa (hallazgo informativo)."""
    contract_env = reference_environment(templates, env)
    imported = set()
    for tpl in templates:
        imported.update(names_of("imports", tpl, env)[0])
    findings = set()
    for row in rows:
        for tpl in row.exporter_templates(templates):
            names = names_of("exports", tpl, env)[0]
            for _text, regex in row.regexes(contract_env):
                findings.update(
                    f"fila {row.number}: {name} ({tpl.label}); consumidores según el diseño: {', '.join(row.consumers)}"
                    for name in names if regex.fullmatch(name) and name not in imported)
    return sorted(findings)


#: Fila 5 de la tabla (Skill 04): plantilla exportadora, plantilla consumidora y nombres (sin el prefijo de la pila).
S3_TEMPLATE = "template-s3.yaml"
PRESIGNED_TEMPLATE = "template-presigned-lambda.yaml"
BUCKET_EXPORTS = ("BucketName", "BucketArn")


def bucket_contract_problems(templates: Sequence[Tpl], env: Optional[str]) -> List[str]:
    """
    Problemas de la fila 5: `template-s3.yaml` debe exportar `${AWS::StackName}-BucketName` y `-BucketArn`, y la función
    prefirmada (`template-presigned-lambda.yaml`) debe importar exactamente esos dos nombres de la pila del bucket
    (a través de `BucketStackName`) y nada más: el ARN del authorizer del Skill 03 llega por el parámetro
    `AuthorizerFunctionArn` y no por `Fn::ImportValue`, de modo que el Skill 04 no se acopla al 03 (R25.2).
    """
    own = of_skill(templates, SKILL_04_FOLDER)
    problems: List[str] = []
    found: Dict[str, Tpl] = {}
    for rel in (S3_TEMPLATE, PRESIGNED_TEMPLATE):
        matches = [tpl for tpl in own if tpl.rel == rel]
        if len(matches) != 1:
            problems.append(f"el Skill {SKILL_04_FOLDER} generó {len(matches)} plantillas '{rel}' (se esperaba una)")
        else:
            found[rel] = matches[0]
    if problems:
        return problems
    bucket, function = found[S3_TEMPLATE], found[PRESIGNED_TEMPLATE]
    expected = {f"{STACK_NAME}-{name}" for name in BUCKET_EXPORTS}
    exported, errors = names_of("exports", bucket, env)
    problems += errors
    imported, errors = names_of("imports", function, env)
    problems += errors
    problems += [f"{bucket.label} no exporta '{name}' (exporta: {exported})" for name in sorted(expected - set(exported))]
    problems += [f"{function.label} no importa '{name}' (importa: {imported})" for name in sorted(expected - set(imported))]
    problems += [f"{function.label} importa '{name}', que no es BucketName ni BucketArn del bucket: el Skill 04 no importa "
                 f"nada de otro Skill (el ARN del authorizer llega por parámetro)" for name in sorted(set(imported) - expected)]
    return problems


# ---------------------------------------------------------------------------
# Parametrización
# ---------------------------------------------------------------------------

ENVIRONMENTS = [pytest.param(None, id="entorno-por-defecto"), pytest.param(ALT_ENVIRONMENT, id="entorno-staging")]


def consumer_params() -> list:
    """(Skill, escenario) que importan: los Skills 02 y 03, y los 04 y 05 registrados."""
    params = [
        pytest.param((SKILL_02_FOLDER, "referencia"), id="skill-02-persistence"),
        pytest.param((SKILL_03_FOLDER, "referencia"), id="skill-03-referencia"),
        pytest.param((SKILL_03_FOLDER, "tres-destinos"), id="skill-03-tres-destinos"),
    ]
    params += [pytest.param((entry.folder, "referencia"), id=entry.folder) for entry in later_entries()]
    return params


ROW_PARAMS = [pytest.param(row, id=f"fila-{row.number}-{row.exporter.rstrip('/').removesuffix('.yaml')}")
              for row in ACTIVE_ROWS]
SCENARIO_PARAMS = [pytest.param("referencia"), pytest.param("tres-destinos")]


# ---------------------------------------------------------------------------
# Comprobaciones sobre la salida real de los Skills
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("env", ENVIRONMENTS)
@pytest.mark.parametrize("consumer", consumer_params())
def test_every_import_value_is_exported_by_a_template_of_the_same_or_an_earlier_skill(consumer, env, skill_outputs):
    """**Validates: Requirements 10.1, 12.1**"""
    skill, scenario = consumer
    templates = skill_outputs[scenario].templates
    consumers = of_skill(templates, skill)
    if skill in (SKILL_02_FOLDER, SKILL_03_FOLDER):
        # Que la prueba no pase vacía: estos Skills generan plantillas y estas importan nombres de otras pilas.
        assert consumers, f"{skill} no generó ninguna plantilla *.yaml"
        assert any(names_of("imports", tpl, env)[0] for tpl in consumers), (
            f"Ninguna plantilla de {skill} contiene un Fn::ImportValue: no hay contrato que comprobar")
    problems = unexported_imports(consumers, providers_for(skill, templates), env)
    assert problems == [], "\n".join(problems)


@pytest.mark.parametrize("env", ENVIRONMENTS)
@pytest.mark.parametrize("consumer", consumer_params())
def test_every_import_value_follows_the_design_contract_table(consumer, env, skill_outputs):
    """**Validates: Requirements 10.1, 12.1**"""
    skill, scenario = consumer
    templates = skill_outputs[scenario].templates
    problems = import_contract_problems(of_skill(templates, skill), templates, ACTIVE_ROWS, env)
    assert problems == [], "\n".join(problems)


@pytest.mark.parametrize("env", ENVIRONMENTS)
@pytest.mark.parametrize("row", ROW_PARAMS)
def test_the_exporter_of_each_contract_row_exports_the_documented_names(row, env, skill_outputs):
    """**Validates: Requirements 10.1, 12.1**"""
    problems = row_problems(row, skill_outputs["referencia"].templates, env)
    assert problems == [], "\n".join(problems)


def test_every_phase_template_exports_one_function_name_per_function_and_the_api_id(skill_outputs):
    """**Validates: Requirements 10.1**"""
    problems = function_export_problems(skill_outputs["referencia"].templates, None)
    assert problems == [], "\n".join(problems)


def test_the_fargate_template_takes_the_vpc_outputs_by_import_or_by_parameter(skill_outputs):
    """**Validates: Requirements 12.1**"""
    templates = skill_outputs["tres-destinos"].templates
    fargate = next((tpl for tpl in templates if tpl.skill == SKILL_03_FOLDER and tpl.rel == "compute/template-fargate.yaml"), None)
    assert fargate is not None, (
        f"El Skill 03 no generó compute/template-fargate.yaml para un manifiesto con un endpoint fargate "
        f"(archivos: {[t.rel for t in of_skill(templates, SKILL_03_FOLDER)]})")
    contract_env = reference_environment(templates, None)
    vpc_exports = next(names_of("exports", tpl, None)[0] for tpl in templates
                       if tpl.skill == SKILL_02_FOLDER and tpl.rel == "template-vpc.yaml")
    imported = names_of("imports", fargate, None)[0]
    declared = set(fargate.template.get("Parameters") or {})
    problems = []
    for name in ("PrivateSubnet1", "PrivateSubnet2", "LambdaSG"):
        export = f"{contract_env}-{name}"
        if export not in vpc_exports:
            problems.append(f"template-vpc.yaml del Skill 02 no exporta '{export}'")
        if name not in declared and export not in imported:
            problems.append(f"{fargate.label} ni declara el parámetro '{name}' ni importa '{export}'")
    assert problems == [], "\n".join(problems)


@pytest.mark.parametrize("env", ENVIRONMENTS)
def test_the_presigned_function_imports_exactly_the_bucket_name_and_arn_the_s3_template_exports(env, skill_outputs):
    """**Validates: Requirements 14.2, 25.2**"""
    problems = bucket_contract_problems(skill_outputs["referencia"].templates, env)
    assert problems == [], "\n".join(problems)


@pytest.mark.parametrize("env", ENVIRONMENTS)
@pytest.mark.parametrize("scenario", SCENARIO_PARAMS)
def test_no_export_name_is_declared_by_two_different_stacks(scenario, env, skill_outputs):
    """**Validates: Requirements 10.1, 12.1**"""
    problems = duplicate_exports(skill_outputs[scenario].templates, env)
    assert problems == [], "\n".join(problems)


def test_report_contract_exports_that_no_template_imports(skill_outputs):
    """Hallazgo informativo (no falla): exports del contrato sin importador en la salida actual."""
    findings = unconsumed_exports(ACTIVE_ROWS, skill_outputs["referencia"].templates, None)
    if findings:
        warnings.warn("Exports del contrato que ninguna plantilla importa todavía (hallazgo, no es un fallo):\n  "
                      + "\n  ".join(findings), UserWarning, stacklevel=1)


def _design_rows() -> List[List[str]]:
    text = DESIGN.read_text(encoding="utf-8-sig")
    start = text.index(DESIGN_SECTION)
    end = text.find("\n## ", start)
    rows = []
    for line in text[start:end if end != -1 else None].splitlines():
        if line.startswith("|") and not set(line) <= set("|- "):
            rows.append([cell.strip() for cell in line.strip().strip("|").split("|")])
    return rows[1:]  # sin el encabezado


def test_the_contract_table_of_this_test_matches_design_md():
    """**Validates: Requirements 10.1, 12.1**"""
    assert DESIGN.is_file(), f"Falta {DESIGN}"
    rows = _design_rows()
    problems = []
    if len(rows) != len(CONTRACT):
        problems.append(f"design.md tiene {len(rows)} filas en la tabla y esta prueba {len(CONTRACT)}")
    for cells, row in zip(rows, CONTRACT):
        design_exports = {re.sub(r"^\$\{[^}]+\}", "", token) for token in re.findall(r"`([^`]+)`", cells[0])}
        contract_exports = {re.sub(r"^\$\{[^}]+\}", "", pattern) for pattern in row.patterns}
        if design_exports != contract_exports:
            problems.append(f"fila {row.number}: exports del diseño {sorted(design_exports)} != de la prueba {sorted(contract_exports)}")
        if row.exporter.endswith(".yaml") and row.exporter not in cells[1]:
            problems.append(f"fila {row.number}: el diseño no nombra a {row.exporter} como exportador ({cells[1]!r})")
        if f"Skill 0{skill_number(row.exporter_skill)}" not in cells[1]:
            problems.append(f"fila {row.number}: el exportador del diseño ({cells[1]!r}) no es del {row.exporter_skill}")
        design_consumers = cells[2].replace("`", "").lower()
        problems += [f"fila {row.number}: el diseño no lista al consumidor {consumer!r} ({cells[2]!r})"
                     for consumer in row.consumers if consumer.lower() not in design_consumers]
    assert problems == [], "\n".join(problems)


# ---------------------------------------------------------------------------
# Controles del arnés: plantillas sintéticas en memoria
# ---------------------------------------------------------------------------

def _sub(text: str) -> Dict[str, Any]:
    return {"Fn::Sub": text}


def _nodes(node: Any) -> List[Any]:
    """Todos los nodos (diccionarios, listas y valores) de un árbol de plantilla."""
    found = [node]
    if isinstance(node, dict):
        for value in node.values():
            found += _nodes(value)
    elif isinstance(node, list):
        for value in node:
            found += _nodes(value)
    return found


def synthetic(skill: str, rel: str, exports: Sequence[Any] = (), imports: Sequence[Any] = (),
              parameters: Optional[Dict[str, Any]] = None) -> Tpl:
    """Plantilla mínima con `EnvironmentName` (por defecto `taller`), los exports y las importaciones dados."""
    template = {
        "Parameters": {"EnvironmentName": {"Type": "String", "Default": "taller"}} if parameters is None else parameters,
        "Resources": {f"Consumer{index}": {"Type": "AWS::SSM::Parameter",
                                           "Properties": {"Type": "String", "Value": {"Fn::ImportValue": expr}}}
                      for index, expr in enumerate(imports)},
        "Outputs": {f"Out{index}": {"Value": "x", "Export": {"Name": expr}} for index, expr in enumerate(exports)},
    }
    return Tpl(skill, rel, template)


VPC_EXPORTS = [_sub(_ENV + name) for name in ("VPCId", "PrivateSubnet1", "PrivateSubnet2", "LambdaSG", "RDSSG")]


def test_control_flags_an_import_without_an_export_and_keeps_the_valid_ones():
    provider = synthetic(SKILL_02_FOLDER, "template-vpc.yaml", exports=VPC_EXPORTS)
    consumer = synthetic(SKILL_03_FOLDER, "template-api-gateway.yaml",
                         imports=[_sub("${EnvironmentName}-VPCId"), _sub("${EnvironmentName}-NoSuchExport")])
    problems = unexported_imports([consumer], [provider, consumer], None)
    assert len(problems) == 1 and "taller-NoSuchExport" in problems[0], problems


@pytest.mark.parametrize("expr", [
    "taller-VPCId",
    _sub("${EnvironmentName}-VPCId"),
    {"Fn::Sub": ["${Prefix}-VPCId", {"Prefix": {"Ref": "EnvironmentName"}}]},
], ids=["texto", "sub-con-parametro", "sub-con-variables"])
def test_control_accepts_every_valid_import_form(expr):
    provider = synthetic(SKILL_02_FOLDER, "template-vpc.yaml", exports=VPC_EXPORTS)
    consumer = synthetic(SKILL_03_FOLDER, "template-api-gateway.yaml", imports=[expr])
    assert unexported_imports([consumer], [provider], None) == []


def test_control_flags_a_hardcoded_environment_name_only_under_another_environment():
    provider = synthetic(SKILL_02_FOLDER, "template-vpc.yaml", exports=VPC_EXPORTS)
    consumer = synthetic(SKILL_03_FOLDER, "template-api-gateway.yaml", imports=["taller-VPCId"])
    assert unexported_imports([consumer], [provider], None) == []
    problems = unexported_imports([consumer], [provider], ALT_ENVIRONMENT)
    assert len(problems) == 1 and "taller-VPCId" in problems[0], problems


@pytest.mark.parametrize("expr", [
    _sub("${NoDefault}-VPCId"),
    {"Ref": "NoDefault"},
    {"Fn::Join": ["-", ["taller", "VPCId"]]},
], ids=["sub-sin-valor-por-defecto", "ref-sin-valor-por-defecto", "fn-join"])
def test_control_reports_an_import_name_it_cannot_resolve_instead_of_ignoring_it(expr):
    provider = synthetic(SKILL_02_FOLDER, "template-vpc.yaml", exports=VPC_EXPORTS)
    parameters = {"EnvironmentName": {"Type": "String", "Default": "taller"}, "NoDefault": {"Type": "String"}}
    consumer = synthetic(SKILL_03_FOLDER, "template-api-gateway.yaml", imports=[expr], parameters=parameters)
    problems = unexported_imports([consumer], [provider], None)
    assert len(problems) == 1 and "no pudo resolver" in problems[0], problems


def test_control_flags_duplicate_exports_and_accepts_alternative_api_templates():
    shared = [_sub("${EnvironmentName}-ApiId")]
    # Alternativas de la misma pila de API: no son duplicado.
    alternatives = [synthetic(SKILL_03_FOLDER, rel, exports=shared)
                    for rel in ("template-api-gateway.yaml", "phases/template-api-phase-1.yaml",
                                "rollback/template-api-phase-1-without-auth.yaml")]
    assert duplicate_exports(alternatives, None) == []
    # Dos pilas distintas del mismo Skill, o de Skills distintos, con el mismo nombre.
    other_stack = synthetic(SKILL_03_FOLDER, "compute/template-fargate.yaml", exports=shared)
    problems = duplicate_exports(alternatives + [other_stack], None)
    assert len(problems) == 1 and "taller-ApiId" in problems[0], problems
    cross_skill = synthetic(SKILL_02_FOLDER, "template-vpc.yaml", exports=shared)
    assert len(duplicate_exports(alternatives + [cross_skill], None)) == 1
    # El mismo nombre dos veces dentro de una misma plantilla.
    twice = synthetic(SKILL_02_FOLDER, "template-rds.yaml", exports=[_sub("${EnvironmentName}-DBName")] * 2)
    problems = duplicate_exports([twice], None)
    assert len(problems) == 1 and "más de una vez" in problems[0], problems


def test_control_flags_a_contract_export_missing_in_the_exporter_template():
    row = CONTRACT[0]
    complete = synthetic(SKILL_02_FOLDER, "template-vpc.yaml", exports=VPC_EXPORTS)
    assert row_problems(row, [complete], "taller") == []
    incomplete = synthetic(SKILL_02_FOLDER, "template-vpc.yaml", exports=VPC_EXPORTS[:-1])
    problems = row_problems(row, [incomplete], "taller")
    assert len(problems) == 1 and "taller-RDSSG" in problems[0], problems
    absent = row_problems(row, [], "taller")
    assert len(absent) == 1 and "no generó" in absent[0], absent


def test_control_flags_an_import_the_table_does_not_document_or_the_documented_exporter_lacks():
    vpc = synthetic(SKILL_02_FOLDER, "template-vpc.yaml", exports=VPC_EXPORTS)
    extra = synthetic(SKILL_02_FOLDER, "template-rds.yaml", exports=[_sub("${EnvironmentName}-Surprise")])
    rows = CONTRACT[:3]
    ok = synthetic(SKILL_03_FOLDER, "template-api-gateway.yaml", imports=[_sub("${EnvironmentName}-VPCId")])
    assert import_contract_problems([ok], [vpc, extra, ok], rows, "taller") == []
    undocumented = synthetic(SKILL_03_FOLDER, "template-api-gateway.yaml", imports=[_sub("${EnvironmentName}-Surprise")])
    problems = import_contract_problems([undocumented], [vpc, extra, undocumented], rows, "taller")
    assert len(problems) == 1 and "no documenta" in problems[0], problems
    # La fila 1 atribuye `VPCId` a template-vpc.yaml: si otra plantilla lo exporta y esa no, falla.
    vpc_without = synthetic(SKILL_02_FOLDER, "template-vpc.yaml", exports=VPC_EXPORTS[1:])
    impostor = synthetic(SKILL_02_FOLDER, "template-rds.yaml", exports=[_sub("${EnvironmentName}-VPCId")])
    problems = import_contract_problems([ok], [vpc_without, impostor, ok], rows, "taller")
    assert len(problems) == 1 and "esa plantilla no lo exporta" in problems[0], problems


def test_control_phase_export_patterns_accept_a_module_name_and_nothing_else():
    regexes = dict(ROW_PHASES.regexes("taller"))
    function_name = regexes["taller-<Modulo>FunctionName"]
    assert function_name.fullmatch("taller-ClientesFunctionName")
    assert not function_name.fullmatch("taller-FunctionName")
    assert not function_name.fullmatch("staging-ClientesFunctionName")
    ok = synthetic(SKILL_03_FOLDER, "phases/template-api-phase-1.yaml",
                   exports=[_sub("${EnvironmentName}-ApiId"), _sub("${EnvironmentName}-AuthFunctionName")])
    ok.template["Resources"]["AuthFunction"] = {"Type": "AWS::Serverless::Function", "Properties": {}}
    assert function_export_problems([ok], "taller") == []
    without_api_id = synthetic(SKILL_03_FOLDER, "phases/template-api-phase-1.yaml",
                               exports=[_sub("${EnvironmentName}-AuthFunctionName")])
    without_api_id.template["Resources"]["AuthFunction"] = {"Type": "AWS::Serverless::Function", "Properties": {}}
    assert len(function_export_problems([without_api_id], "taller")) == 1
    without_functions = synthetic(SKILL_03_FOLDER, "phases/template-api-phase-1.yaml", exports=[_sub("${EnvironmentName}-ApiId")])
    without_functions.template["Resources"]["AuthFunction"] = {"Type": "AWS::Serverless::Function", "Properties": {}}
    assert len(function_export_problems([without_functions], "taller")) == 1
    assert len(function_export_problems([], "taller")) == 1  # sin plantillas de fase


def test_control_reports_contract_exports_nobody_imports():
    vpc = synthetic(SKILL_02_FOLDER, "template-vpc.yaml", exports=VPC_EXPORTS)
    consumer = synthetic(SKILL_03_FOLDER, "template-api-gateway.yaml", imports=[_sub("${EnvironmentName}-VPCId")])
    findings = unconsumed_exports(CONTRACT[:1], [vpc, consumer], "taller")
    assert sorted(f.split(" (")[0] for f in findings) == [
        "fila 1: taller-LambdaSG", "fila 1: taller-PrivateSubnet1", "fila 1: taller-PrivateSubnet2", "fila 1: taller-RDSSG"]


def test_control_stack_name_exports_resolve_with_the_marker():
    s3 = synthetic(SKILL_04_FOLDER, "template-s3.yaml", exports=[_sub("${AWS::StackName}-BucketName"), _sub("${AWS::StackName}-BucketArn")])
    assert row_problems(CONTRACT[4], [s3], "taller") == []
    only_name = synthetic(SKILL_04_FOLDER, "template-s3.yaml", exports=[_sub("${AWS::StackName}-BucketName")])
    problems = row_problems(CONTRACT[4], [only_name], "taller")
    assert len(problems) == 1 and "BucketArn" in problems[0], problems


BUCKET_STACK_PARAMETERS = {
    "EnvironmentName": {"Type": "String", "Default": "taller"},
    "BucketStackName": {"Type": "String", "Default": "upload-s3-stack"},
}
S3_EXPORTS = [_sub("${AWS::StackName}-BucketName"), _sub("${AWS::StackName}-BucketArn")]


def _presigned(imports: Sequence[Any]) -> Tpl:
    return synthetic(SKILL_04_FOLDER, PRESIGNED_TEMPLATE, imports=imports, parameters=BUCKET_STACK_PARAMETERS)


def test_control_bucket_contract_accepts_the_pair_that_matches_through_the_stack_name_parameter():
    bucket = synthetic(SKILL_04_FOLDER, S3_TEMPLATE, exports=S3_EXPORTS)
    function = _presigned([_sub("${BucketStackName}-BucketName"), _sub("${BucketStackName}-BucketArn")])
    for env in (None, ALT_ENVIRONMENT):
        assert bucket_contract_problems([bucket, function], env) == []
    # Por qué hace falta STACK_NAME_PARAMETERS: con el valor por defecto del parámetro la importación no se parece al export.
    unbound = cfn.imports(function.template, {"AWS::StackName": STACK_NAME})
    assert unbound == ["upload-s3-stack-BucketArn", "upload-s3-stack-BucketName"], unbound


@pytest.mark.parametrize("imports, expected", [
    ([_sub("${BucketStackName}-BucketArn")], ["no importa", "BucketName"]),
    ([_sub("${BucketStackName}-BucketName")], ["no importa", "BucketArn"]),
    ([_sub("${BucketStackName}-BucketName"), _sub("${BucketStackName}-BucketArn"),
      _sub("${EnvironmentName}-AuthorizerFunctionArn")], ["importa 'taller-AuthorizerFunctionArn'", "no importa nada de otro Skill"]),
    ([_sub("${BucketStackName}-BucketName"), _sub("${BucketStackName}-BucketArn"),
      _sub("${BucketStackName}-BucketDomainName")], ["importa '<AWS::StackName>-BucketDomainName'"]),
    (["upload-s3-stack-BucketName", "upload-s3-stack-BucketArn"], ["no importa '<AWS::StackName>-BucketName'", "importa 'upload-s3-stack-BucketArn'"]),
], ids=["sin-BucketName", "sin-BucketArn", "importa-del-skill-03", "importa-otro-export-del-bucket", "nombre-de-pila-escrito-a-mano"])
def test_control_bucket_contract_flags_a_function_that_does_not_import_exactly_the_bucket_name_and_arn(imports, expected):
    bucket = synthetic(SKILL_04_FOLDER, S3_TEMPLATE, exports=S3_EXPORTS)
    problems = bucket_contract_problems([bucket, _presigned(imports)], None)
    assert problems, "el contrato incumplido pasó sin avisos"
    text = "\n".join(problems)
    assert all(fragment in text for fragment in expected), problems


def test_control_bucket_contract_flags_a_bucket_template_that_lacks_an_export_or_a_missing_template():
    function = _presigned([_sub("${BucketStackName}-BucketName"), _sub("${BucketStackName}-BucketArn")])
    only_name = synthetic(SKILL_04_FOLDER, S3_TEMPLATE, exports=S3_EXPORTS[:1])
    problems = bucket_contract_problems([only_name, function], None)
    assert len(problems) == 1 and "no exporta '<AWS::StackName>-BucketArn'" in problems[0], problems
    absent = bucket_contract_problems([function], None)
    assert len(absent) == 1 and "generó 0 plantillas 'template-s3.yaml'" in absent[0], absent
    assert len(bucket_contract_problems([], None)) == 2


def test_control_detects_a_renamed_import_in_the_real_skill_03_api_template(skill_outputs):
    """Sobre la plantilla real del Skill 03: renombrar una importación en memoria hace fallar la comprobación."""
    templates = skill_outputs["referencia"].templates
    api = next(tpl for tpl in templates if tpl.skill == SKILL_03_FOLDER and tpl.rel == "template-api-gateway.yaml")
    providers = providers_for(SKILL_03_FOLDER, templates)
    assert unexported_imports([api], providers, None) == []

    mutated = copy.deepcopy(api.template)
    renamed = 0
    for node in _nodes(mutated):
        if isinstance(node, dict) and "Fn::ImportValue" in node:
            if cfn.resolve(node["Fn::ImportValue"], {"EnvironmentName": "taller"}).endswith("-AuthorizerFunctionArn"):
                node["Fn::ImportValue"] = _sub("${EnvironmentName}-AuthorizerFunctionArnX")
                renamed += 1
    assert renamed >= 1, "La plantilla real ya no importa el ARN del authorizer: actualizar este control"
    problems = unexported_imports([Tpl(api.skill, api.rel, mutated)], providers, None)
    assert len(problems) == 1 and "taller-AuthorizerFunctionArnX" in problems[0], problems
    assert len(import_contract_problems([Tpl(api.skill, api.rel, mutated)], templates, ACTIVE_ROWS, None)) >= 1
