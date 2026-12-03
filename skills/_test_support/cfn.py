"""
cfn.py: utilidades de prueba compartidas por los Skills 03, 04 y 05.

Permite revisar las plantillas CloudFormation/SAM que generan los Skills sin necesidad
de AWS:
  - cargar una plantilla YAML con sus funciones intrínsecas (!Ref, !Sub, !GetAtt, ...)
  - validarla con cfn-lint (validación real de esquema, no búsqueda de palabras clave)
  - resolver Export / ImportValue entre plantillas para detectar referencias rotas

Dependencias solo de desarrollo: PyYAML y cfn-lint (ver requirements-dev.txt).
"""
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Iterator, List

import yaml


# ---------------------------------------------------------------------------
# Carga de plantillas
# ---------------------------------------------------------------------------

class _CfnLoader(yaml.SafeLoader):
    """SafeLoader que convierte las etiquetas cortas de CloudFormation a su forma JSON."""


def _construct_intrinsic(loader: yaml.SafeLoader, suffix: str, node: yaml.Node) -> Any:
    if isinstance(node, yaml.ScalarNode):
        value: Any = loader.construct_scalar(node)
    elif isinstance(node, yaml.SequenceNode):
        value = loader.construct_sequence(node, deep=True)
    else:
        value = loader.construct_mapping(node, deep=True)

    if suffix in ("Ref", "Condition"):
        return {suffix: value}
    if suffix == "GetAtt" and isinstance(value, str):
        value = value.split(".", 1)
    return {f"Fn::{suffix}": value}


_CfnLoader.add_multi_constructor("!", _construct_intrinsic)


def load_template_text(text: str) -> Dict[str, Any]:
    return yaml.load(text, Loader=_CfnLoader)


def load_template(path: Path) -> Dict[str, Any]:
    return load_template_text(Path(path).read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# cfn-lint
# ---------------------------------------------------------------------------

_LINT_CACHE: Dict[str, List[Dict[str, Any]]] = {}

_LINT_RUNNER = (
    "import sys; from cfnlint.runner import main; "
    "sys.argv = ['cfn-lint', sys.argv[1], '--format', 'json']; main()"
)


def lint_findings(path: Path) -> List[Dict[str, Any]]:
    """Ejecuta cfn-lint y devuelve todos los hallazgos (errores y advertencias)."""
    path = Path(path)
    key = f"{path.resolve()}:{path.stat().st_mtime_ns}"
    if key not in _LINT_CACHE:
        proc = subprocess.run(
            [sys.executable, "-c", _LINT_RUNNER, str(path)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        output = proc.stdout.strip()
        try:
            _LINT_CACHE[key] = json.loads(output) if output else []
        except json.JSONDecodeError as exc:
            raise AssertionError(
                f"cfn-lint no devolvió JSON para {path.name}: {exc}\n"
                f"stdout={proc.stdout[:400]!r}\nstderr={proc.stderr[:400]!r}"
            )
    return _LINT_CACHE[key]


def lint_errors(path: Path) -> List[str]:
    """Hallazgos de nivel Error, con formato legible: 'E1019 línea 42: mensaje'."""
    return [
        f"{f['Rule']['Id']} línea {f['Location']['Start']['LineNumber']}: {f['Message']}"
        for f in lint_findings(path)
        if f.get("Level") == "Error"
    ]


# ---------------------------------------------------------------------------
# Exportaciones e importaciones
# ---------------------------------------------------------------------------

def _walk(node: Any) -> Iterator[Any]:
    yield node
    if isinstance(node, dict):
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)


def parameter_defaults(template: Dict[str, Any]) -> Dict[str, str]:
    return {
        name: str(spec["Default"])
        for name, spec in (template.get("Parameters") or {}).items()
        if isinstance(spec, dict) and "Default" in spec
    }


def resolve(value: Any, params: Dict[str, str]) -> str:
    """Resuelve un nombre de Export/ImportValue compuesto por texto, Ref y Fn::Sub."""
    if isinstance(value, str):
        return value
    if isinstance(value, dict) and "Ref" in value:
        return params[value["Ref"]]
    if isinstance(value, dict) and "Fn::Sub" in value:
        spec = value["Fn::Sub"]
        text, extra = (spec, {}) if isinstance(spec, str) else (spec[0], spec[1])
        scope = dict(params)
        scope.update({k: resolve(v, params) for k, v in extra.items()})

        def _substitute(match: "re.Match[str]") -> str:
            name = match.group(1)
            if name not in scope:
                raise KeyError(f"No se puede resolver ${{{name}}} con {sorted(scope)}")
            return scope[name]

        return re.sub(r"\$\{([^}]+)\}", _substitute, text)
    raise ValueError(f"Valor no resoluble: {value!r}")


def imports(template: Dict[str, Any], extra_params: Dict[str, str] = None) -> List[str]:
    params = {**parameter_defaults(template), **(extra_params or {}),
              "AWS::Region": "us-east-1", "AWS::AccountId": "123456789012"}
    return sorted({
        resolve(node["Fn::ImportValue"], params)
        for node in _walk(template)
        if isinstance(node, dict) and "Fn::ImportValue" in node
    })


def exports(template: Dict[str, Any], extra_params: Dict[str, str] = None) -> List[str]:
    params = {**parameter_defaults(template), **(extra_params or {}),
              "AWS::Region": "us-east-1", "AWS::AccountId": "123456789012"}
    names = []
    for output in (template.get("Outputs") or {}).values():
        export = output.get("Export") if isinstance(output, dict) else None
        if export:
            names.append(resolve(export["Name"], params))
    return sorted(names)


def resources_of_type(template: Dict[str, Any], resource_type: str) -> Dict[str, Dict[str, Any]]:
    return {
        name: spec for name, spec in (template.get("Resources") or {}).items()
        if spec.get("Type") == resource_type
    }
