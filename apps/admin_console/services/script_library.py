# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License"), you may
# not use this file except in compliance with the License. You may obtain a
# copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
# WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
# License for the specific language governing permissions and limitations
# under the License.

"""Host-script library for automations with ``action_type == "script"``.

A *script pack* is a directory containing an ``artemis-script.json`` manifest
plus the code it points at. Packs are discovered from one or more library
roots; the manifest is the only way in — automations reference scripts by
manifest ``id`` and pass a plain argv list, never a shell string, so the
admin API can never be turned into arbitrary host command execution.

Library roots (first hit wins for a duplicated ``id``):

1. ``$ARTEMIS_SCRIPT_DIRS`` (``os.pathsep``-separated), if set;
2. ``<admin_console>/script_library`` (packs shipped with Artemis);
3. ``~/.local/share/artemis/script_library`` (operator-installed packs).

Manifest fields::

    {
      "id": "coin-farm/device-ready",       // required, unique
      "name": "Device ready check",          // required
      "description": "...",
      "entry": "device_ready.py",            // required, inside the pack dir
      "interpreter": "python3",              // optional; default: .py -> the
                                             // daemon interpreter, else direct exec
      "args": [{"name": "count", "type": "int", "required": false,
                "default": "1", "label": "Count"}],
      "timeout_seconds": 300,
      "requires_device": true                // hold the device lease while running
    }
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
from typing import Any

MANIFEST_NAME = "artemis-script.json"
_MAX_DEPTH = 4


def library_roots() -> list[Path]:
    raw = os.environ.get("ARTEMIS_SCRIPT_DIRS", "").strip()
    if raw:
        return [Path(p).expanduser() for p in raw.split(os.pathsep) if p.strip()]
    here = Path(__file__).resolve()
    # apps/admin_console/services/script_library.py -> apps/admin_console
    admin_console = here.parent.parent
    return [
        admin_console / "script_library",
        Path.home() / ".local" / "share" / "artemis" / "script_library",
    ]


def _load_one(pack_dir: Path, data: dict[str, Any]) -> dict[str, Any] | None:
    if not data.get("id") or not data.get("entry"):
        return None
    entry = (pack_dir / str(data["entry"])).resolve()
    # Entry must be a real file inside its pack directory (no escaping out).
    if not entry.is_file() or pack_dir.resolve() not in entry.parents:
        return None
    try:
        timeout = int(data.get("timeout_seconds") or 300)
    except (TypeError, ValueError):
        timeout = 300
    return {
        "id": str(data["id"]),
        "name": str(data.get("name") or data["id"]),
        "description": str(data.get("description") or ""),
        "entry": str(data["entry"]),
        "interpreter": data.get("interpreter"),
        "args": data.get("args") or [],
        "timeout_seconds": timeout,
        "requires_device": bool(data.get("requires_device", False)),
        "pack_dir": str(pack_dir),
        "entry_path": str(entry),
    }


def _load_manifest(path: Path) -> list[dict[str, Any]]:
    """Parse one manifest file: a single script object, or a pack with a
    ``scripts`` list sharing one pack directory."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(data, dict):
        return []
    items = data.get("scripts") if isinstance(data.get("scripts"), list) else [data]
    out = []
    for item in items:
        if isinstance(item, dict):
            manifest = _load_one(path.parent, item)
            if manifest:
                out.append(manifest)
    return out


def list_scripts() -> list[dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for root in library_roots():
        if not root.is_dir():
            continue
        for manifest_path in root.rglob(MANIFEST_NAME):
            if len(manifest_path.relative_to(root).parts) > _MAX_DEPTH:
                continue
            for manifest in _load_manifest(manifest_path):
                if manifest["id"] not in found:
                    found[manifest["id"]] = manifest
    return sorted(found.values(), key=lambda m: m["id"])


def get_script(script_id: str) -> dict[str, Any] | None:
    for manifest in list_scripts():
        if manifest["id"] == script_id:
            return manifest
    return None


def validate_action_config(action_config: dict[str, Any] | None) -> dict[str, Any]:
    """Validate/normalize an automation's script action_config.

    Raises ValueError with a user-facing message on any problem.
    """
    config = dict(action_config or {})
    script_id = str(config.get("script_id") or "").strip()
    if not script_id:
        raise ValueError("script action needs action_config.script_id.")
    manifest = get_script(script_id)
    if manifest is None:
        raise ValueError(f"Unknown script_id {script_id!r}: not in the script library.")
    args = config.get("args") or []
    if not isinstance(args, list) or not all(isinstance(a, (str, int, float)) for a in args):
        raise ValueError("script action_config.args must be a list of scalars.")
    args = [str(a) for a in args]
    required = [a for a in manifest["args"] if isinstance(a, dict) and a.get("required")]
    if len(args) < len(required):
        missing = [str(a.get("name")) for a in required[len(args):]]
        raise ValueError(f"script {script_id!r} is missing required arg(s): {', '.join(missing)}.")
    timeout = config.get("timeout_seconds", manifest["timeout_seconds"])
    try:
        timeout = int(timeout)
    except (TypeError, ValueError):
        raise ValueError("script action_config.timeout_seconds must be an integer.") from None
    if not 5 <= timeout <= 86400:
        raise ValueError("script action_config.timeout_seconds must be between 5 and 86400.")
    # Optional generic failure fallback (opt-in per automation): when the
    # script exits with one of fallback_on_exit_codes, the scheduler may
    # dispatch fallback_goal (a narrow agent goal) once per cooldown window.
    # Goal text may use {app} {app_label} {kind} {result} placeholders,
    # filled from the script's final JSON line.
    fallback_codes = config.get("fallback_on_exit_codes") or [4, 5, 7]
    try:
        fallback_codes = sorted({int(c) for c in fallback_codes})
    except (TypeError, ValueError):
        raise ValueError("script action_config.fallback_on_exit_codes must be integers.") from None
    try:
        fallback_cooldown = int(config.get("fallback_cooldown_seconds", 1800))
    except (TypeError, ValueError):
        raise ValueError("script action_config.fallback_cooldown_seconds must be an integer.") from None
    return {
        "script_id": script_id,
        "args": args,
        "timeout_seconds": timeout,
        "requires_device": bool(config.get("requires_device", manifest["requires_device"])),
        "fallback_goal": str(config.get("fallback_goal") or ""),
        "fallback_on_exit_codes": fallback_codes,
        "fallback_cooldown_seconds": max(60, fallback_cooldown),
    }


def build_command(manifest: dict[str, Any], args: list[str]) -> list[str]:
    entry = manifest["entry_path"]
    interpreter = manifest.get("interpreter")
    if interpreter:
        return [str(interpreter), entry, *args]
    if entry.endswith(".py"):
        return [sys.executable, entry, *args]
    return [entry, *args]
