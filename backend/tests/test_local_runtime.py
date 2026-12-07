"""Local lifecycle boundaries: identity, configuration and recoverable data."""

import io
import json
import os
import subprocess
import sys
import tarfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psutil
import pytest

from app import cli
from app import local_runtime as runtime


def test_desktop_single_user_profile_is_persisted_and_not_implicitly_converted(
    tmp_path,
):
    """Persist the selected profile and reject an implicit conversion."""
    config = runtime.initialize(tmp_path, profile="desktop_single_user")
    original = (tmp_path / "installation.json").read_bytes()
    assert config["deployment_profile"] == "desktop_single_user"
    assert config["apps_path"] == str(tmp_path / "integral-apps")
    descriptor = runtime.status(tmp_path)
    assert descriptor["deployment_profile"] == "desktop_single_user"
    assert descriptor["desktop_contract_version"] == 1
    assert "desktop_single_user" in descriptor["supported_deployment_profiles"]
    assert descriptor["runtime_contract_version"] == 1
    assert descriptor["supported_runtime_presets"] == ["hosted", "local"]
    with pytest.raises(runtime.RuntimeErrorDetail, match="explicit reviewed migration"):
        runtime.initialize(tmp_path, profile="server")
    assert (tmp_path / "installation.json").read_bytes() == original


def test_legacy_installation_keeps_server_profile(tmp_path):
    """Legacy installs stay server-profile until explicit migration."""
    config = runtime.initialize(tmp_path)
    config.pop("deployment_profile")
    runtime.private_json(tmp_path / "installation.json", config)
    config = runtime.initialize(tmp_path)
    assert config["deployment_profile"] == "server"
    with pytest.raises(runtime.RuntimeErrorDetail, match="explicit reviewed migration"):
        runtime.initialize(tmp_path, profile="desktop_single_user")


@pytest.mark.parametrize("profile", ["server", "desktop_single_user"])
def test_concurrent_initialization_preserves_one_identity(tmp_path, profile):
    """Concurrent initialization preserves one identity."""
    with ThreadPoolExecutor(max_workers=4) as pool:
        configs = list(
            pool.map(lambda _: runtime.initialize(tmp_path, profile=profile), range(8))
        )
    assert all(config == configs[0] for config in configs)
    assert runtime.initialize(tmp_path) == configs[0]
    if os.name != "nt":
        assert (tmp_path / "installation.json").stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("body", ["{}", "", "[]", "not-json"])
def test_existing_empty_or_damaged_control_file_never_generates_new_keys(
    tmp_path, body
):
    """Existing empty or damaged control file never generates new keys."""
    path = tmp_path / "installation.json"
    path.write_text(body)
    with pytest.raises(runtime.RuntimeErrorDetail):
        runtime.initialize(tmp_path)
    assert path.read_text() == body


@pytest.mark.parametrize(
    "key",
    [
        "jwt_key",
        "credential_key",
        "oauth_key",
        "database_password",
        "control_token",
        "installation_id",
    ],
)
def test_existing_incomplete_installation_refuses_without_replacing_keys(tmp_path, key):
    """Existing incomplete installation refuses without replacing keys."""
    config = runtime.initialize(tmp_path)
    config.pop(key)
    runtime.private_json(tmp_path / "installation.json", config)
    original = (tmp_path / "installation.json").read_bytes()
    with pytest.raises(
        runtime.RuntimeErrorDetail, match=f"Installation {key} is missing or invalid"
    ):
        runtime.initialize(tmp_path)
    assert (tmp_path / "installation.json").read_bytes() == original


@pytest.mark.parametrize("key", ["credential_key", "oauth_key"])
def test_malformed_managed_encryption_key_is_actionable_and_never_rotated(
    tmp_path, key
):
    """Malformed managed encryption key is actionable and never rotated."""
    config = runtime.initialize(tmp_path)
    config[key] = "malformed-key-that-must-never-be-printed"
    runtime.private_json(tmp_path / "installation.json", config)
    with pytest.raises(runtime.RuntimeErrorDetail) as error:
        runtime.initialize(tmp_path)
    assert config[key] not in str(error.value)
    assert runtime.read_json(tmp_path / "installation.json") == config


def test_reused_pid_never_counts_as_our_runtime(tmp_path):
    """Reused pid never counts as our runtime."""
    process = psutil.Process()
    runtime.private_json(
        tmp_path / "runtime.json",
        {
            "pid": process.pid,
            "created": process.create_time() - 1,
            "state": "ready",
        },
    )
    assert runtime.status(tmp_path)["state"] == "stopped"
    assert runtime._process(runtime.read_json(tmp_path / "runtime.json")) is None


def test_client_shutdown_does_not_stop_a_replacement_process(tmp_path, monkeypatch):
    """A desktop cannot stop a runtime that replaced the instance it started."""
    process = psutil.Process()
    runtime.private_json(
        tmp_path / "runtime.json",
        {
            "pid": process.pid,
            "created": process.create_time(),
            "state": "starting",
        },
    )

    def forbidden_stop(_home):
        raise AssertionError("replacement runtime must remain alive")

    monkeypatch.setattr(runtime, "_stop", forbidden_stop)
    assert (
        runtime.stop(
            tmp_path,
            expected_pid=process.pid,
            expected_created=process.create_time() - 1,
        )["state"]
        == "starting"
    )


def test_descriptor_never_exports_keys(tmp_path, capsys):
    """Descriptor never exports keys."""
    config = runtime.initialize(tmp_path)
    assert cli.main(["status", "--home", str(tmp_path), "--json"]) == 0
    descriptor = capsys.readouterr().out
    assert json.loads(descriptor)["contract_version"] == 1
    for key in ("jwt_key", "credential_key", "control_token", "database_password"):
        assert config[key] not in descriptor


@pytest.mark.parametrize(
    "name,kind",
    [
        ("../escape", "file"),
        ("/absolute", "file"),
        ("files/link", "symlink"),
        ("C:\\escape", "file"),
    ],
)
def test_restore_refuses_paths_and_links_without_partial_install(tmp_path, name, kind):
    """Restore refuses paths and links without partial install."""
    archive_path = tmp_path / "bad.tar.gz"
    with tarfile.open(archive_path, "w:gz") as archive:
        entry = tarfile.TarInfo(name)
        if kind == "symlink":
            entry.type = tarfile.SYMTYPE
            entry.linkname = "/etc/passwd"
            archive.addfile(entry)
        else:
            entry.size = 3
            archive.addfile(entry, io.BytesIO(b"bad"))
    with pytest.raises(runtime.RuntimeErrorDetail):
        runtime.restore(tmp_path / "restored", archive_path)
    assert not (tmp_path / "restored").exists()


def test_backup_restore_retains_identity_keys_and_files(tmp_path):
    """Backup restore retains identity keys and files."""
    home = tmp_path / "source"
    config = runtime.initialize(home)
    (home / "files" / "note.txt").write_text("retained knowledge")
    config["runtime_python"] = "/old/machine/python"
    runtime.private_json(home / "installation.json", config)
    archive = runtime.backup(home, tmp_path / "backup.tar.gz")
    restored = tmp_path / "restored"
    runtime.restore(restored, archive)
    actual = runtime.initialize(restored)
    assert actual["installation_id"] == config["installation_id"]
    assert actual["credential_key"] == config["credential_key"]
    assert actual["oauth_key"] == config["oauth_key"]
    assert actual["jwt_key"] != config["jwt_key"]
    assert actual["control_token"] != config["control_token"]
    assert runtime.read_json(restored / "recovery.json")["status"] == "quarantined"
    with pytest.raises(runtime.RuntimeErrorDetail, match="quarantined"):
        runtime.start(restored, open_browser=False)
    assert (restored / "files/note.txt").read_text() == "retained knowledge"
    with pytest.raises(runtime.RuntimeErrorDetail):
        runtime.restore(restored, archive)


def test_managed_environment_excludes_checkout_dotenv(tmp_path):
    """Managed environment excludes checkout dotenv."""
    custom = tmp_path / "settings.env"
    custom.write_text("DEBUG=false\nADMIN_EMAIL=managed@example.test\n")
    env = dict(os.environ)
    for name in (
        "DEBUG",
        "ADMIN_EMAIL",
        "INTEGRAL_NATIVE_MODEL",
        "INTEGRAL_NATIVE_HARNESS_ENABLED",
    ):
        env.pop(name, None)
    env["INTEGRAL_ENV_FILE"] = str(custom)
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import pytest; from app.main import settings; import os,json; "
            "print(json.dumps({'debug':settings.DEBUG,'admin':os.getenv('ADMIN_EMAIL'),"
            "'model':os.getenv('INTEGRAL_NATIVE_MODEL'),'toggle':os.getenv('INTEGRAL_NATIVE_HARNESS_ENABLED')}))",
        ],
        env=env,
        cwd=Path(__file__).parents[1],
        check=True,
        capture_output=True,
        text=True,
    )
    assert json.loads(result.stdout.strip().splitlines()[-1]) == {
        "debug": False,
        "admin": "managed@example.test",
        "model": None,
        "toggle": None,
    }


def test_managed_child_keeps_real_auth_and_postgres(tmp_path, monkeypatch):
    """Managed child keeps auth and launcher-controlled profile settings."""
    monkeypatch.setenv("TESTING", "1")
    monkeypatch.setenv("DEBUG", "true")
    (tmp_path / "settings.env").write_text(
        "INTEGRAL_DEPLOYMENT_PROFILE=server\nREGISTRATION_OPEN=true\nWEB_CONCURRENCY=8\n"
    )
    config = runtime.initialize(tmp_path, profile="desktop_single_user")
    env = runtime._environment(
        tmp_path, config, "postgresql://private", 4000, 9006, None
    )
    assert "TESTING" not in env
    assert env["DEBUG"] == "false"
    assert env["RATE_LIMIT_DISABLED"] == "0"
    assert env["JVSPATIAL_DB_TYPE"] == "postgres"
    assert env["INTEGRAL_CORE_ONLY"] == "0"
    assert env["INTEGRAL_DEPLOYMENT_PROFILE"] == "desktop_single_user"
    assert env["REGISTRATION_OPEN"] == "false"
    assert env["JVSPATIAL_DB_LOGGING_ENABLED"] == "true"
    assert env["WORKERS"] == env["WEB_CONCURRENCY"] == "1"
    assert env["INTEGRAL_PACKAGE_PATHS"] == str(tmp_path / "integral-apps")


def test_backup_preserves_external_apps_and_relocates_the_path(tmp_path):
    """External package definitions travel with the restored installation."""
    home = tmp_path / "home"
    apps = tmp_path / "business-apps"
    apps.mkdir()
    (apps / "definition.yaml").write_text("retained definition")
    config = runtime.initialize(home)
    config["apps_path"] = str(apps)
    runtime.private_json(home / "installation.json", config)
    archive = runtime.backup(home, tmp_path / "apps-backup.tar.gz")
    restored = tmp_path / "restored"
    runtime.restore(restored, archive)
    assert runtime.read_json(restored / "installation.json")["apps_path"] == str(
        restored / "integral-apps"
    )
    assert (
        restored / "integral-apps/definition.yaml"
    ).read_text() == "retained definition"


@pytest.mark.parametrize("identity", [None, "jvagent"])
def test_up_cannot_reopen_a_legacy_runtime(tmp_path, monkeypatch, identity):
    """Up cannot reopen a legacy runtime."""
    monkeypatch.setattr(
        runtime,
        "status",
        lambda _home: {"state": "ready", "harness_provider_id": identity},
    )
    with pytest.raises(runtime.RuntimeErrorDetail, match="pre-native Core"):
        runtime.start(tmp_path, open_browser=False)


def test_stopped_descriptor_identifies_builtin_native_default(tmp_path):
    """Stopped descriptor identifies builtin native default."""
    result = runtime.status(tmp_path)
    assert result["default_harness_provider_id"] == "integral_native"
    assert result["harness_provider_id"] is None


@pytest.mark.parametrize(
    "content",
    [
        'INTEGRAL_NATIVE_MODEL="unclosed\n',
        "INTEGRAL_NATIVE_MODEL\n",
        "INTEGRAL_NATIVE_MODEL=first\nINTEGRAL_NATIVE_MODEL=second\n",
    ],
)
def test_ambiguous_settings_fail_before_starting_or_changing_keys(tmp_path, content):
    """Ambiguous settings fail before starting or changing keys."""
    config = runtime.initialize(tmp_path)
    original = (tmp_path / "installation.json").read_bytes()
    (tmp_path / "settings.env").write_text(content)
    with pytest.raises(
        runtime.RuntimeErrorDetail, match="settings.env assignment at line"
    ):
        runtime.start(tmp_path, open_browser=False)
    assert (tmp_path / "installation.json").read_bytes() == original
    assert config == runtime.initialize(tmp_path)
    assert not (tmp_path / "runtime.json").exists()


def test_managed_settings_are_authoritative_across_launch_environments(
    tmp_path, monkeypatch
):
    """Managed settings are authoritative across launch environments."""
    config = runtime.initialize(tmp_path)
    (tmp_path / "settings.env").write_text(
        "INTEGRAL_NATIVE_MODEL=ollama/my-model\nOLLAMA_API_BASE=http://127.0.0.1:11434\nDEBUG=true\nINTEGRAL_CREDENTIAL_ENC_KEY=wrong\nJVSPATIAL_AUTH_ENABLED=false\n"
    )
    monkeypatch.setenv("INTEGRAL_NATIVE_MODEL", "openai/unrelated-terminal-model")
    env = runtime._environment(
        tmp_path, config, "postgresql://private", 4000, 9006, None
    )
    assert env["INTEGRAL_NATIVE_MODEL"] == "ollama/my-model"
    assert env["OLLAMA_API_BASE"] == "http://127.0.0.1:11434"
    assert env["DEBUG"] == "false"
    assert env["INTEGRAL_CREDENTIAL_ENC_KEY"] == config["credential_key"]
    assert env["JVSPATIAL_AUTH_ENABLED"] == "true"


@pytest.mark.smoke
def test_managed_runtime_does_not_inherit_another_installations_configuration(
    tmp_path, monkeypatch
):
    """Managed runtime does not inherit another installations configuration."""
    config = runtime.initialize(tmp_path)
    poison = {
        "INTEGRAL_NATIVE_MODEL": "openai/unrelated-model",
        "INTEGRAL_NATIVE_TURN_TOKEN_LIMIT": "invalid",
        "OLLAMA_API_BASE": "http://unrelated-daemon.invalid",
        "OPENAI_API_KEY": "unrelated-private-key",
        "INTEGRAL_HOST_EXTENSION_MODULE": "unrelated.extension",
        "REGISTRATION_OPEN": "false",
        "ADMIN_EMAIL": "unrelated@example.com",
        "ADMIN_PASSWORD": "unrelated-private-password",
        "SECRET_KEY": "unrelated-private-signing-key",
        "JVSPATIAL_AUTH_ENABLED": "false",
        "TESTING": "1",
        "PYTEST_CURRENT_TEST": "unrelated-test",
    }
    for key, value in poison.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example:8080")
    monkeypatch.setenv("SSL_CERT_FILE", "/custom/ca.pem")
    monkeypatch.setenv("LC_ALL", "C.UTF-8")
    env = runtime._environment(
        tmp_path, config, "postgresql://private", 4000, 9006, None
    )
    for key in poison:
        assert env.get(key) != poison[key]
    assert env["OPENAI_API_KEY"] == ""
    assert env["HTTPS_PROXY"] == "http://proxy.example:8080"
    assert env["SSL_CERT_FILE"] == "/custom/ca.pem"
    assert env["LC_ALL"] == "C.UTF-8"
    assert env["PATH"] == os.environ["PATH"]
    assert env["INTEGRAL_CREDENTIAL_ENC_KEY"] == config["credential_key"]


@pytest.mark.smoke
def test_explicit_settings_resolve_without_importing_terminal_provider_values(
    tmp_path, monkeypatch
):
    """Explicit settings resolve without importing terminal provider values."""
    monkeypatch.setenv("OPENAI_API_KEY", "unrelated-private-key")
    monkeypatch.setenv("INTEGRAL_NATIVE_MODEL", "openai/unrelated-model")
    (tmp_path / "settings.env").write_text(
        "PROVIDER=ollama\n"
        "INTEGRAL_NATIVE_MODEL=${PROVIDER}/chosen-model\n"
        "OPENAI_API_KEY=${OPENAI_API_KEY:-}\n"
        "OLLAMA_API_BASE=${OLLAMA_API_BASE:-http://127.0.0.1:11434}\n"
    )
    env = runtime._environment(
        tmp_path, runtime.initialize(tmp_path), "postgresql://private", 4000, 9006, None
    )
    assert env["INTEGRAL_NATIVE_MODEL"] == "ollama/chosen-model"
    assert env["OPENAI_API_KEY"] == ""
    assert env["OLLAMA_API_BASE"] == "http://127.0.0.1:11434"


@pytest.mark.smoke
def test_unresolved_settings_reference_fails_before_launch_and_preserves_keys(
    tmp_path, monkeypatch
):
    """Unresolved settings reference fails before launch and preserves keys."""
    runtime.initialize(tmp_path)
    original = (tmp_path / "installation.json").read_bytes()
    monkeypatch.setenv("UNRELATED_API_KEY", "private-terminal-secret")
    (tmp_path / "settings.env").write_text("OPENAI_API_KEY=${UNRELATED_API_KEY}\n")
    with pytest.raises(runtime.RuntimeErrorDetail) as error:
        runtime.start(tmp_path, open_browser=False)
    assert "Unresolved settings.env reference at line 1" in str(error.value)
    assert "private-terminal-secret" not in str(error.value)
    assert (tmp_path / "installation.json").read_bytes() == original
    assert not (tmp_path / "runtime.json").exists()


@pytest.mark.smoke
@pytest.mark.parametrize("key", ["TESTING", "test_mode", "PYTEST_CURRENT_TEST"])
def test_operator_settings_cannot_enable_test_authentication(tmp_path, key):
    """Operator settings cannot enable test authentication."""
    runtime.initialize(tmp_path)
    (tmp_path / "settings.env").write_text(f"{key}=1\n")
    with pytest.raises(runtime.RuntimeErrorDetail, match="Reserved test setting"):
        runtime.start(tmp_path, open_browser=False)
    assert not (tmp_path / "runtime.json").exists()


@pytest.mark.smoke
def test_child_configuration_is_independent_of_terminal_and_working_directory(
    tmp_path, monkeypatch
):
    """Child configuration is independent of terminal and working directory."""
    monkeypatch.setenv("INTEGRAL_NATIVE_TURN_TOKEN_LIMIT", "invalid")
    monkeypatch.setenv("REGISTRATION_OPEN", "false")
    (tmp_path / ".env").write_text(
        "REGISTRATION_OPEN=false\nINTEGRAL_NATIVE_TURN_TOKEN_LIMIT=invalid\n"
    )
    env = runtime._environment(
        tmp_path, runtime.initialize(tmp_path), "postgresql://private", 4000, 9006, None
    )
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from app.config import Settings; s = Settings(); "
            "assert s.REGISTRATION_OPEN is True; "
            "assert s.INTEGRAL_NATIVE_TURN_TOKEN_LIMIT == 1200000; "
            "assert s.DEBUG is False",
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.smoke
def test_free_port_rejects_accepting_listener_even_when_bind_would_succeed(monkeypatch):
    """A wildcard/Docker listener must not share the native installation port."""
    probes = []

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

    class BindableSocket(Connection):
        def bind(self, address):
            self.address = address

        def getsockname(self):
            return ("127.0.0.1", self.address[1] or 55000)

        def setsockopt(self, *args):
            pass

    def accepting_connection(address, timeout):
        probes.append(address)
        return Connection()

    monkeypatch.setattr(runtime.socket, "socket", BindableSocket)
    monkeypatch.setattr(runtime.socket, "create_connection", accepting_connection)
    assert runtime.free_port(4000) == 55000
    assert probes == [("127.0.0.1", 4000)]


@pytest.mark.smoke
def test_free_port_keeps_an_unused_preferred_port():
    with runtime.socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        preferred = sock.getsockname()[1]
    assert runtime.free_port(preferred) == preferred


@pytest.mark.parametrize(
    "heartbeat,healthy,age,enabled,code,expected",
    [
        (101, True, 1, True, 0, True),
        (99, True, 1, True, 0, False),
        (101, False, 1, True, 0, True),  # Historical dead-letter backlog.
        (None, False, None, True, 0, False),
        (101, False, 31, True, 0, False),
        (101, True, 1, False, 0, False),
        (101, True, 1, True, 1, False),
    ],
)
def test_event_worker_readiness_requires_current_boot_heartbeat(
    tmp_path, monkeypatch, heartbeat, healthy, age, enabled, code, expected
):
    from datetime import datetime, timezone

    calls = []

    def run(args, **kwargs):
        calls.append((args, kwargs))
        return subprocess.CompletedProcess(
            args,
            code,
            json.dumps(
                {
                    "healthy": healthy,
                    "change_events_enabled": enabled,
                    "heartbeat_age_seconds": age,
                    "dead_letters": 0 if healthy else 1,
                    "heartbeat": (
                        {
                            "context": {
                                "updated_at": datetime.fromtimestamp(
                                    heartbeat, timezone.utc
                                ).isoformat()
                            }
                        }
                        if heartbeat is not None
                        else None
                    ),
                }
            ),
        )

    monkeypatch.setattr(runtime.subprocess, "run", run)
    env = {"SYNTHETIC_CONFIG": "same"}
    assert runtime._event_worker_ready(tmp_path, env, 100) is expected
    assert calls[0][0][-3:] == ["worker", "events", "--status"]
    assert calls[0][1]["env"] is env
    assert calls[0][1]["timeout"] == 10


@pytest.mark.parametrize("worker_dies", [False, True])
@pytest.mark.parametrize("delivery_healthy", [True, False])
def test_supervisor_owns_event_worker_lifecycle(
    tmp_path, monkeypatch, worker_dies, delivery_healthy
):
    from app.services.storage_indexes import provision

    config = runtime.initialize(tmp_path, profile="desktop_single_user")
    spawned = []
    states = []
    ready_checks = []
    actual_private_json = runtime.private_json

    class Child:
        def __init__(self, name):
            self.name = name
            self.terminated = False

        def poll(self):
            return (
                1
                if self.terminated or (worker_dies and self.name == "events")
                else None
            )

        def terminate(self):
            self.terminated = True

        def wait(self, **kwargs):
            return 0

        def kill(self):
            self.terminated = True

    def popen(args, **kwargs):
        name = (
            "database"
            if "local_postgres.py" in str(args)
            else (
                "events"
                if "worker" in args
                else ("api" if "app.main" in args else "web")
            )
        )
        proc = Child(name)
        spawned.append((name, args, kwargs, proc))
        if name == "database":
            actual_private_json(
                tmp_path / "database.json", {"dsn": "synthetic-bootstrap-dsn"}
            )
        return proc

    def record(path, state):
        actual_private_json(path, state)
        if path.name == "runtime.json":
            states.append(dict(state))
            if state["state"] == "ready":
                (tmp_path / "stop.request").touch()

    async def initial_install(*args, **kwargs):
        return "synthetic-runtime-dsn"

    class Response:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    actual_worker_ready = runtime._event_worker_ready

    def ready(home, env, started):
        ready_checks.append((home, env, started))
        return actual_worker_ready(home, env, started)

    def status_run(args, **kwargs):
        from datetime import datetime, timezone

        # First probe must wait for the new process to publish its heartbeat.
        heartbeat = (
            {"context": {"updated_at": datetime.now(timezone.utc).isoformat()}}
            if len(ready_checks) > 1
            else None
        )
        return subprocess.CompletedProcess(
            args,
            0,
            json.dumps(
                {
                    "healthy": delivery_healthy,
                    "dead_letters": 0 if delivery_healthy else 1,
                    "change_events_enabled": True,
                    "heartbeat_age_seconds": 0 if heartbeat else None,
                    "heartbeat": heartbeat,
                }
            ),
        )

    monkeypatch.setattr(runtime, "private_json", record)
    monkeypatch.setattr(runtime, "database_python", lambda home: Path(sys.executable))
    monkeypatch.setattr(runtime.subprocess, "Popen", popen)
    monkeypatch.setattr(runtime.signal, "signal", lambda *args: None)
    monkeypatch.setattr(runtime, "_require_recovery_review", lambda *args: None)
    monkeypatch.setattr(
        runtime, "_environment", lambda *args: {"SYNTHETIC_CONFIG": "same"}
    )
    monkeypatch.setattr(provision, "initial_install", initial_install)
    monkeypatch.setattr(
        runtime.urllib.request, "urlopen", lambda *args, **kwargs: Response()
    )
    monkeypatch.setattr(runtime, "_identity", lambda *args: True)
    monkeypatch.setattr(runtime, "_event_worker_ready", ready)
    monkeypatch.setattr(runtime.subprocess, "run", status_run)
    monkeypatch.setattr(runtime.time, "sleep", lambda *args: None)
    runtime.supervise(tmp_path, 19006)
    assert [item[0] for item in spawned] == ["database", "api", "events", "web"]
    worker = spawned[2]
    assert worker[1] == [sys.executable, "-m", "app.cli", "worker", "events"]
    assert worker[2]["env"] is spawned[1][2]["env"] is spawned[3][2]["env"]
    assert all(
        proc.terminated
        for name, _, _, proc in spawned
        if name != "database" and not (worker_dies and name == "events")
    )
    assert (tmp_path / "database.stop.request").exists()
    assert states[-1]["event_worker"] == "stopped"
    if worker_dies:
        assert not ready_checks
        assert "exited" in states[-1]["error"]
        assert not any(state["state"] == "ready" for state in states)
    else:
        assert len(ready_checks) == 2
        assert any(
            state["state"] == "ready" and state["event_worker"] == "startup_ready"
            for state in states
        )


def test_seed_admin_settings_from_env_is_idempotent_and_private(tmp_path):
    source = tmp_path / "admin.env"
    source.write_text(
        "ADMIN_EMAIL=admin@example.com\n"
        "ADMIN_PASSWORD=long password # retained\n"
        "ADMIN_NAME='A. Admin'\nOTHER=ignored\n",
        encoding="utf-8",
    )
    home = tmp_path / "home"
    home.mkdir()
    (home / "settings.env").write_text("KEEP=1\nADMIN_EMAIL=\nADMIN_PASSWORD=\n")
    runtime.initialize(home, admin_env=source)
    values = runtime._operator_settings(home)
    assert values == {
        "KEEP": "1",
        "ADMIN_EMAIL": "admin@example.com",
        "ADMIN_PASSWORD": "long password",
        "ADMIN_NAME": "A. Admin",
    }
    assert (home / "settings.env").stat().st_mode & 0o777 == 0o600
    source.unlink()
    runtime.initialize(home, admin_env=source)
    assert runtime._operator_settings(home) == values


def test_failed_admin_seed_allows_a_fresh_retry(tmp_path):
    home = tmp_path / "retry"
    source = tmp_path / "admin.env"
    source.write_text("ADMIN_EMAIL=bad\nADMIN_PASSWORD=short\n")
    with pytest.raises(runtime.RuntimeErrorDetail):
        runtime.initialize(home, admin_env=source)
    assert not (home / "installation.json").exists()
    assert not (home / "settings.env").exists()
    source.write_text(
        "ADMIN_EMAIL=owner@example.com\nADMIN_PASSWORD='retry # with spaces'\n"
    )
    runtime.initialize(home, admin_env=source)
    assert runtime._operator_settings(home)["ADMIN_PASSWORD"] == "retry # with spaces"


def test_explicit_seed_leaves_existing_installation_and_credentials_alone(tmp_path):
    home = tmp_path / "plain"
    runtime.initialize(home)
    assert not (home / "settings.env").exists()
    with pytest.raises(runtime.RuntimeErrorDetail, match="new installation"):
        runtime.initialize(home, admin_env=tmp_path / "source")
    assert not (home / "settings.env").exists()


@pytest.mark.parametrize("profile", ["server", "desktop_single_user"])
@pytest.mark.parametrize("provider", ["resend", "sendgrid", "smtp"])
def test_managed_email_provider_uses_explicit_installation_settings(
    tmp_path, monkeypatch, profile, provider
):
    """The local installation's own mail configuration survives launch."""
    monkeypatch.setenv("EMAIL_PROVIDER", "other-installation")
    monkeypatch.setenv("RESEND_API_KEY", "unrelated-terminal-value")
    config = runtime.initialize(tmp_path, profile=profile)
    (tmp_path / "settings.env").write_text(
        f"EMAIL_PROVIDER={provider.upper()}\n"
        "EMAIL_FROM=sender@example.test\n"
        "RESEND_API_KEY=synthetic-local-key\n"
        "SMTP_HOST=relay.example.test\n"
        "DEBUG=true\n"
    )
    env = runtime._environment(
        tmp_path, config, "postgresql://private", 4000, 9006, None
    )
    assert env["EMAIL_PROVIDER"] == provider
    assert env["EMAIL_FROM"] == "sender@example.test"
    assert env["RESEND_API_KEY"] == "synthetic-local-key"
    assert env["SMTP_HOST"] == "relay.example.test"
    assert env["DEBUG"] == "false"
    assert env["JVSPATIAL_AUTH_ENABLED"] == "true"


def test_managed_email_does_not_inherit_terminal_or_preview_mode(tmp_path, monkeypatch):
    monkeypatch.setenv("EMAIL_PROVIDER", "resend")
    monkeypatch.setenv("RESEND_API_KEY", "unrelated-terminal-value")
    config = runtime.initialize(tmp_path)
    env = runtime._environment(
        tmp_path, config, "postgresql://private", 4000, 9006, None
    )
    assert env["EMAIL_PROVIDER"] == "console"
    assert "RESEND_API_KEY" not in env
    assert env["DEBUG"] == "false"
    (tmp_path / "settings.env").write_text("EMAIL_PROVIDER=\n")
    env = runtime._environment(
        tmp_path, config, "postgresql://private", 4000, 9006, None
    )
    assert env["EMAIL_PROVIDER"] == "console"
