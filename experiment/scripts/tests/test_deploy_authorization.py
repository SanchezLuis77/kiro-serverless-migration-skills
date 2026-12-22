"""
La Autorización_Despliegue de MET-3 está registrada y tiene los términos de P-6 (tarea 25.1; R22.1, R22.2, R22.18).
El archivo contiene la cuenta, la región, el tope de 10 USD, las condiciones de los criterios 5 a 9, el intento sobre el
Baseline con el tope compartido y una fecha AAAA-MM-DD. No contiene credenciales.
"""
import datetime
import re
from pathlib import Path

import pytest

PATH = Path(__file__).resolve().parents[2] / "DEPLOY_AUTHORIZATION.md"
TEXT = " ".join(PATH.read_text(encoding="utf-8").split()) if PATH.is_file() else ""


def test_the_authorization_file_exists():
    assert PATH.is_file(), "falta experiment/DEPLOY_AUTHORIZATION.md: sin él MET-3 es 'no medida' (R22.2)"


@pytest.mark.parametrize("needle", [
    "123677442970", "us-east-1", "Uso exclusivo", "solo para medir MET-3", "10 USD",
    "difieren", "termina sin crear ningún recurso",
    "simulacro", "sin llamadas a AWS", "redeploy_all.ps1", "no se despliega",
    "NAT Gateway", "Aurora Serverless v2", "RDS Proxy", "estimación por hora", "estimación total", "fuente y la fecha de las tarifas",
    "sin pedir una autorización nueva", "espera la confirmación del investigador",
    "una sola pasada", "sin editar ningún archivo generado", "solo los parámetros que declaran las plantillas",
    "cleanup_infrastructure.ps1", "el mismo día", "kiro-migration", "kiro-lambda-code-*",
])
def test_the_authorization_states_each_term(needle):
    assert needle in TEXT, needle


def test_the_baseline_attempt_is_part_of_met_3_with_the_shared_cap_and_the_same_day_cleanup():
    for needle in ("intento de medir MET-3 del Baseline", "misma cuenta y región", "tope de 10 USD compartido con T3",
                   "suma los dos despliegues", "el mismo día que el de T3", "4 horas"):
        assert needle in TEXT, needle


def test_the_registration_date_and_the_validity_are_valid_dates_in_order():
    registered = re.search(r"Fecha de registro:\*\* (\d{4}-\d{2}-\d{2})", TEXT)
    valid_until = re.search(r"Vigencia:\*\* hasta (\d{4}-\d{2}-\d{2})", TEXT)
    assert registered and valid_until
    first, last = (datetime.date.fromisoformat(m.group(1)) for m in (registered, valid_until))
    assert first <= last and (last - first).days <= 30


def test_the_authorization_is_in_force_and_holds_no_credentials():
    assert "Estado:** vigente" in TEXT
    assert not re.search(r"AKIA[0-9A-Z]{16}|aws_secret_access_key|arn:aws:iam::\d{12}:user/", TEXT, re.IGNORECASE)
    assert len(re.findall(r"\b\d{12}\b", TEXT)) >= 1 and set(re.findall(r"\b\d{12}\b", TEXT)) == {"123677442970"}