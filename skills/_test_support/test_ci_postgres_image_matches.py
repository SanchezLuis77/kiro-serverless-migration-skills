"""
La integración continua usa la misma imagen de PostgreSQL que las pruebas (R7.10, R26.1, R26.6;
T3, D-10).

Compara tres cosas: la imagen del servicio `postgres` de `.github/workflows/validate.yml`, la
constante `POSTGRES_IMAGE` del fixture y el `EngineVersion` de la plantilla de Aurora que
produce el Skill 02. El Skill 02 se ejecuta como subproceso, sin importarlo (P5). Estas pruebas
no necesitan Docker ni PostgreSQL.

Esta prueba no ejecuta el flujo: que corra en GitHub se confirma en la tarea 28.4.
"""
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from _test_support.postgres import POSTGRES_IMAGE, REQUIRE_ENV, URL_ENV

REPO = Path(__file__).resolve().parents[2]
WORKFLOW = REPO / ".github" / "workflows" / "validate.yml"
GENERATOR = REPO / "skills" / "skill-02-persistence" / "scripts" / "generate_persistence.py"
MONOLITH = REPO / "monolith"
MANIFEST = MONOLITH / "migration-manifest.json"


def _major(version: str) -> int:
    return int(str(version).split(".")[0])


class _CloudFormationLoader(yaml.SafeLoader):
    """SafeLoader que acepta las etiquetas cortas de CloudFormation (`!Ref`, `!Sub`, ...)."""


def _any_tag(loader, tag_suffix, node):
    if isinstance(node, yaml.ScalarNode):
        return loader.construct_scalar(node)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node, deep=True)
    return loader.construct_mapping(node, deep=True)


_CloudFormationLoader.add_multi_constructor("!", _any_tag)


@pytest.fixture(scope="module")
def workflow() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def postgres_jobs(workflow) -> dict:
    """Trabajos del flujo que declaran un servicio `postgres`."""
    return {name: job for name, job in workflow["jobs"].items()
            if "postgres" in (job.get("services") or {})}


@pytest.fixture(scope="module")
def aurora_engine_version(tmp_path_factory) -> str:
    """`EngineVersion` del clúster de `template-rds.yaml`, generado por el Skill 02."""
    out = tmp_path_factory.mktemp("persistence")
    run = subprocess.run(
        [sys.executable, str(GENERATOR), "--manifest", str(MANIFEST), "--monolith",
         str(MONOLITH), "--output", str(out)],
        cwd=str(REPO), capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=300)
    assert run.returncode == 0, run.stdout + run.stderr
    template = yaml.load((out / "template-rds.yaml").read_text(encoding="utf-8"),
                         Loader=_CloudFormationLoader)
    clusters = [res["Properties"] for res in template["Resources"].values()
                if res.get("Type") == "AWS::RDS::DBCluster"]
    assert len(clusters) == 1, "template-rds.yaml debe declarar un único AWS::RDS::DBCluster"
    assert clusters[0]["Engine"] == "aurora-postgresql"
    return str(clusters[0]["EngineVersion"])


def test_workflow_service_image_is_the_test_image(postgres_jobs):
    assert postgres_jobs, "ningún trabajo de validate.yml declara un servicio `postgres`"
    for name, job in postgres_jobs.items():
        assert job["services"]["postgres"]["image"] == POSTGRES_IMAGE, name


def test_workflow_image_major_matches_the_aurora_engine_version(postgres_jobs,
                                                                aurora_engine_version):
    expected = _major(aurora_engine_version)
    assert _major(POSTGRES_IMAGE.split(":", 1)[1]) == expected, (
        f"POSTGRES_IMAGE={POSTGRES_IMAGE} y EngineVersion={aurora_engine_version}")
    for name, job in postgres_jobs.items():
        image = job["services"]["postgres"]["image"]
        assert _major(image.split(":", 1)[1]) == expected, (
            f"{name}: {image} frente a EngineVersion {aurora_engine_version}")


def test_linux_jobs_require_postgres_and_the_full_job_requires_skills_ref(postgres_jobs):
    assert set(postgres_jobs) == {"test", "per-skill"}, "solo los trabajos de Linux declaran el servicio postgres"
    for name, job in postgres_jobs.items():
        assert str(job["runs-on"]).startswith("ubuntu"), name
        env = job.get("env") or {}
        assert str(env.get(URL_ENV, "")).startswith("postgresql://"), name
        assert env.get(REQUIRE_ENV) == "1", name
    full = postgres_jobs["test"]
    assert (full.get("env") or {}).get("REQUIRE_SKILLS_REF") == "1"
    runs = [step.get("run", "") for step in full["steps"]]
    assert any("python -m pytest" in run for run in runs)


def test_per_skill_job_runs_the_tests_of_each_skill_alone(workflow):
    """R25.1 (tarea 19.8): una entrada de la matriz por Skill, con `-m skillNN`, y el trabajo completo se conserva."""
    job = workflow["jobs"]["per-skill"]
    assert job["strategy"]["matrix"]["skill"] == ["skill01", "skill02", "skill03", "skill04", "skill05"]
    runs = [step.get("run", "") for step in job["steps"]]
    assert "python -m pytest -m ${{ matrix.skill }} -q" in runs
    assert any("requirements-dev.txt" in run for run in runs)
    full_runs = [step.get("run", "") for step in workflow["jobs"]["test"]["steps"]]
    assert "python -m pytest -q" in full_runs, "el trabajo `test` debe conservar la suite completa"

def test_linux_job_keeps_the_manifest_check_and_the_dev_requirements(postgres_jobs):
    job = postgres_jobs["test"]
    names = [step.get("name") for step in job["steps"]]
    assert "Versioned manifest is up to date" in names
    assert any("requirements-dev.txt" in step.get("run", "") for step in job["steps"])


def test_windows_job_runs_the_suite_without_postgres_and_reports_skips(workflow):
    jobs = {name: job for name, job in workflow["jobs"].items()
            if job.get("runs-on") == "windows-latest"}
    assert jobs, "validate.yml no tiene un trabajo en windows-latest"
    for name, job in jobs.items():
        assert not job.get("services"), f"{name}: Windows no admite servicios de contenedores"
        assert URL_ENV not in (job.get("env") or {}) and REQUIRE_ENV not in (job.get("env") or {})
        assert not any(URL_ENV in (step.get("env") or {}) or REQUIRE_ENV in (step.get("env") or {})
                       for step in job["steps"]), name
        suite = [step["run"] for step in job["steps"] if "python -m pytest" in step.get("run", "")]
        assert suite, f"{name}: no ejecuta `python -m pytest`"
        assert all("-rs" in run for run in suite), f"{name}: debe imprimir los motivos con -rs"
        assert any("requirements-dev.txt" in step.get("run", "") for step in job["steps"])
