"""
Pruebas de la procedencia de cada artefacto de T3 (tarea 21.3; E6; R20.10, R23.3), con árboles sintéticos.
Cada archivo de T3 recibe un origen:
  - `skill_script`: su contenido coincide con el que produce el script del Skill sobre el mismo manifiesto (se ignoran
    los saltos de línea y las marcas de fecha de generación);
  - `baseline_reused`: coincide con el archivo del Baseline;
  - `edited`: existe en el Baseline pero cambió (con `baseline_sha256`, `diff_sha256` y `diff_lines`);
  - `kiro_session`: cualquier otro archivo declarado en `SESSION_RECORD.md`.
Un archivo sin declarar es un error, no un origen inventado.
"""
import json
from pathlib import Path

import pytest

import build_provenance as bp

COMMIT = "a" * 40
RECORD = """# Registro

## Versión de Kiro

1.7.61

## Archivos producidos

Rutas relativas a `session-workspace/`.

- `serverless-output/persistence/template-vpc.yaml`
- `serverless-output/strangler/DEPLOYMENT_GUIDE.md`
- `serverless-output/uploads/MIGRATION_GUIDE.md`
- `monolith/migration-manifest.json`
- `INFORME_CONVERSION_SERVERLESS.md`
- `cfnlint_vpc.json`

## Ediciones manuales posteriores

Ninguna.
"""


def write(root, relative, text, newline="\n"):
    path = Path(root) / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.replace("\n", newline).encode("utf-8"))
    return path


@pytest.fixture
def trees(tmp_path):
    t3, reference, baseline, handlers = (tmp_path / name for name in ("t3", "reference", "baseline", "handlers"))
    manifest = '{"analyzed_at": "%s", "total_endpoints": 29}\n'
    files = {
        "output/persistence/template-vpc.yaml": "Resources: {}\n",
        "output/strangler/DEPLOYMENT_GUIDE.md": "# Guia\nFecha de generación: {when}  \nTexto\n",
        "output/uploads/MIGRATION_GUIDE.md": "# Migracion\nTexto original\n",
        "output/migration-manifest.json": manifest,
        "session-files/INFORME_CONVERSION_SERVERLESS.md": "# Informe de Kiro\n",
        "session-files/cfnlint_vpc.json": "[]\n",
    }
    for relative, text in files.items():
        write(t3, relative, text.replace("{when}", "2026-12-22T15:11:06+00:00").replace("%s", "2026-12-22T15:00:00"))
    for relative in ("output/persistence/template-vpc.yaml", "output/strangler/DEPLOYMENT_GUIDE.md",
                     "output/uploads/MIGRATION_GUIDE.md", "output/migration-manifest.json"):
        text = files[relative].replace("{when}", "2026-12-22T18:06:45+00:00").replace("%s", "2026-12-22T18:00:00")
        write(reference, relative, text)
    write(baseline, "functions/auth/handler.py", "def handler(event, context):\n    return 1\n")
    write(baseline, "shared/db.py", "x = 1\ny = 2\n")
    write(handlers, "functions/auth/handler.py", "def handler(event, context):\n    return 1\n", newline="\r\n")
    write(handlers, "shared/db.py", "x = 1\ny = 3\n")
    return t3, reference, baseline, handlers


def build(trees, record=RECORD, **overrides):
    t3, reference, baseline, handlers = trees
    arguments = dict(t3_dir=t3, reference_dir=reference, baseline_root=baseline, handlers_root=handlers,
                     record_text=record, commit=COMMIT)
    arguments.update(overrides)
    return bp.build_provenance(**arguments)


def origins(document):
    return {item["path"]: item for item in document["artifacts"]}


def test_a_file_that_matches_the_skill_output_is_skill_script_even_if_only_the_generation_date_differs(trees):
    found = origins(build(trees))
    guide = found["output/strangler/DEPLOYMENT_GUIDE.md"]
    assert guide["origin"] == "skill_script" and guide["skill"] == "skill-03-strangler"
    assert found["output/persistence/template-vpc.yaml"]["skill"] == "skill-02-persistence"
    assert found["output/uploads/MIGRATION_GUIDE.md"]["skill"] == "skill-04-uploads"


def test_the_manifest_matches_the_skill_01_output_ignoring_the_analysis_timestamp_and_the_machine_path(trees):
    t3, reference = trees[0], trees[1]
    write(t3, "output/migration-manifest.json", '{"metadata": {"analyzed_at": "2026-12-22T15:00:00", "monolith_path": "c:/Users/Usuario/x"}, "total_endpoints": 29}' + "\n")
    write(reference, "output/migration-manifest.json", '{"metadata": {"analyzed_at": "2026-12-22T18:00:00", "monolith_path": "C:/tmp/y"}, "total_endpoints": 29}' + "\n")
    item = origins(build(trees))["output/migration-manifest.json"]
    assert item["origin"] == "skill_script" and item["skill"] == "skill-01-analyzer"


def test_handler_files_equal_to_the_baseline_are_baseline_reused_whatever_their_line_endings(trees):
    item = origins(build(trees))["functions/auth/handler.py"]
    assert item["origin"] == "baseline_reused" and "skill" not in item


def test_a_handler_file_that_changed_is_edited_with_the_baseline_hash_and_the_diff(trees):
    item = origins(build(trees))["shared/db.py"]
    assert item["origin"] == "edited" and item["diff_lines"] == 2
    assert len(item["baseline_sha256"]) == 64 and len(item["diff_sha256"]) == 64
    assert item["baseline_sha256"] == bp.sha256_text("x = 1\ny = 2\n")


def test_other_declared_files_are_kiro_session_files(trees):
    found = origins(build(trees))
    assert found["session-files/INFORME_CONVERSION_SERVERLESS.md"]["origin"] == "kiro_session"
    assert found["session-files/cfnlint_vpc.json"]["origin"] == "kiro_session"


def test_a_skill_file_that_the_session_changed_is_kiro_session_and_says_it_differs(trees):
    t3 = trees[0]
    write(t3, "output/uploads/MIGRATION_GUIDE.md", "# Migracion\nTexto que Kiro cambio\n")
    item = origins(build(trees))["output/uploads/MIGRATION_GUIDE.md"]
    assert item["origin"] == "kiro_session" and item["differs_from_skill_output"] is True


def test_a_file_that_the_record_does_not_declare_is_an_error_not_an_origin(trees):
    write(trees[0], "output/otro.txt", "sin declarar\n")
    with pytest.raises(bp.ProvenanceError, match="output/otro.txt"):
        build(trees)


def test_a_declared_file_that_does_not_exist_is_an_error(trees):
    (trees[0] / "session-files" / "cfnlint_vpc.json").unlink()
    with pytest.raises(bp.ProvenanceError, match="cfnlint_vpc.json"):
        build(trees)


def test_the_chat_transcript_is_evidence_and_not_a_produced_file(trees):
    write(trees[0], "session-files/chat-sesion-t3.md", "chat\n")
    assert "session-files/chat-sesion-t3.md" not in origins(build(trees))


def test_the_document_has_the_commit_and_a_stable_order_and_counts_every_artifact_once(trees):
    first, second = build(trees), build(trees)
    assert first == second and first["commit"] == COMMIT
    paths = [item["path"] for item in first["artifacts"]]
    assert paths == sorted(paths) and len(paths) == len(set(paths)) == 8
    assert {item["origin"] for item in first["artifacts"]} == {"skill_script", "baseline_reused", "edited", "kiro_session"}


def test_declared_paths_are_mapped_to_the_treatment_folders():
    assert bp.treatment_path("serverless-output/persistence/a.yaml") == "output/persistence/a.yaml"
    assert bp.treatment_path("monolith/migration-manifest.json") == "output/migration-manifest.json"
    assert bp.treatment_path("GAP_ANALYSIS_IA_SERVERLESS.md") == "session-files/GAP_ANALYSIS_IA_SERVERLESS.md"
    with pytest.raises(bp.ProvenanceError):
        bp.treatment_path("monolith/app/otro.py")


def test_the_declared_files_are_read_from_the_produced_files_section_only():
    assert bp.declared_files(RECORD) == [
        "serverless-output/persistence/template-vpc.yaml", "serverless-output/strangler/DEPLOYMENT_GUIDE.md",
        "serverless-output/uploads/MIGRATION_GUIDE.md", "monolith/migration-manifest.json",
        "INFORME_CONVERSION_SERVERLESS.md", "cfnlint_vpc.json"]
    with pytest.raises(bp.ProvenanceError):
        bp.declared_files("# Sin la seccion\n")


def test_the_program_writes_utf8_json_with_lf(trees, tmp_path):
    t3 = trees[0]
    (t3 / "SESSION_RECORD.md").write_text(RECORD, encoding="utf-8")
    output = t3 / "provenance.json"
    assert bp.main(["--t3-dir", str(t3), "--reference-dir", str(trees[1]), "--baseline-root", str(trees[2]),
                    "--handlers-root", str(trees[3]), "--commit", COMMIT, "--output", str(output)]) == 0
    raw = output.read_bytes()
    assert b"\r" not in raw and raw.endswith(b"\n") and json.loads(raw)["commit"] == COMMIT


# --- Con el árbol real de T3 (se omiten si aún no hay provenance.json) -------------------------------
REPO = Path(__file__).resolve().parents[3]
REAL = REPO / "experiment" / "treatment-3" / "provenance.json"


def test_the_real_provenance_covers_every_archived_file_and_uses_only_known_origins():
    if not REAL.is_file():
        pytest.skip("aun no hay provenance.json (tarea 21.3 sobre la salida real de T3)")
    document = json.loads(REAL.read_text(encoding="utf-8"))
    t3 = REPO / "experiment" / "treatment-3"
    listed = {item["path"] for item in document["artifacts"]}
    archived = {p.relative_to(t3).as_posix() for folder in ("output", "session-files") for p in (t3 / folder).rglob("*")
                if p.is_file() and "__pycache__" not in p.parts} - {"session-files/chat-sesion-t3.md"}
    assert archived <= listed
    assert {item["origin"] for item in document["artifacts"]} <= {"skill_script", "baseline_reused", "edited", "kiro_session"}
    assert len(document["commit"]) == 40