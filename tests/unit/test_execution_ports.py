"""Unit tests - M3: sandbox, model clients, vault."""

import pytest

from driftwatch.m3_execution.model_client import (
    SKILL_BLOCK,
    AnthropicClient,
    MockModelClient,
    ModelError,
    OpenAIClient,
    ScriptedBehavior,
)
from driftwatch.m3_execution.sandbox import (
    DockerSandbox,
    LocalProcessSandbox,
    SandboxError,
)
from driftwatch.m3_execution.vault import FernetVault, InMemoryVault, VaultError


class TestLocalSandbox:
    async def test_echo(self):
        s = LocalProcessSandbox()
        res = await s.run(["/bin/echo", "hello"])
        assert res["ok"] and res["stdout"].strip() == "hello"
        assert res["duration_ms"] >= 0

    async def test_exit_code(self):
        res = await LocalProcessSandbox().run(["/bin/sh", "-c", "exit 3"])
        assert not res["ok"] and res["exit_code"] == 3

    async def test_timeout(self):
        with pytest.raises(SandboxError, match="timeout"):
            await LocalProcessSandbox().run(["/bin/sleep", "5"], timeout_s=0.2)

    async def test_missing_binary(self):
        with pytest.raises(SandboxError, match="not found"):
            await LocalProcessSandbox().run(["/no/such/binary"])

    async def test_input_pipe(self):
        res = await LocalProcessSandbox().run(["/bin/cat"], input_text="piped")
        assert "piped" in res["stdout"]

    async def test_output_cap(self):
        res = await LocalProcessSandbox().run(
            ["/bin/sh", "-c", "head -c 400000 /dev/zero | tr '\\0' 'x'"]
        )
        assert len(res["stdout"]) <= 200_000

    async def test_command_validation(self):
        with pytest.raises(SandboxError):
            await LocalProcessSandbox().run([])
        with pytest.raises(SandboxError):
            await LocalProcessSandbox().run(["ok", None])


class TestDockerSandbox:
    async def test_requires_docker(self):
        import shutil

        if shutil.which("docker"):
            pytest.skip("docker present in environment")
        with pytest.raises(SandboxError, match="docker"):
            await DockerSandbox().run(["echo", "hi"])


class TestScriptedBehavior:
    def test_skilled_echoes_skill_content(self):
        system = f"harness preamble\n{SKILL_BLOCK}\nname: sk\n" \
                 "description: Does invoicing reconciliation reliably\n" \
                 "- First step line\n- Second step\n"
        out = ScriptedBehavior()(system, "any prompt")
        assert out.startswith("SKILLED: sk")
        assert "invoicing" in out
        assert "First step line" in out

    def test_unskilled_generic(self):
        out = ScriptedBehavior()("You are a helpful assistant.", "p")
        assert out.startswith("GENERIC:")
        assert "skill" not in out.replace("No skill content available.", "")

    def test_degraded_never_skilled(self):
        out = ScriptedBehavior(degraded=True)(f"{SKILL_BLOCK}\nname: x", "p")
        assert "COULD NOT" in out
        assert "name:" not in out


class TestMockModelClient:
    async def test_default_script(self):
        c = MockModelClient()
        out = await c.complete("m1", "plain system", "prompt")
        assert out["model"] == "m1"
        assert out["tokens"] > 0

    async def test_custom_script(self):
        c = MockModelClient(scripts={"m2": lambda system, prompt: "CUSTOM"})
        out = await c.complete("m2", "s", "p")
        assert out["text"] == "CUSTOM"

    async def test_env_degraded_models(self, settings, monkeypatch):
        settings.mock_degraded_models = "bad-model, other"
        c = MockModelClient()
        good = await c.complete("ok-model", f"{SKILL_BLOCK}\nname: x", "p")
        bad = await c.complete("bad-model", f"{SKILL_BLOCK}\nname: x", "p")
        assert good["text"].startswith("SKILLED:")
        assert bad["text"].startswith("SKILLED RESPONSE COULD NOT")


class TestRealClients:
    async def test_anthropic_requires_key(self):
        with pytest.raises(ModelError, match="BYOK"):
            await AnthropicClient().complete("claude-x", "s", "p")

    async def test_openai_requires_key(self):
        with pytest.raises(ModelError, match="BYOK"):
            await OpenAIClient().complete("gpt-x", "s", "p")

    async def test_anthropic_success_and_usage(self, monkeypatch):
        import httpx

        def handler(request: httpx.Request) -> httpx.Response:
            assert request.headers["x-api-key"] == "k-1"
            return httpx.Response(200, json={
                "content": [{"type": "text", "text": "hello world"}],
                "usage": {"input_tokens": 3, "output_tokens": 2},
            })

        client = AnthropicClient()
        monkeypatch.setattr(client, "BASE", "https://api.test/messages")
        _patch_async_client(monkeypatch, httpx.MockTransport(handler))
        out = await client.complete("claude-x", "sys", "prompt", api_key="k-1")
        assert out["text"] == "hello world"
        assert out["tokens"] == 5

    async def test_anthropic_http_error(self, monkeypatch):
        import httpx

        def handler(request):
            return httpx.Response(429, text="rate limited")

        client = AnthropicClient()
        monkeypatch.setattr(client, "BASE", "https://api.test/messages")
        _patch_async_client(monkeypatch, httpx.MockTransport(handler))
        with pytest.raises(ModelError, match="429"):
            await client.complete("claude-x", "s", "p", api_key="k")

    async def test_openai_success(self, monkeypatch):
        import httpx

        def handler(request: httpx.Request) -> httpx.Response:
            assert request.headers["Authorization"] == "Bearer k-2"
            return httpx.Response(200, json={
                "choices": [{"message": {"content": "answer"}}],
                "usage": {"total_tokens": 11},
            })

        client = OpenAIClient()
        monkeypatch.setattr(client, "BASE", "https://api.test/chat")
        _patch_async_client(monkeypatch, httpx.MockTransport(handler))
        out = await client.complete("gpt-x", "sys", "prompt", api_key="k-2")
        assert out["text"] == "answer"
        assert out["tokens"] == 11


def _patch_async_client(monkeypatch, transport):
    """Force httpx.AsyncClient to use the mock transport."""
    import httpx

    original = httpx.AsyncClient

    def patched(*args, **kwargs):
        kwargs["transport"] = transport
        return original(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", patched)


class TestVaults:
    def test_fernet_roundtrip(self):
        v = FernetVault(secret="my-secret")
        token = v.encrypt("sk-live-abc")
        assert token != "sk-live-abc"
        assert v.decrypt(token) == "sk-live-abc"

    def test_fernet_tamper(self):
        v = FernetVault(secret="s1")
        token = v.encrypt("secret")
        with pytest.raises(VaultError):
            v.decrypt(token[:-4] + "AAAA")

    def test_fernet_wrong_secret(self):
        token = FernetVault(secret="a").encrypt("x")
        with pytest.raises(VaultError):
            FernetVault(secret="b").decrypt(token)

    def test_fernet_empty(self):
        with pytest.raises(VaultError):
            FernetVault(secret="a").encrypt("")

    def test_inmemory(self):
        v = InMemoryVault()
        assert v.decrypt(v.encrypt("x")) == "x"
        with pytest.raises(VaultError):
            v.decrypt("unknown")
