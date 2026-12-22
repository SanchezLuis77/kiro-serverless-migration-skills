"""Deriva el resultado esperado de cada caso funcional ejecutando el Monolito_Referencia (MET-1, R20.3).

Para cada caso crea una aplicacion Flask nueva sobre SQLite en memoria, carga los mismos datos de partida
que recibiran los handlers en PostgreSQL_Prueba, envia la peticion equivalente al evento de API Gateway con
el cliente de pruebas de Flask y guarda estado y cuerpo (sin los campos volatiles del caso) en
`experiment/functional-cases/expected.json`, junto con los hashes del monolito, del manifiesto, de los casos
y de los datos de partida. Se ejecuta una vez y su salida se versiona; el Medidor no necesita Flask.

Requiere las dependencias de `monolith/requirements.txt` (estan en `requirements-dev.txt`).

    python experiment/scripts/derive_expected_cases.py
    python experiment/scripts/derive_expected_cases.py --output salida.json
"""
import argparse
import io
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, Optional

sys.dont_write_bytecode = True   # importar el monolito no debe dejar `__pycache__` en `monolith/app` (cambiaria su hash)
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import functional_cases as fc  # noqa: E402
import functional_seed  # noqa: E402

JWT_TEST_SECRET = "clave-de-prueba-solo-para-derivar-el-resultado-esperado"


def configure_environment(workdir: Path) -> None:
    """Variables que lee `app.config` al importarse: base en memoria y uploads en una carpeta temporal."""
    os.environ["DATABASE_URL"] = "sqlite:///:memory:"
    os.environ["UPLOAD_FOLDER"] = str(workdir / "uploads")
    os.environ["LOG_LEVEL"] = "ERROR"
    os.environ["JWT_SECRET_KEY"] = JWT_TEST_SECRET
    if str(fc.MONOLITH) not in sys.path:
        sys.path.insert(0, str(fc.MONOLITH))


def reset_process_state() -> None:
    """El monolito guarda estado en memoria (cache, tokens revocados): cada caso parte limpio."""
    from app.blueprints.auth.routes import _tokens_revocados
    from app.services.cache_service import cache_service
    from app.services.notificacion_service import notificacion_service

    cache_service.limpiar()
    cache_service._estadisticas.update({"hits": 0, "misses": 0, "escrituras": 0})
    _tokens_revocados.clear()
    notificacion_service._historial.clear()


def send(client: Any, case: Dict[str, Any], headers: Dict[str, str]) -> Any:
    event = case["event"]
    headers = dict(headers)
    options = {"method": event["httpMethod"], "query_string": event.get("queryStringParameters") or None}
    multipart = (case.get("monolith_request") or {}).get("multipart")
    if multipart:
        data = {name: (io.BytesIO(spec["content"].encode("utf-8")), spec["filename"])
                for name, spec in multipart.items()}
        return client.open(event["path"], data=data, content_type="multipart/form-data", headers=headers, **options)
    if event.get("body") is not None:
        headers["Content-Type"] = "application/json"
        return client.open(event["path"], data=event["body"], headers=headers, **options)
    return client.open(event["path"], headers=headers, **options)


def run_case(case: Dict[str, Any], seed: Dict[str, Any]) -> Dict[str, Any]:
    from flask_jwt_extended import create_access_token

    from app import create_app
    from app.extensions import db

    app = create_app("default")
    with app.app_context():
        db.create_all()
        with db.engine.begin() as connection:
            functional_seed.load_seed(connection, db.metadata.tables, seed)
        reset_process_state()
        headers = {}
        if case["auth"]:
            user = fc.resolve_user(seed, case["auth"]["email"])
            token = create_access_token(identity=str(user["id"]),
                                        additional_claims={"rol": user["rol"], "email": user["email"]})
            headers["Authorization"] = f"Bearer {token}"
        response = send(app.test_client(), case, headers)
        body = response.get_json(silent=True)
        status = response.status_code
        db.session.remove()
        db.drop_all()
        db.engine.dispose()
    return {"status": status, "body_subset": fc.body_subset(body, case["expected"]["ignore"])}


def derive(cases_path: Path = fc.CASES_FILE, seed_path: Path = fc.SEED_FILE) -> Dict[str, Any]:
    cases = fc.load_json(cases_path)
    seed = fc.load_json(seed_path)
    with tempfile.TemporaryDirectory(prefix="derive-expected-") as workdir:
        configure_environment(Path(workdir))
        expected = {case["endpoint_id"]: run_case(case, seed) for case in cases["cases"]}
    return {
        "monolith_sha256": fc.monolith_sha256(),
        "monolith_manifest_sha256": fc.manifest_sha256(),
        "cases_sha256": fc.file_sha256(cases_path),
        "seed_sha256": fc.file_sha256(seed_path),
        "expected": expected,
    }


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--output", type=Path, default=fc.EXPECTED_FILE)
    args = parser.parse_args(argv)
    try:
        document = derive()
    except ImportError as error:
        print(f"Faltan dependencias del monolito ({error}); instale requirements-dev.txt.", file=sys.stderr)
        return 2
    text = json.dumps(document, indent=2, ensure_ascii=True) + "\n"
    with open(args.output, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    for endpoint_id, entry in document["expected"].items():
        print(f"{entry['status']}  {endpoint_id}  ({len(entry['body_subset'])} hojas)")
    print(f"Escrito {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())