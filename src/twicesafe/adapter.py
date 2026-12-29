"""Load an executable Python adapter from a filesystem path."""

from __future__ import annotations

import importlib.util
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType
from urllib.parse import urlparse

from twicesafe.isolate import container_name, isolate_command
from twicesafe.oracle import Oracle
from twicesafe.oracles.filesystem import FilesystemOracle
from twicesafe.oracles.git import GitKind, GitOracle
from twicesafe.oracles.httplog import HttpLogOracle
from twicesafe.oracles.sqlite import SqliteOracle
from twicesafe.scenarios import Adapter


def is_adapter_url(value: str) -> bool:
    parsed = urlparse(value)
    return parsed.scheme in {"http", "https", "file"}


def load_adapter(path: Path, work_dir: Path) -> Adapter:
    module = _load_module(path)
    load = getattr(module, "load", None)
    if not callable(load):
        raise RuntimeError(f"adapter {path} has no load(work_dir)")
    raw = load(work_dir)
    if not isinstance(raw, dict):
        raise TypeError(f"adapter {path} load() must return a mapping")
    return _adapter_from_mapping(path, raw)


def _load_module(path: Path) -> ModuleType:
    resolved = path.resolve()
    spec = importlib.util.spec_from_file_location(
        f"twicesafe_adapter_{resolved.stem}",
        resolved,
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load adapter {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _adapter_from_mapping(path: Path, raw: Mapping[str, object]) -> Adapter:
    command = raw.get("command")
    env = raw.get("env")
    arguments = raw.get("arguments")
    if (
        not isinstance(command, list)
        or not isinstance(env, dict)
        or not isinstance(arguments, dict)
    ):
        raise TypeError(f"adapter {path} returned invalid launch fields")
    oracle_kind = str(raw.get("oracle", "sqlite"))
    oracle, expected_match, expected_title = _oracle_from_mapping(path, raw, oracle_kind)
    env_map = {str(key): str(value) for key, value in env.items()}
    if isinstance(oracle, HttpLogOracle):
        env_map.setdefault("TWICESAFE_HTTP_URL", oracle.url)
    launch = [str(part) for part in command]
    isolate = raw.get("isolate")
    if isolate is not None:
        if not isinstance(isolate, dict):
            raise TypeError(f"adapter {path} isolate must be a mapping")
        work_dir = Path(str(raw.get("work_dir", "")))
        if not str(work_dir):
            raise TypeError(f"adapter {path} isolate requires work_dir")
        network_raw = isolate.get("network", [])
        if not isinstance(network_raw, list):
            raise TypeError(f"adapter {path} isolate network must be a list")
        launch = isolate_command(
            launch,
            image=str(isolate["image"]),
            work_dir=work_dir,
            name=container_name(work_dir),
            network=[str(item) for item in network_raw],
            env=env_map,
        )
    key_arg = raw.get("idempotency_key_arg")
    return Adapter(
        name=str(raw["name"]),
        command=tuple(launch),
        env=env_map,
        tool=str(raw["tool"]),
        arguments=dict(arguments),
        oracle=oracle,
        expected_title=expected_title,
        expected_count=_as_int(raw["expected_count"]),
        idempotent_hint=bool(raw["idempotent_hint"]),
        idempotency_key_arg=None if key_arg is None else str(key_arg),
        key_honoured=bool(raw.get("key_honoured", False)),
        expected_match=expected_match,
        transport=str(raw.get("transport", "stdio")),
        url=None if raw.get("url") is None else str(raw.get("url")),
    )


def _oracle_from_mapping(
    path: Path,
    raw: Mapping[str, object],
    oracle_kind: str,
) -> tuple[Oracle, dict[str, object], str]:
    if oracle_kind == "sqlite":
        db_path = Path(str(raw["db_path"]))
        expected_title = str(raw["expected_title"])
        match = _expected_match(raw, {"title": expected_title})
        config = raw.get("oracle_config")
        table = "tickets"
        id_column = "id"
        title_column = "title"
        if isinstance(config, dict):
            table = str(config.get("table", table))
            id_column = str(config.get("id_column", id_column))
            title_column = str(config.get("title_column", title_column))
        return (
            SqliteOracle(
                db_path,
                table=table,
                id_column=id_column,
                title_column=title_column,
            ),
            match,
            expected_title,
        )
    config = raw.get("oracle_config")
    if not isinstance(config, dict):
        raise TypeError(f"adapter {path} oracle_config must be a mapping")
    marker = str(config.get("marker", raw.get("expected_title", "repeat-delivery")))
    if oracle_kind == "filesystem":
        root = Path(str(config["root"]))
        match = _expected_match(raw, {"marker": marker})
        reset_paths = _reset_paths(config)
        return FilesystemOracle(root, marker, reset_paths=reset_paths), match, marker
    if oracle_kind == "git":
        repo = Path(str(config["repo"]))
        kind_raw = str(config.get("kind", "commit"))
        if kind_raw not in {"commit", "branch"}:
            raise ValueError("git oracle kind must be commit or branch")
        kind: GitKind = "commit" if kind_raw == "commit" else "branch"
        match = _expected_match(raw, {"marker": marker, "kind": kind})
        return GitOracle(repo, kind=kind, marker=marker), match, marker
    if oracle_kind == "httplog":
        match = _expected_match(raw, {"marker": marker})
        return HttpLogOracle(marker), match, marker
    raise ValueError(f"adapter {path} has unknown oracle {oracle_kind}")


def _expected_match(
    raw: Mapping[str, object],
    default: dict[str, object],
) -> dict[str, object]:
    match = raw.get("expected_match")
    if match is None:
        return default
    if not isinstance(match, dict):
        raise TypeError("expected_match must be a mapping")
    return {str(key): value for key, value in match.items()}


def _reset_paths(config: Mapping[str, object]) -> tuple[Path, ...]:
    raw = config.get("reset_paths", [])
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise TypeError("reset_paths must be a list")
    return tuple(Path(str(item)) for item in raw)


def _as_int(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError("expected_count must be an int")
    return value
