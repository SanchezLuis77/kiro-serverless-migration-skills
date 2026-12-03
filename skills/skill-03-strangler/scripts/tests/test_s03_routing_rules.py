"""
Reglas de enrutamiento Strangler Fig (routing-rules.json).

Invariantes que debe cumplir el plan de migración por fases, sin depender de AWS.
"""
import json

import pytest

import generate_strangler as gs


@pytest.fixture(scope="module")
def rules(manifest):
    return gs.RoutingRulesGenerator(manifest).generate()


def test_one_baseline_phase_plus_one_phase_per_module(rules, manifest):
    assert rules["total_phases"] == len(rules["phases"])
    assert rules["total_phases"] == 1 + len(manifest["migration_sequence"])
    assert [p["phase"] for p in rules["phases"]] == list(range(rules["total_phases"]))


def test_phase_zero_sends_everything_to_the_monolith(rules):
    phase0 = rules["phases"][0]
    assert phase0["name"] == "baseline"
    assert phase0["routes"] == [{
        "path": "/{proxy+}", "method": "ANY",
        "target": "monolith", "integration_type": "HTTP_PROXY",
    }]


def test_each_phase_migrates_exactly_one_more_module(rules, manifest):
    sequence = [step["module"] for step in manifest["migration_sequence"]]
    for index, phase in enumerate(rules["phases"][1:], start=1):
        lambda_targets = [r["target"] for r in phase["routes"] if r["target"].startswith("lambda:")]
        assert lambda_targets == [f"lambda:{m}" for m in sequence[:index]], f"fase {index}"


def test_monolith_catch_all_is_always_last(rules):
    for phase in rules["phases"]:
        assert phase["routes"][-1]["target"] == "monolith"
        assert [r["target"] for r in phase["routes"]].count("monolith") == 1


def test_lambda_routes_use_the_module_url_prefix(rules, manifest):
    prefixes = {m["name"]: m["url_prefix"] for m in manifest["modules"]}
    for phase in rules["phases"][1:]:
        for route in phase["routes"]:
            if route["target"].startswith("lambda:"):
                module = route["target"].split(":", 1)[1]
                assert route["path"] == f"{prefixes[module]}/{{proxy+}}"
                assert route["integration_type"] == "AWS_PROXY"


def test_no_duplicate_paths_inside_a_phase(rules):
    for phase in rules["phases"]:
        paths = [r["path"] for r in phase["routes"]]
        assert len(paths) == len(set(paths)), f"fase {phase['phase']}: {paths}"


def test_final_phase_covers_every_endpoint_in_the_manifest(rules, manifest):
    """En la última fase cada endpoint del manifiesto debe caer bajo una ruta Lambda."""
    final_prefixes = [
        r["path"].replace("/{proxy+}", "")
        for r in rules["phases"][-1]["routes"] if r["target"].startswith("lambda:")
    ]
    endpoints = [ep["path"] for m in manifest["modules"] for ep in m["endpoints"]]
    assert len(endpoints) == manifest["summary"]["total_endpoints"]
    uncovered = [p for p in endpoints if not any(p == f or p.startswith(f + "/") for f in final_prefixes)]
    assert uncovered == []


def test_phase_prerequisites_come_from_the_manifest(rules, manifest):
    for step, phase in zip(manifest["migration_sequence"], rules["phases"][1:]):
        assert phase["prerequisites"] == step.get("prerequisites", [])


def test_generation_is_deterministic(manifest):
    first = gs.RoutingRulesGenerator(manifest).generate()
    second = gs.RoutingRulesGenerator(manifest).generate()
    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)


def test_empty_sequence_yields_only_the_baseline_phase(manifest):
    trimmed = {**manifest, "migration_sequence": []}
    rules = gs.RoutingRulesGenerator(trimmed).generate()
    assert rules["total_phases"] == 1
    assert rules["phases"][0]["name"] == "baseline"
