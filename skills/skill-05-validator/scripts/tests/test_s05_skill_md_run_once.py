"""
El `SKILL.md` avisa de que la validacion tarda y de que no se relanza mientras corre (sesion 18.1, FAS-3).

En la sesion 18.1 en Kiro IDE, el Skill 05 ejecuta `cfn-lint` sobre 28 plantillas y `sam validate --lint` sobre 7 sin
escribir nada mientras tanto. El agente creyo que se habia colgado y lanzo el validador tres veces mientras la primera
seguia: quedaron seis procesos, la terminal dejo de responder y la sesion costo unas cinco veces mas que las demas.
La correccion es una instruccion en el Paso 2 de `SKILL.md`; esta prueba evita que desaparezca en una edicion futura.
"""
import re
from pathlib import Path

SKILL_MD = Path(__file__).resolve().parents[2] / "SKILL.md"


def step_two(text: str) -> str:
    """Texto del Paso 2 (ejecutar el validador), hasta el Paso 3."""
    match = re.search(r"### Paso 2[^\n]*\n(.*?)\n### Paso 3", text.replace("\r\n", "\n"), re.DOTALL)
    assert match, "SKILL.md no tiene los encabezados `### Paso 2` y `### Paso 3`"
    return match.group(1)


def test_step_two_warns_that_the_validation_takes_minutes():
    body = step_two(SKILL_MD.read_text(encoding="utf-8")).lower()
    assert "minutos" in body, "el Paso 2 debe avisar de que la validacion tarda unos minutos"
    assert "cfn-lint" in body and "sam validate" in body, "el aviso debe decir que la espera la causan cfn-lint y sam validate"


def test_step_two_tells_the_agent_to_run_the_validator_once_and_not_to_relaunch_it():
    body = step_two(SKILL_MD.read_text(encoding="utf-8")).lower()
    assert "una sola vez" in body, "el Paso 2 debe pedir ejecutar el validador una sola vez"
    assert re.search(r"no (lo )?relances|no (lo )?vuelvas a lanzar|no lo ejecutes de nuevo", body), \
        "el Paso 2 debe prohibir relanzar el validador mientras corre"


def test_the_checker_reads_only_step_two():
    sample = "### Paso 1 x\nminutos una sola vez\n### Paso 2 y\ntexto\n### Paso 3 z\nno relances\n"
    assert "minutos" not in step_two(sample)
    assert "no relances" not in step_two(sample)