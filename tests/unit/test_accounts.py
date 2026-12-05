"""Console accounts (M7): registration, login, logout, API-key management.

Covers the full auth surface: password hashing, the public endpoints,
session revocation, self-service API keys and their org isolation.
"""

from __future__ import annotations

import pytest

from driftwatch.m7_control.auth import (
    hash_password,
    valid_email,
    verify_password,
)

# ---------------------------------------------------------------- hashing


class TestPasswordHashing:
    def test_roundtrip(self):
        stored = hash_password("correct horse battery", iterations=1000)
        assert verify_password("correct horse battery", stored)
        assert not verify_password("wrong password", stored)

    def test_unique_salts(self):
        a = hash_password("same", iterations=1000)
        b = hash_password("same", iterations=1000)
        assert a != b  # fresh salt every time
        assert verify_password("same", a) and verify_password("same", b)

    def test_format(self):
        stored = hash_password("pw123456", iterations=1000)
        scheme, iters, salt, digest = stored.split("$", 3)
        assert scheme == "pbkdf2_sha256"
        assert iters == "1000"
        assert len(salt) == 32 and len(digest) == 64

    def test_malformed_stored_hash_rejected(self):
        assert not verify_password("x", "not-a-hash")
        assert not verify_password("x", "scrypt$1$salt$digest")
        assert not verify_password("x", "")

    @pytest.mark.parametrize(
        ("email", "ok"),
        [
            ("user@example.com", True),
            ("first.last@sub.domain.org", True),
            ("no-at-sign", False),
            ("two@@at.com", False),
            ("@no-local.com", False),
            ("no-domain@", False),
            ("", False),
        ],
    )
    def test_valid_email(self, email, ok):
        assert valid_email(email) is ok


# ---------------------------------------------------------------- endpoints


def register(client, email="dev@example.com", password="hunter2secret",
             name="Dev", org_name=None):
    return client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "name": name,
              "org_name": org_name},
    )


def login(client, email="dev@example.com", password="hunter2secret"):
    return client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )


class TestRegister:
    async def test_register_returns_user_org_token(self, app_client):
        res = await app_client.post(
            "/api/v1/auth/register",
            json={"email": "Dev@Example.com", "password": "hunter2secret",
                  "name": "Dev"},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["user"]["email"] == "dev@example.com"  # normalized
        assert body["org"]["plan"] == "free"
        assert body["api_token"].startswith("dwt_")

        # the minted token is a fully working org-scoped session
        me = await app_client.get(
            "/api/v1/auth/me", headers=auth(body["api_token"])
        )
        assert me.status_code == 200
        assert me.json()["user"]["email"] == "dev@example.com"
        assert me.json()["org"]["slug"]

    async def test_token_works_on_normal_org_routes(self, app_client):
        body = (await register(app_client)).json()
        res = await app_client.get(
            "/api/v1/orgs/me", headers=auth(body["api_token"])
        )
        assert res.status_code == 200
        assert res.json()["name"].endswith("workspace")

    async def test_custom_org_name(self, app_client):
        res = await register(app_client, org_name="Acme Robotics")
        assert res.status_code == 200
        assert res.json()["org"]["name"] == "Acme Robotics"

    async def test_duplicate_email_rejected(self, app_client):
        assert (await register(app_client)).status_code == 200
        res = await register(app_client, email="dev@example.com")
        assert res.status_code == 409

    async def test_bad_email_rejected(self, app_client):
        res = await register(app_client, email="not-an-email")
        assert res.status_code == 400

    async def test_short_password_rejected(self, app_client):
        res = await register(app_client, password="short")
        assert res.status_code == 400
        assert "at least" in res.json()["error"]

    async def test_second_registration_gets_unique_slug(self, app_client):
        a = (await register(app_client, email="one@example.com")).json()
        b = (await register(app_client, email="one@other.org")).json()
        assert a["org"]["slug"] == "one"
        assert b["org"]["slug"] == "one-2"


class TestLogin:
    async def test_login_mints_working_session(self, app_client):
        await register(app_client)
        res = await login(app_client)
        assert res.status_code == 200
        body = res.json()
        assert body["user"]["last_login_at"]
        assert body["api_token"].startswith("dwt_")
        me = await app_client.get(
            "/api/v1/auth/me", headers=auth(body["api_token"])
        )
        assert me.status_code == 200

    async def test_wrong_password_401(self, app_client):
        await register(app_client)
        res = await login(app_client, password="not-the-password")
        assert res.status_code == 401
        assert res.json()["error"] == "invalid email or password"

    async def test_unknown_email_same_error(self, app_client):
        res = await login(app_client, email="ghost@example.com")
        assert res.status_code == 401
        # identical message: no user enumeration
        assert res.json()["error"] == "invalid email or password"


class TestLogout:
    async def test_logout_revokes_session(self, app_client):
        body = (await register(app_client)).json()
        token = body["api_token"]
        res = await app_client.post(
            "/api/v1/auth/logout", headers=auth(token)
        )
        assert res.status_code == 200
        assert res.json()["revoked"] is True
        # the same token is dead now
        me = await app_client.get("/api/v1/auth/me", headers=auth(token))
        assert me.status_code == 401


class TestApiKeyManagement:
    async def test_create_list_revoke_flow(self, app_client):
        session = (await register(app_client)).json()["api_token"]

        created = await app_client.post(
            "/api/v1/tokens",
            json={"name": "ci", "scopes": "read"},
            headers=auth(session),
        )
        assert created.status_code == 200
        key = created.json()["api_token"]
        assert key.startswith("dwt_")

        # the new key authenticates on its own (read scope)
        res = await app_client.get("/api/v1/skills", headers=auth(key))
        assert res.status_code == 200

        listed = await app_client.get("/api/v1/tokens", headers=auth(session))
        rows = listed.json()["tokens"]
        assert any(t["name"] == "ci" and t["current"] is False for t in rows)
        assert any(t["current"] is True for t in rows)  # the web session

        # revoke the CI key
        key_id = created.json()["id"]
        res = await app_client.delete(
            f"/api/v1/tokens/{key_id}", headers=auth(session)
        )
        assert res.status_code == 200
        res = await app_client.get("/api/v1/skills", headers=auth(key))
        assert res.status_code == 401

    async def test_read_scoped_key_cannot_create_keys(self, app_client):
        session = (await register(app_client)).json()["api_token"]
        created = await app_client.post(
            "/api/v1/tokens", json={"name": "ro", "scopes": "read"},
            headers=auth(session),
        )
        ro_key = created.json()["api_token"]
        res = await app_client.post(
            "/api/v1/tokens", json={"name": "x"}, headers=auth(ro_key)
        )
        assert res.status_code == 403

    async def test_revoking_current_session_logs_out(self, app_client):
        body = (await register(app_client)).json()
        token = body["api_token"]
        listed = await app_client.get("/api/v1/tokens", headers=auth(token))
        current = next(t for t in listed.json()["tokens"] if t["current"])
        res = await app_client.delete(
            f"/api/v1/tokens/{current['id']}", headers=auth(token)
        )
        assert res.status_code == 200
        assert res.json()["was_current"] is True
        me = await app_client.get("/api/v1/auth/me", headers=auth(token))
        assert me.status_code == 401

    async def test_cross_org_token_isolation(self, app_client):
        alice = (await register(app_client, email="alice@example.com")).json()
        bob = (await register(app_client, email="bob@example.com")).json()
        # bob's session cannot see or revoke alice's keys
        listed = await app_client.get(
            "/api/v1/tokens", headers=auth(bob["api_token"])
        )
        alice_ids = {
            t["id"]
            for t in (
                await app_client.get(
                    "/api/v1/tokens", headers=auth(alice["api_token"])
                )
            ).json()["tokens"]
        }
        own_ids = {t["id"] for t in listed.json()["tokens"]}
        assert not alice_ids & own_ids
        for token_id in alice_ids:
            res = await app_client.delete(
                f"/api/v1/tokens/{token_id}", headers=auth(bob["api_token"])
            )
            assert res.status_code == 404


class TestAuthRateLimit:
    async def test_failed_logins_rate_limited(self, app_client, settings):
        await register(app_client)
        codes = []
        for _ in range(settings.auth_rate_limit_per_minute + 1):
            codes.append(
                (await login(app_client, password="wrong")).status_code
            )
        assert 429 in codes
        assert codes[-1] == 429


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
