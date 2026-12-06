"""API tests: contract, background analysis lifecycle, validation, security."""

import pytest


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_meta_has_limits_and_provenance(client):
    m = client.get("/api/meta").json()
    assert m["limits"]["p_deploy_max_kw"] == 350 and m["limits"]["p_harvest_ft_max_kw"] == 250
    assert m["vehicle"]["cda_m2"] == 0.95
    assert all(v.startswith(("source:", "assumption:")) for v in m["notes"].values())
    assert "not affiliated" in m["disclaimer"]
    m25 = client.get("/api/meta", params={"year": 2025}).json()
    assert m25["limits"]["p_deploy_max_kw"] == 120


def test_synthetic_analysis_lifecycle(client):
    r = client.post("/api/analyses", json={"synthetic": True, "drivers": "top2"})
    assert r.status_code == 202
    aid = r.json()["id"]
    a = client.get(f"/api/analyses/{aid}").json()  # background task ran after the response
    assert a["status"] == "done", a
    assert [lap["driver"] for lap in a["laps"]] == ["SYA", "SYB"]
    k = a["laps"][0]["kpis"]
    assert k["deployed_mj"] == pytest.approx(4.20, rel=0.05)
    assert k["deployed_p10_mj"] < k["deployed_mj"] < k["deployed_p90_mj"]
    assert a["headline"].startswith("[SYNTHETIC DEMO")
    assert any("over-estimated" in n for n in a["laps"][0]["notes"])

    t = client.get(f"/api/analyses/{aid}/laps/sya").json()
    cols = t["columns"]
    assert len(cols["dist"]) == len(cols["p_elec_kw"]) == len(cols["state"]) > 200
    assert None in cols["p_elec_kw"]  # NaN off full throttle encoded as null
    assert max(v for v in cols["p_elec_kw"] if v is not None) <= 350
    assert t["limits"]["p_deploy_max_kw"] == 350

    assert [x["id"] for x in client.get("/api/analyses").json()] == [aid]
    assert client.delete(f"/api/analyses/{aid}").status_code == 204
    assert client.get(f"/api/analyses/{aid}").status_code == 404


def test_overrides_change_the_estimate(client):
    base = client.post("/api/analyses", json={"synthetic": True, "drivers": "top1"}).json()
    low = client.post(
        "/api/analyses", json={"synthetic": True, "drivers": "top1", "overrides": {"cda_m2": 0.80}}
    ).json()
    kb = client.get(f"/api/analyses/{base['id']}").json()["laps"][0]["kpis"]
    kl = client.get(f"/api/analyses/{low['id']}").json()
    assert kl["params"]["effective_config"]["cda_m2"] == 0.80
    assert kl["laps"][0]["kpis"]["deployed_mj"] < kb["deployed_mj"]  # less drag -> less battery


def test_failed_analysis_is_reported(client, monkeypatch):
    from app import services

    from xray.data import SessionUnavailableError

    def boom(*a, **k):
        raise SessionUnavailableError("no data for test")

    monkeypatch.setattr(services, "load_laps", boom)
    aid = client.post("/api/analyses", json={"gp": "Nowhere"}).json()["id"]
    a = client.get(f"/api/analyses/{aid}").json()
    assert a["status"] == "failed" and "no data for test" in a["error"]


@pytest.mark.parametrize(
    "body",
    [
        {"session": "Q9"},
        {"drivers": "top99"},
        {"drivers": "VER;rm"},
        {"year": 1990},
        {"overrides": {"cda_m2": 5}},
        {"overrides": {"rho": 1.2}},
        {"unknown": 1},
    ],
)
def test_input_validation(client, body):
    assert client.post("/api/analyses", json=body).status_code == 422


def test_not_found(client):
    assert client.get("/api/analyses/999").status_code == 404
    aid = client.post("/api/analyses", json={"synthetic": True, "drivers": "top1"}).json()["id"]
    assert client.get(f"/api/analyses/{aid}/laps/XYZ").status_code == 404


def test_validation_endpoint_all_pass(client):
    v = client.get("/api/validation").json()
    assert v["total"] == 8 and v["passed"] == 8, [c for c in v["checks"] if not c["passed"]]
    ids = {c["id"] for c in v["checks"]}
    assert {"deploy_power", "deploy_energy", "pre_brake_harvest"} <= ids
    assert len(v["columns"]["p_true_kw"]) == len(v["columns"]["p_elec_kw"])


def test_sensitivity_endpoint(client):
    s = client.post("/api/sensitivity", json={"v_kmh": 300, "a": 2}).json()
    assert [r["parameter"] for r in s["rows"]] == ["CdA", "P_ICE", "eta", "mass"]
    assert s["rows"][0]["span_kw"] == pytest.approx(105.8, abs=1)
    s2 = client.post("/api/sensitivity", json={"overrides": {"cda_m2": 0.8}}).json()
    assert s2["rows"][0]["span_kw"] < s["rows"][0]["span_kw"]


def test_admin_token_protects_writes(client, monkeypatch):
    monkeypatch.setenv("XRAY_ADMIN_TOKEN", "s3cret")
    assert client.post("/api/analyses", json={"synthetic": True}).status_code == 403
    assert client.get("/api/analyses").status_code == 200  # visitors can still read
    r = client.post(
        "/api/analyses",
        json={"synthetic": True, "drivers": "top1"},
        headers={"X-Admin-Token": "s3cret"},
    )
    assert r.status_code == 202
    assert client.get("/api/meta").json()["admin_token_required"] is True


def test_seed_demo_and_restart_recovery(seeded_client):
    items = seeded_client.get("/api/analyses").json()
    assert len(items) == 1 and items[0]["synthetic"] and items[0]["status"] == "done"
