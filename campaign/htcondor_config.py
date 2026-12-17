"""Shared, versioned HTCondor deployment settings.

This module contains deployment configuration only; credentials and tokens are
never stored here.  Workflow-specific resources remain in each workflow's
configuration.
"""
import hashlib
import json
import os
from pathlib import Path


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def _default_path():
    candidates = []
    configured = os.environ.get("FLASH_HTCONDOR_CONFIG")
    if configured:
        candidates.append(Path(configured))
    candidates.extend((Path.cwd() / "htcondor.json",
                       Path(__file__).resolve().parents[1] / "config" / "htcondor.json"))
    for path in candidates:
        if path.is_file():
            return path
    raise FileNotFoundError("shared HTCondor configuration not found")


def load(path=None):
    path = Path(path) if path is not None else _default_path()
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != "flash-htcondor-v1":
        raise ValueError("unsupported HTCondor configuration schema")
    if not isinstance(data.get("schedd"), str) or not data["schedd"]:
        raise ValueError("schedd must be a non-empty string")
    oauth = data.get("oauth")
    if not isinstance(oauth, dict):
        raise ValueError("oauth settings are required")
    service = oauth.get("service")
    permissions = oauth.get("permissions")
    if not isinstance(service, str) or not service.isidentifier():
        raise ValueError("oauth service must be an identifier")
    if (not isinstance(permissions, list) or not permissions
            or any(not isinstance(item, str) or not item for item in permissions)
            or len(set(permissions)) != len(permissions)):
        raise ValueError("oauth permissions must be a non-empty unique string list")
    if oauth.get("credential_filename") != service + ".use":
        raise ValueError("credential filename must match the configured OAuth service")
    transfer = data.get("transfer")
    if not isinstance(transfer, dict) or transfer.get("should_transfer_files") != "YES" \
            or transfer.get("when_to_transfer_output") != "ON_EXIT":
        raise ValueError("HTCondor transfer policy must be YES/ON_EXIT")
    return data, hashlib.sha256(_canonical(data)).hexdigest()


def submit_lines(data):
    oauth = data["oauth"]
    transfer = data["transfer"]
    return (f"should_transfer_files = {transfer['should_transfer_files']}\n"
            f"when_to_transfer_output = {transfer['when_to_transfer_output']}\n"
            f"use_oauth_services = {oauth['service']}\n"
            f"{oauth['service']}_oauth_permissions = {','.join(oauth['permissions'])}\n"
            f"environment = \"FLASH_HTCONDOR_CREDENTIAL_FILENAME={oauth['credential_filename']}\"")


def credential_filename(data):
    return data["oauth"]["credential_filename"]


def archive(path, data, config_sha256):
    value = dict(data)
    value["config_sha256"] = config_sha256
    Path(path).write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
