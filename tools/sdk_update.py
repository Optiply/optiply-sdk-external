#!/usr/bin/env python3
"""Offline, deterministic SDK source manifest and complete snapshot verification.

No credentials, network, publication, consumer callback or live API execution.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import os
import zipfile

MANIFEST = "UPDATE_MANIFEST.json"
METHODS = {"get", "post", "put", "patch", "delete"}
UNSUPPORTED_METHODS = {"head", "options", "trace"}
TOKEN = re.compile(r"\b[A-Z][A-Za-z0-9]*(?:Service|ServiceV\d+)_[A-Za-z0-9_]+\b")
SECRET = re.compile(r"(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{30,}|xox[baprs]-[A-Za-z0-9-]{20,}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----)")


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=True) + "\n").encode()


def digest(value):
    return hashlib.sha256(value).hexdigest()


def operations(spec):
    # Independent enumeration: do not execute the candidate SDK to certify it.
    result = {}
    for path, base in spec['paths'].items():
        if path.startswith('/com.optiply.'):
            continue
        for required_origin, methods in [(None, base)] + list(base.get('x-optiply-origins', {}).items()):
            if UNSUPPORTED_METHODS & set(methods):
                raise ValueError('HTTP method is not indexed by the SDK runtime')
            for method, op in methods.items():
                if method not in METHODS:
                    if required_origin is not None:
                        raise ValueError('Invalid origin variant method')
                    continue
                origin = op.get('x-optiply-origin', 'https://' + (spec.get('host') or 'api.optiply.com'))
                if origin not in ('https://api.optiply.com', 'https://app.optiply.com') or (required_origin is not None and origin != required_origin):
                    raise ValueError('Invalid operation origin')
                key = origin + ' ' + method.upper() + ' ' + path
                if key in result:
                    raise ValueError('Unreviewed duplicate origin/path/method')
                result[key] = op
    return result


def validate_spec(spec, config):
    if any(UNSUPPORTED_METHODS & set(methods) for methods in spec["paths"].values()):
        raise ValueError("HTTP method is not indexed by the SDK runtime")
    ops = operations(spec)
    ids = {}
    for key, op in ops.items():
        name = op.get("operationId")
        if not isinstance(name, str) or not name:
            raise ValueError("Missing operationId: " + key)
        ids.setdefault(name, []).append(key)
    duplicates = {k: sorted(v) for k, v in ids.items() if len(v) > 1}
    if duplicates != config.get("duplicate_operation_ids", {}):
        raise ValueError("Unreviewed duplicate operation IDs")
    def walk(node):
        if isinstance(node, dict):
            if "$ref" in node:
                ref = node["$ref"]
                if not isinstance(ref, str) or not ref.startswith("#/"):
                    raise ValueError("Non-local schema reference")
                target = spec
                try:
                    for part in ref[2:].split("/"):
                        target = target[part.replace("~1", "/").replace("~0", "~")]
                except (KeyError, TypeError):
                    raise ValueError("Unresolved schema reference: " + ref) from None
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
    walk(spec)
    if config["audience"] == "external-agent-sdk":
        if duplicates or any(p.startswith("/com.optiply.") for p in spec["paths"]):
            raise ValueError("External surface contains duplicate/raw transport routes")
    return ops


def source_files(root):
    # Git supplies the candidate file set, never recursive inclusion of venv/logs.
    if (root / ".git").exists():
        raw = subprocess.check_output(
            ["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"])
        paths = sorted(set(raw.decode().split("\0")) - {"", MANIFEST})
    else:
        # A clean extracted full snapshot has no Git metadata.
        paths = sorted(str(p.relative_to(root)) for p in root.rglob("*")
                       if (p.is_file() or p.is_symlink()) and str(p.relative_to(root)) != MANIFEST
                       and "__pycache__" not in p.parts)
    out = {}
    for name in paths:
        p = root / name
        if p.is_symlink():
            raise ValueError("Unsafe source path: " + name)
        if not p.exists():
            continue  # tracked deletion in a reviewed working tree
        if not p.is_file() or not p.resolve().is_relative_to(root.resolve()):
            raise ValueError("Unsafe source path: " + name)
        parts = Path(name).parts
        if any(part in {".git", ".env", ".venv", "__pycache__", "dist", "build"} for part in parts):
            raise ValueError("Unshippable source path: " + name)
        content = p.read_bytes()
        if SECRET.search(content.decode("utf-8", errors="replace")):
            raise ValueError("Credential material in source: " + name)
        out[name] = {"sha256": digest(content), "bytes": len(content),
                     "executable": bool(p.stat().st_mode & 0o111)}
    return out


def generate(root):
    config = json.loads((root / "sdk-maintenance.json").read_text())
    if config["audience"] not in {"external-agent-sdk", "internal-sdk"}:
        raise ValueError("Unknown SDK audience")
    spec = json.loads((root / "api_swagger.json").read_text())
    ops = validate_spec(spec, config)
    files = source_files(root)
    if "UPDATING.md" not in files or not (root / "UPDATING.md").read_text().strip():
        raise ValueError("A non-empty migration guide UPDATING.md is required")
    if config["audience"] == "external-agent-sdk":
        surface = json.loads((root / "optiply" / "external_surface.json").read_text())
        if surface != {"format_version": 1, "spec_sha256": digest(encoded(spec)),
                       "operations": sorted(ops)}:
            raise ValueError("Spec differs from reviewed external surface")
        allowed_ids = {op["operationId"] for op in ops.values()}
        for name in files:
            if name.startswith("for-atlas/"):
                raise ValueError("Internal evidence in external artifact")
            text = (root / name).read_text()
            if TOKEN.findall(text) and set(TOKEN.findall(text)) - allowed_ids:
                raise ValueError("Out-of-surface operation reference in " + name)
    project = (root / "pyproject.toml").read_text()
    version = re.search(r'^version\s*=\s*"([^"\n]+)"', project, re.M)
    if not version:
        raise ValueError("Missing SDK version")
    return {"format_version": 1, "audience": config["audience"],
            "sdk_version": version.group(1), "owner": "Atlas",
            "customer_safe": False, "consumer_acknowledgement_required": False,
            "api_baseline": config["api_baseline"],
            "compatibility": config["compatibility"],
            "rollback_revision": config["rollback_revision"],
            "migration_guide": "UPDATING.md",
            "spec_sha256": digest(encoded(spec)),
            "raw_rest_operation_count": len(ops),
            "unique_operation_count": len({op["operationId"] for op in ops.values()}),
            "operations": {key: {"operation_id": op["operationId"],
                                  "contract_sha256": digest(encoded(op))}
                           for key, op in sorted(ops.items())},
            "files": files, "source_tree_sha256": digest(encoded(files))}


def verify_external_baseline(root, baseline):
    """Compare the whole spec to independently reviewed evidence, not a shipped claim.

    Atlas must select approved external-only evidence outside the candidate checkout.
    Matching evidence proves spec identity only, not deployment or content approval.
    """
    if baseline.resolve().is_relative_to(root.resolve()):
        raise ValueError("Reviewed external baseline must be outside the candidate checkout")
    config = json.loads((root / "sdk-maintenance.json").read_text())
    if config["audience"] != "external-agent-sdk":
        raise ValueError("External baseline check requires the external SDK")
    reviewed = json.loads(baseline.read_text())
    candidate = json.loads((root / "api_swagger.json").read_text())
    if reviewed != candidate:
        raise ValueError("External spec differs from independently reviewed baseline")
    return digest(encoded(reviewed))


def verify(root):
    actual = json.loads((root / MANIFEST).read_text())
    expected = generate(root)
    if actual != expected:
        raise ValueError("Update manifest does not match the complete source tree")
    return actual


def delta(before, after):
    if before["audience"] != after["audience"]:
        raise ValueError("Cannot switch SDK audience during an update")
    old, new = before["operations"], after["operations"]
    return {"added": sorted(new.keys() - old.keys()),
            "removed": sorted(old.keys() - new.keys()),
            "changed": sorted(k for k in old.keys() & new.keys() if old[k] != new[k]),
            "schema_changed": before["spec_sha256"] != after["spec_sha256"],
            "sdk_files_changed": before["source_tree_sha256"] != after["source_tree_sha256"]}


def archive(root, target, manifest):
    if verify(root) != manifest:
        raise ValueError("Manifest argument does not match the verified source tree")
    if target.is_symlink() or target.resolve().is_relative_to(root.resolve()):
        raise ValueError("Write snapshot outside the source checkout to a regular file")
    fd, name = tempfile.mkstemp(prefix="." + target.name + ".", dir=target.parent)
    os.close(fd)
    temporary = Path(name)
    try:
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as out:
            for name in sorted([*manifest["files"], MANIFEST]):
                info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                executable = name != MANIFEST and manifest["files"][name]["executable"]
                info.external_attr = (0o100755 if executable else 0o100644) << 16
                data = encoded(manifest) if name == MANIFEST else (root / name).read_bytes()
                if name != MANIFEST and digest(data) != manifest["files"][name]["sha256"]:
                    raise ValueError("Source changed during snapshot generation")
                out.writestr(info, data)
        if source_files(root) != manifest["files"]:
            raise ValueError("Source changed during snapshot generation")
        result = digest(temporary.read_bytes())
        temporary.replace(target)
        return result
    finally:
        temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--write", action="store_true", help="Generate candidate manifest; no approval implied")
    group.add_argument("--check", action="store_true", help="Verify manifest; default")
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--reviewed-external-spec", type=Path,
                        help="Independent approved external spec; full identity check, not release approval")
    parser.add_argument("--previous", type=Path, help="Optional previous manifest for a delta")
    args = parser.parse_args()
    root = args.root.resolve()
    try:
        if args.write:
            (root / MANIFEST).write_bytes(encoded(generate(root)))
        manifest = verify(root)
        reviewed_hash = (verify_external_baseline(root, args.reviewed_external_spec)
                         if args.reviewed_external_spec else None)
        result = {"ok": True, "verification_scope": "candidate-integrity-only",
                  "sdk_publication_ready": False,
                  "reviewed_external_spec_sha256": reviewed_hash,
                  "audience": manifest["audience"],
                  "version": manifest["sdk_version"],
                  "source_tree_sha256": manifest["source_tree_sha256"],
                  "files": len(manifest["files"]),
                  "operations": manifest["unique_operation_count"]}
        if args.previous:
            result["delta"] = delta(json.loads(args.previous.read_text()), manifest)
        if args.archive:
            result["archive_sha256"] = archive(root, args.archive, manifest)
        print(json.dumps(result, sort_keys=True))
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as exc:
        parser.exit(1, "SDK update verification failed: " + str(exc) + "\n")


if __name__ == "__main__":
    main()
