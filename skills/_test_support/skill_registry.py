"""
skill_registry.py: registro de los Skills sometidos a las pruebas transversales y ayudantes
para ejecutarlos (T1 a T6 de design.md; R24.3 a R24.5, R25.2, R25.5, R27.1, R28, R29).

Cada bloque de Skill añade su entrada en su tarea "Registrar el Skill" (rojo transversal) y la
agrega a `GATED_SKILLS`. Desde ese momento, las pruebas `test_independence.py`,
`test_determinism.py`, `test_docs_match_outputs.py`, `test_generated_output_policy.py`,
`test_reference_templates.py`, `test_no_network_no_aws.py`, `test_spec_per_skill.py` y
`test_no_stale_xfail.py` se ejecutan sobre ese Skill y su puerta de salida exige que pasen.

Ejemplo de entrada (la del Skill 02 cuando se registre):

    SKILL_02 = SkillEntry(
        folder="skill-02-persistence",
        script="generate_persistence.py",
        args=("--manifest", "{manifest}", "--monolith", "{monolith}", "--output", "{out}"),
        templates=("template-vpc.reference.yaml", "template-rds.reference.yaml"),
    )
    GATED_SKILLS = [SKILL_02]

Campos de `SkillEntry`:
  folder       carpeta del Skill dentro de `skills/` (por ejemplo `skill-02-persistence`).
  script       script de entrada dentro de `<folder>/scripts/`.
  args         argumentos estándar del script. Cada elemento admite estos marcadores:
                 {manifest}  manifiesto de prueba versionado (`manifest`, ruta desde la raíz del repositorio)
                 {monolith}  monolito de referencia (`monolith`, ruta desde la raíz del repositorio)
                 {out}       directorio de salida, nuevo, dentro de un directorio temporal
                 {work}      directorio temporal de la ejecución (contiene a `{out}`)
               Deben fijar toda opción que, por defecto, dependa del azar o del reloj, para que
               dos ejecuciones usen exactamente las mismas opciones (R27.1).
  templates    archivos que `<folder>/templates/` debe contener (Plantillas_Referencia y esquemas).
               Una Plantilla_Referencia de IaC se llama `<tipo>.reference.yaml` y cubre a toda
               plantilla generada cuyo nombre sea `<tipo>.yaml` o `<tipo>-<variante>.yaml`
               (por ejemplo `template-api-phase.reference.yaml` cubre
               `phases/template-api-phase-1.yaml`).
  spec_folder  carpeta de la especificación en `.kiro/specs/`; por defecto, igual a `folder`.
  manifest     manifiesto versionado que alimenta al Skill (por defecto el del Monolito_Referencia).
  monolith     directorio del monolito de referencia.

El script se ejecuta como subproceso con el directorio temporal como directorio de trabajo, sin
`PYTHONIOENCODING`, `PYTHONUTF8` ni `PYTHONPATH` (R26.1). Lo que el Skill crea es todo lo que
queda bajo `{out}`.

Con `GATED_SKILLS` vacía, `gated_params()` entrega un único valor `None` y cada prueba debe
terminar sin comprobar nada: así la lista vacía no añade omisiones ni cambia la línea base.
"""
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Tuple

import pytest

REPO = Path(__file__).resolve().parents[2]
SKILLS_DIR = REPO / "skills"
SPECS_DIR = REPO / ".kiro" / "specs"

DEFAULT_MANIFEST = "monolith/migration-manifest.json"
DEFAULT_MONOLITH = "monolith"

#: Identificador de la única prueba que se genera mientras no hay Skills registrados.
NO_SKILLS_ID = "sin-skills-registrados"

#: Variables de entorno que los Skills no deben necesitar (R26.1).
_ENV_NOT_TO_INHERIT = ("PYTHONIOENCODING", "PYTHONUTF8", "PYTHONPATH")


@dataclass(frozen=True)
class SkillEntry:
    """Un Skill con puerta de salida: dónde está y cómo se ejecuta de forma estándar."""
    folder: str
    script: str
    args: Tuple[str, ...]
    templates: Tuple[str, ...] = ()
    spec_folder: str = ""
    manifest: str = DEFAULT_MANIFEST
    monolith: str = DEFAULT_MONOLITH

    @property
    def skill_dir(self) -> Path:
        return SKILLS_DIR / self.folder

    @property
    def scripts_dir(self) -> Path:
        return self.skill_dir / "scripts"

    @property
    def script_path(self) -> Path:
        return self.scripts_dir / self.script

    @property
    def templates_dir(self) -> Path:
        return self.skill_dir / "templates"

    @property
    def spec_dir(self) -> Path:
        return SPECS_DIR / (self.spec_folder or self.folder)

    def command_args(self, work: Path, out: Path) -> List[str]:
        """Argumentos estándar con los marcadores resueltos."""
        values = {
            "manifest": str(REPO / self.manifest),
            "monolith": str(REPO / self.monolith),
            "out": str(out),
            "work": str(work),
        }
        return [str(arg).format(**values) for arg in self.args]


#: Skill 01 (tarea 4.10, rojo transversal). Es el único Skill que produce el manifiesto en lugar de
#: recibirlo: sus argumentos no usan `{manifest}`. Reciben el monolito de referencia (`--path`) y la
#: ruta del manifiesto de salida (`--output`, un archivo y no una carpeta) dentro de `{out}`.
#:
#: El Analizador no genera IaC: su salida es un único JSON. El registro lo expresa sin cambiar las
#: pruebas transversales: `templates` no lista ninguna `*.reference.yaml` (el esquema y el ejemplo
#: del manifiesto son JSON). Así, `test_reference_templates_pass_cfn_lint` no tiene ningún `.yaml`
#: que pasar por cfn-lint y `test_every_generated_iac_artifact_type_has_a_reference_template` no
#: encuentra plantillas generadas. Lo que sí aplica de `test_reference_templates.py` es
#: `test_the_expected_reference_files_exist_in_templates` (R24.3: el esquema y el ejemplo existen).
#: Por la misma razón, las pruebas de `test_generated_output_policy.py` sobre plantillas YAML
#: (R28.1 a R28.3) y sobre guías (R28.5) no tienen nada que comprobar. La de la advertencia de
#: revisión (R28.4) sí aplica al manifiesto, que la lleva en el campo `_warning`.
SKILL_01 = SkillEntry(
    folder="skill-01-analyzer",
    script="analyze_monolith.py",
    args=("--path", "{monolith}", "--output", "{out}/migration-manifest.json", "--analyzed-at", "2026-01-01T00:00:00+00:00"),
    templates=("migration-manifest.schema.json", "migration-manifest.example.json"),
    spec_folder="skill-01-analyzer",
)

#: Skill 02 (tarea 7.11, rojo transversal). Recibe el manifiesto y el monolito y escribe bajo `{out}` el
#: contrato de salida de `design.md` (sección "Skill 02"): 12 rutas fijas y un módulo por archivo de modelos.
#: Las 12 rutas fijas son `template-vpc.yaml`, `template-rds.yaml`, `template-ssm.yaml`,
#: `DEPLOYMENT_GUIDE.md`, `sql-portability-report.json`, `db-layer/models/__init__.py`,
#: `db-layer/models/base.py`, `db-layer/connection.py`, `alembic/alembic.ini`, `alembic/env.py`,
#: `alembic/script.py.mako` y `alembic/versions/0001_initial.py`; el módulo por archivo de modelos es
#: `db-layer/models/<modulo>.py`. `SkillEntry` no declara las rutas esperadas: la Property 8 compara lo que
#: dice `SKILL.md` con lo que el script crea.
#:
#: Las opciones `--db-name` y `--vpc-cidr` se omiten: sus valores por defecto son constantes del script,
#: de modo que dos ejecuciones usan las mismas opciones (R27.1). A diferencia del Skill 01, el Skill 02
#: genera IaC (plantillas SAM), de modo que aplica `test_reference_templates.py` completo: cada tipo de
#: artefacto (`template-vpc`, `template-rds`, `template-ssm`) lleva su `<tipo>.reference.yaml`, que cubre a
#: `<tipo>.yaml` y a `<tipo>-<variante>.yaml` de la salida. El script no recibe una opción de fecha fija:
#: la guía debe llevar la fecha solo en una línea que empiece por `Fecha de generación:` (D-16).
SKILL_02 = SkillEntry(
    folder="skill-02-persistence",
    script="generate_persistence.py",
    args=("--manifest", "{manifest}", "--monolith", "{monolith}", "--output", "{out}"),
    templates=("template-vpc.reference.yaml", "template-rds.reference.yaml", "template-ssm.reference.yaml"),
    spec_folder="skill-02-persistence",
)

#: Skill 03 (tarea 10.14, rojo transversal). Recibe solo el manifiesto (`--manifest`) y escribe bajo `{out}`
#: (`--output`) el contrato de salida de `design.md` (sección "Skill 03, contrato"): seis rutas fijas
#: (`template-api-gateway.yaml`, que es la fase 0, `template-authorizer.yaml`, `authorizer/lambda_function.py`,
#: `authorizer/requirements.txt`, `routing-rules.json` y `DEPLOYMENT_GUIDE.md`), `phases/template-api-phase-<k>.yaml`
#: para k = 1..N, `rollback/template-api-phase-<k>-without-<modulo>.yaml` para cada par (k, módulo migrado en k) y
#: `compute/template-fargate.yaml` y `compute/template-app-runner.yaml` solo si el manifiesto tiene endpoints con ese
#: destino. Para el Monolito_Referencia: N = 5, 15 plantillas de rollback (5 + 4 + 3 + 2 + 1) y ninguna plantilla de
#: Fargate ni App Runner (26 archivos). `SkillEntry` no declara las rutas esperadas: las fijan las pruebas del Skill
#: (`test_s03_phases.py`, `test_s03_rollback.py`, `test_s03_compute_templates.py` y `test_s03_cli_and_guide.py`) y la
#: Property 8 compara lo que dice `SKILL.md` con lo que el script crea.
#:
#: Las opciones `--api-stage` y `--monolith-url` se omiten: sus valores por defecto son constantes del script, de modo
#: que dos ejecuciones usan las mismas opciones (R27.1); `--jwt-secret` está obsoleta y se ignora, y
#: `--uploads-integration` (por defecto `module`) la añade la tarea 10.19. El script no recibe una opción de fecha
#: fija: la guía debe llevar la fecha solo en una línea que empiece por `Fecha de generación:` (D-16).
#:
#: Como el Skill 03 genera IaC (plantillas SAM), aplica `test_reference_templates.py` completo. Los cinco tipos de
#: artefacto que fija `design.md` como Plantillas_Referencia del Skill (tarea 10.20) caben en la convención
#: `<tipo>.reference.yaml`, que cubre a `<tipo>.yaml` y a `<tipo>-<variante>.yaml` en cualquier carpeta de la salida:
#: `template-api-gateway` (fase 0), `template-api-phase` (cubre `phases/template-api-phase-<k>.yaml` y
#: `rollback/template-api-phase-<k>-without-<modulo>.yaml`), `template-authorizer`, `template-fargate` y
#: `template-app-runner` (cubren `compute/template-fargate.yaml` y `compute/template-app-runner.yaml`). No hizo falta
#: cambiar ninguna prueba transversal.
SKILL_03 = SkillEntry(
    folder="skill-03-strangler",
    script="generate_strangler.py",
    args=("--manifest", "{manifest}", "--output", "{out}"),
    templates=(
        "template-api-gateway.reference.yaml",
        "template-api-phase.reference.yaml",
        "template-authorizer.reference.yaml",
        "template-fargate.reference.yaml",
        "template-app-runner.reference.yaml",
    ),
    spec_folder="skill-03-strangler",
)

#: Skill 04 (tarea 13.9, rojo transversal). Recibe solo el manifiesto (`--manifest`) y escribe bajo `{out}` (`--output`)
#: el contrato de salida de `design.md` (sección "Skill 04, contrato"): siete rutas fijas, `template-s3.yaml`,
#: `template-presigned-lambda.yaml`, `presigned-function/lambda_function.py`, `presigned-function/requirements.txt`,
#: `STORAGE_STRATEGY_EVALUATION.md`, `MIGRATION_GUIDE.md` y `DEPLOYMENT_GUIDE.md`. La salida no depende del manifiesto
#: más allá de la detección del endpoint con `AP-local-filesystem` (el Monolito_Referencia tiene uno; sin ninguno el script
#: termina con código 2). `SkillEntry` no declara las rutas esperadas: las fijan las pruebas del Skill
#: (`test_s04_detection_cli_guides.py` y `test_s04_strategy_evaluation.py`) y la Property 8 compara lo que dice
#: `SKILL.md` con lo que el script crea.
#:
#: El registro no pasa `--bucket-name`: su valor por defecto es un hash determinista del contenido del manifiesto sin el
#: bloque `metadata` (`taller-uploads-<8 hexadecimales del SHA-256>`), de modo que dos ejecuciones con el mismo
#: manifiesto y las mismas opciones dan los mismos archivos (R27.1; decisión aprobada de la fila 10 de
#: `docs/ITERACION_SKILL_04.md`), que es lo que comprueba `test_determinism.py`. Tampoco pasa `--max-file-size`,
#: `--allowed-extensions` ni `--allowed-origins`: sus valores por defecto son constantes del script. El script no
#: recibe una opción de fecha fija: las guías deben llevar la fecha solo en una línea que empiece por
#: `Fecha de generación:` (D-16).
#:
#: Como el Skill 04 genera IaC (plantillas SAM), aplica `test_reference_templates.py` completo. Los dos tipos de artefacto
#: que fija `design.md` como Plantillas_Referencia (tarea 13.13) caben en la convención `<tipo>.reference.yaml`:
#: `template-s3` y `template-presigned-lambda`. No hizo falta cambiar ninguna prueba transversal por este registro.
SKILL_04 = SkillEntry(
    folder="skill-04-uploads",
    script="generate_uploads.py",
    args=("--manifest", "{manifest}", "--output", "{out}"),
    templates=("template-s3.reference.yaml", "template-presigned-lambda.reference.yaml"),
    spec_folder="skill-04-uploads",
)

#: Skills que ya tienen puerta de salida. Se llena en la tarea "Registrar el Skill" de cada bloque.
GATED_SKILLS: List[SkillEntry] = [SKILL_01, SKILL_02, SKILL_03, SKILL_04]


def gated_params() -> list:
    """
    Valores para `@pytest.mark.parametrize("entry", gated_params())`: una entrada por Skill
    registrado, con el nombre de su carpeta como identificador (`-k "skill-02"` la selecciona), o un
    único `None` mientras no haya ninguno. Con `None`, la prueba termina sin comprobar nada.
    """
    if not GATED_SKILLS:
        return [pytest.param(None, id=NO_SKILLS_ID)]
    return [pytest.param(entry, id=entry.folder) for entry in GATED_SKILLS]


# ---------------------------------------------------------------------------
# Ejecución de un Skill
# ---------------------------------------------------------------------------

def child_env(extra: Optional[Mapping[str, str]] = None) -> Dict[str, str]:
    """Entorno del subproceso: el actual sin las variables de codificación ni PYTHONPATH, más `extra`."""
    env = {key: value for key, value in os.environ.items() if key not in _ENV_NOT_TO_INHERIT}
    env.update(extra or {})
    return env


def created_files(out: Path) -> List[str]:
    """Rutas relativas (con `/`) de todos los archivos que hay bajo `out`, ordenadas."""
    out = Path(out)
    if not out.is_dir():
        return []
    return sorted(path.relative_to(out).as_posix() for path in out.rglob("*") if path.is_file())


def snapshot(out: Path) -> Dict[str, bytes]:
    """Contenido de todos los archivos bajo `out`, por ruta relativa."""
    out = Path(out)
    return {rel: (out / rel).read_bytes() for rel in created_files(out)}


@dataclass(frozen=True)
class SkillRun:
    """Resultado de ejecutar el script de un Skill con sus argumentos estándar."""
    entry: SkillEntry
    work: Path
    out: Path
    command: Tuple[str, ...]
    returncode: int
    stdout: str
    stderr: str

    @property
    def files(self) -> List[str]:
        return created_files(self.out)

    def path(self, relative: str) -> Path:
        return self.out / relative

    def read(self, relative: str) -> str:
        """Texto de un archivo generado (UTF-8, con o sin BOM)."""
        return self.path(relative).read_text(encoding="utf-8-sig")

    def output_tail(self, size: int = 800) -> str:
        return f"stdout: ...{self.stdout[-size:]}\nstderr: ...{self.stderr[-size:]}"

    def require_success(self) -> "SkillRun":
        """Falla con la salida del script si no terminó con código 0 o si no creó ningún archivo."""
        assert self.returncode == 0, (
            f"{self.entry.folder} terminó con código {self.returncode}: "
            f"{' '.join(self.command)}\n{self.output_tail()}")
        assert self.files, f"{self.entry.folder} terminó bien pero no creó ningún archivo bajo {self.out}"
        return self


def run_skill(entry: SkillEntry, work: Path, *, launcher: Optional[Path] = None,
              env: Optional[Mapping[str, str]] = None, timeout: int = 300) -> SkillRun:
    """
    Ejecuta el script del Skill con sus argumentos estándar.

    La salida queda en `<work>/out` y el directorio de trabajo del subproceso es `work`, de modo
    que cualquier ruta por defecto que el script escriba no toca el repositorio. Con `launcher`,
    el script se ejecuta a través de ese programa (`python launcher.py <script> <args...>`).
    """
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    out = work / "out"
    assert entry.script_path.is_file(), f"El script de entrada no existe: {entry.script_path}"

    argv = [sys.executable]
    if launcher is not None:
        argv.append(str(launcher))
    argv.append(str(entry.script_path))
    argv.extend(entry.command_args(work, out))

    proc = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          cwd=str(work), env=child_env(env), timeout=timeout)
    return SkillRun(entry, work, out, tuple(argv), proc.returncode, proc.stdout, proc.stderr)
