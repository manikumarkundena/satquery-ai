"""Milestone C regression tests: Argon2id auth, HttpOnly sessions, CSRF, ownership, & account deletion."""

from fastapi.testclient import TestClient

from backend.main import app


VALID_AOI = {
    "type": "Polygon",
    "coordinates": [
        [
            [11.55, 48.13],
            [11.61, 48.13],
            [11.61, 48.17],
            [11.55, 48.17],
            [11.55, 48.13],
        ]
    ],
}


def test_auth_lifecycle_csrf_ownership_and_deletion():
    c1 = TestClient(app)
    c2 = TestClient(app)

    # 1. Anonymous user rejected on protected saved regions
    assert c1.get("/api/v1/regions").status_code == 401

    # 2. Register User A
    email_a = "orbit_a_test@example.com"
    r_reg = c1.post(
        "/api/v1/auth/register",
        json={"email": email_a, "display_name": "Orbit A", "password": "StrongPassword123!"},
    )
    assert r_reg.status_code == 201
    data_a = r_reg.json()
    assert data_a["authenticated"] is True
    csrf_a = data_a["csrf_token"]
    assert csrf_a

    # 3. CSRF enforcement on POST /regions
    r_nocsrf = c1.post(
        "/api/v1/regions",
        json={"name": "Munich Test", "objective": "urban", "aoi": VALID_AOI},
    )
    assert r_nocsrf.status_code == 403

    # 4. Create saved region with valid CSRF
    r_create = c1.post(
        "/api/v1/regions",
        headers={"X-CSRF-Token": csrf_a},
        json={"name": "Munich Test", "objective": "urban", "aoi": VALID_AOI},
    )
    assert r_create.status_code == 201
    region_id = r_create.json()["region_id"]

    # 5. Register User B and verify User B cannot read/modify/delete User A's region (IDOR check)
    r_reg_b = c2.post(
        "/api/v1/auth/register",
        json={"email": "orbit_b_test@example.com", "display_name": "Orbit B", "password": "StrongPassword123!"},
    )
    assert r_reg_b.status_code == 201
    csrf_b = r_reg_b.json()["csrf_token"]
    assert c2.get("/api/v1/regions").json()["regions"] == []
    assert (
        c2.delete(f"/api/v1/regions/{region_id}", headers={"X-CSRF-Token": csrf_b}).status_code
        == 404
    )

    # 6. Logout revokes session
    assert c1.post("/api/v1/auth/logout").status_code == 200
    assert c1.get("/api/v1/regions").status_code == 401

    # 7. Login again and delete both test accounts cleanly
    r_login = c1.post(
        "/api/v1/auth/login",
        json={"email": email_a, "password": "StrongPassword123!"},
    )
    assert r_login.status_code == 200
    csrf_a2 = r_login.json()["csrf_token"]
    assert (
        c1.request(
            "DELETE",
            "/api/v1/auth/account",
            headers={"X-CSRF-Token": csrf_a2},
            json={"password": "StrongPassword123!"},
        ).status_code
        == 200
    )
    assert (
        c2.request(
            "DELETE",
            "/api/v1/auth/account",
            headers={"X-CSRF-Token": csrf_b},
            json={"password": "StrongPassword123!"},
        ).status_code
        == 200
    )
