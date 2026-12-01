"""Project-local development handoffs. Codex edits; this tool checks evidence.

This is a local workflow record, not an authentication or sandbox boundary.
It runs only planned Python unittest files, never shell strings or model APIs.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
VERSION = 1
NEXT = {
    "plan": "Write plan.md, then record plan.",
    "implementation": "Codex implements the allowed files and writes change.md; record candidate.",
    "verification": "Run verify on the current candidate.",
    "repair": "Codex diagnoses the failed step; record repair before editing, then implement and verify.",
    "review": "Request a separate read-only reviewer for this candidate; record review.json and review.md.",
    "documentation": "Write docs-update.md from the passed checks and review, then document.",
    "awaiting_user": "Report implemented/verified/unverified items and wait for the user's final adoption.",
    "blocked": "Stop: repair limit exhausted; report evidence and await an explicit decision.",
}


class ContractError(ValueError):
    pass


def digest(value):
    return hashlib.sha256(value).hexdigest()


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def relative_file(root, name, *, exists=True):
    if not isinstance(name, str) or not name or Path(name).is_absolute():
        raise ContractError("A project-relative file path is required.")
    candidate = root / name
    # Reject symlinks/junctions as well as lexical traversal; no secret/runtime reads.
    if ".." in Path(name).parts or any(part.startswith(".env") for part in Path(name).parts):
        raise ContractError("Traversal or secret paths are not allowed.")
    current = root
    for part in Path(name).parts:
        current = current / part
        if current.is_symlink() or (hasattr(current, "is_junction") and current.is_junction()):
            raise ContractError("Linked paths are not allowed.")
    resolved = candidate.resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise ContractError("Path leaves the project.")
    parts = resolved.relative_to(root.resolve()).parts
    if any(p in {".git", ".venv", "node_modules", "chatgpt-auth", "storyboards", "harness-runs"} for p in parts):
        raise ContractError("Protected runtime or configuration path.")
    if exists and not resolved.is_file():
        raise ContractError("Required file is missing.")
    return resolved


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as error:
        raise ContractError("Invalid or missing JSON input.") from error


def text_receipt(folder, name):
    path = relative_file(folder, name)
    data = path.read_bytes()
    if not data.decode("utf-8-sig").strip():
        raise ContractError("The handoff document is empty.")
    return {"file": name, "sha256": digest(data)}


def manifest(root, files):
    return {name: digest(relative_file(root, name).read_bytes()) for name in sorted(files)}


def current_candidate(root, state):
    if manifest(root, state["spec"]["files"]) != state["candidate"]["files"]:
        raise ContractError("Candidate changed: diagnose and invalidate before another step.")


def verified_evidence(root, folder, state):
    current_candidate(root, state)
    last = state["verifications"][-1]
    if not last["passed"] or last["candidate_id"] != state["candidate"]["id"]:
        raise ContractError("Passing checks for this candidate are required.")
    for receipt in last["checks"]:
        if digest(relative_file(folder, receipt["log"]).read_bytes()) != receipt["sha256"]:
            raise ContractError("Verification evidence changed.")


@contextmanager
def exclusive(folder):
    lock = folder / ".dev-harness.lock"
    try:
        descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as error:
        raise ContractError("This run is already being updated; do not remove its lock blindly.") from error
    try:
        os.close(descriptor)
        yield
    finally:
        lock.unlink()


def save(folder, state, event):
    state["revision"] += 1
    state["history"].append({"revision": state["revision"], "event": event,
                             "phase": state["phase"], "repairs": state["repairs"],
                             "at": datetime.now(timezone.utc).isoformat()})
    temporary = folder / ".dev-harness-state.tmp"
    with temporary.open("x", encoding="utf-8") as stream:
        json.dump(state, stream, ensure_ascii=False, indent=2)
    os.replace(temporary, folder / "dev-state.json")


def repair_limit(state):
    limit = state.get("repair_limit", 2)
    if type(limit) is not int or limit < 2:
        raise ContractError("Invalid recorded repair limit.")
    return limit


def grant_repairs(root, folder, state, approval_name, approval_sha256):
    """Record explicit user authorization; not an authentication/OS permission grant."""
    if state["phase"] != "blocked" or not isinstance(approval_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", approval_sha256):
        raise ContractError("A blocked run and exact approval SHA256 are required.")
    approval_path = relative_file(root, approval_name)
    if not approval_path.is_relative_to(folder.resolve()):
        raise ContractError("Approval must belong to the exact run folder.")
    raw = approval_path.read_bytes()
    if len(raw) > 32_000 or digest(raw) != approval_sha256:
        raise ContractError("Approval bytes differ from the supplied SHA256.")
    def unique(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise ContractError("Duplicate approval fields are forbidden.")
            value[key] = item
        return value
    try:
        approval = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)
    except (ValueError, UnicodeError) as error:
        raise ContractError("Invalid approval JSON.") from error
    if not isinstance(approval, dict):
        raise ContractError("Approval must be an object.")
    fields = ("schema_version", "previous_repairs", "additional_repairs", "new_total_repair_limit",
              "remaining_before_resume", "first_authorized_repair_reserved")
    if any(type(approval.get(key)) is not int for key in fields):
        raise ContractError("Approval counts must be integers, not booleans.")
    identifier = approval.get("approval_id")
    if (not isinstance(identifier, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,120}", identifier) or
            any(item["approval_id"] == identifier or item["sha256"] == approval_sha256 for item in state.get("repair_grants", []))):
        raise ContractError("Approval ID is invalid or already consumed.")
    if (approval["schema_version"] != VERSION or approval.get("approver") != "user" or
            not isinstance(approval.get("raw_request"), str) or not approval["raw_request"].strip() or
            approval.get("run") != folder.resolve().relative_to(root.resolve()).as_posix() or
            approval.get("previous_candidate_id") != state.get("candidate", {}).get("id") or
            approval["previous_repairs"] != state["repairs"] or state["repairs"] != repair_limit(state) or
            approval["additional_repairs"] <= 0 or
            approval["new_total_repair_limit"] != repair_limit(state) + approval["additional_repairs"] or
            approval["remaining_before_resume"] != approval["additional_repairs"] or
            approval["first_authorized_repair_reserved"] != state["repairs"] + 1):
        raise ContractError("Approval run, candidate, existing count and additional budget must match.")
    # This tool can repair its own recording implementation only under the explicitly
    # approved blocked-candidate grant. Other product edits must follow repair recording.
    current = manifest(root, state["spec"]["files"])
    changed = [name for name in current if current[name] != state["candidate"]["files"][name]]
    if any(name != "scripts/dev_harness.py" for name in changed):
        raise ContractError("Record the grant and repair before changing product files.")
    receipt = {"approval_id": identifier, "file": approval_name, "sha256": approval_sha256,
               "previous_repairs": state["repairs"], "previous_limit": repair_limit(state),
               "additional_repairs": approval["additional_repairs"], "new_limit": approval["new_total_repair_limit"],
               "previous_candidate": state["candidate"], "bootstrap_changes": {name: current[name] for name in changed}}
    state["repair_grants"] = state.get("repair_grants", []) + [receipt]
    state["repair_limit"] = approval["new_total_repair_limit"]
    state["phase"] = "repair"
    save(folder, state, "grant")
    return state


def initialize(root, folder, spec):
    if (folder / "dev-state.json").exists():
        raise ContractError("Run already exists: continue it instead of resetting the repair count.")
    if spec.get("schema_version") != VERSION or not spec.get("request", "").strip() or not spec.get("writer", "").strip():
        raise ContractError("spec requires schema_version, request and writer.")
    files = spec.get("files")
    checks = spec.get("checks")
    if not isinstance(files, list) or not files or len(files) != len(set(files)):
        raise ContractError("A nonempty unique file scope is required.")
    for name in files:
        relative_file(root, name, exists=False)
    if not isinstance(checks, list) or not checks:
        raise ContractError("At least one planned unittest check is required.")
    ids = set()
    for check in checks:
        if not isinstance(check, dict) or not re.fullmatch(r"[A-Za-z0-9_-]+", check.get("id", "")) or check["id"] in ids:
            raise ContractError("Each check requires a unique safe id.")
        ids.add(check["id"])
        name = check.get("test_file", "")
        path = relative_file(root, name, exists=False)
        if name not in files or not re.fullmatch(r"test_[A-Za-z0-9_]+\.py", path.name):
            raise ContractError("Checks must name scoped test_*.py files, not arbitrary commands.")
    repairs = 0
    parent = spec.get("parent_run")
    if parent is not None:
        parent_file = relative_file(root, parent + "/dev-state.json") if isinstance(parent, str) else None
        if parent_file is None or parent_file.parent == folder.resolve():
            raise ContractError("A different existing parent run is required.")
        previous = read_json(parent_file)
        repairs = previous.get("repairs")
        if (previous.get("root") != str(root.resolve()) or previous.get("schema_version") != VERSION or
                type(repairs) is not int or not 0 <= repairs <= 2 or
                type(spec.get("inherited_repairs")) is not int or spec["inherited_repairs"] != repairs):
            raise ContractError("Parent repair count and project must match the inherited count.")
        if repairs >= 2:
            raise ContractError("Parent repair budget is exhausted.")
    elif "inherited_repairs" in spec:
        raise ContractError("Inherited repairs require a bound parent run.")
    state = {"schema_version": VERSION, "root": str(root.resolve()), "spec": spec,
             "phase": "plan", "repairs": repairs, "revision": 0, "history": [], "verifications": []}
    save(folder, state, "init")
    return state


def verify(root, folder, state):
    current_candidate(root, state)
    receipts = []
    for check in state["spec"]["checks"]:
        path = relative_file(root, check["test_file"])
        command = [sys.executable, "-B", "-X", "utf8", "-W", "error::ResourceWarning",
                   "-m", "unittest", "discover", "-s", str(path.parent), "-p", path.name, "-v"]
        log_name = f"verify-{state['revision'] + 1}-{check['id']}.log"
        try:
            result = subprocess.run(command, cwd=root, text=True, encoding="utf-8", errors="replace",
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120, check=False)
            output, code = result.stdout, result.returncode
        except (OSError, subprocess.TimeoutExpired) as error:
            output, code = f"Check execution failed: {type(error).__name__}\n", -1
        log = folder / log_name
        with log.open("x", encoding="utf-8") as stream:
            stream.write(output)
        found = re.search(r"^Ran ([1-9][0-9]*) tests? in ", output, re.MULTILINE)
        count = int(found.group(1)) if found else 0
        receipts.append({"id": check["id"], "command": command, "exit_code": code,
                         "tests": count, "passed": code == 0 and count > 0,
                         "log": log_name, "sha256": digest(log.read_bytes())})
        if not receipts[-1]["passed"]:
            break
    # Source changes during tests invalidate even an otherwise green result.
    unchanged = manifest(root, state["spec"]["files"]) == state["candidate"]["files"]
    passed = unchanged and len(receipts) == len(state["spec"]["checks"]) and all(r["passed"] for r in receipts)
    state["verifications"].append({"candidate_id": state["candidate"]["id"], "checks": receipts,
                                    "candidate_unchanged": unchanged, "passed": passed})
    state["phase"] = "review" if passed else ("repair" if state["repairs"] < repair_limit(state) else "blocked")


def transition(root, folder, state, action, reason=None):
    phase = state["phase"]
    expected = {"plan": "plan", "candidate": "implementation", "verify": "verification",
                "repair": "repair", "review": "review", "document": "documentation"}
    if action == "invalidate":
        if phase not in {"verification", "review", "documentation", "awaiting_user"} or not reason:
            raise ContractError("Only an existing candidate can be invalidated, with a reason.")
        state["invalidations"] = state.get("invalidations", []) + [reason]
        state["phase"] = "repair" if state["repairs"] < repair_limit(state) else "blocked"
    else:
        if expected.get(action) != phase:
            raise ContractError(f"Cannot {action} during {phase}.")
        if action == "plan":
            state["plan"] = text_receipt(folder, "plan.md")
            state["phase"] = "implementation"
        elif action == "candidate":
            files = manifest(root, state["spec"]["files"])
            state["change"] = text_receipt(folder, "change.md")
            state["candidate"] = {"files": files, "id": digest(encoded(files))}
            state["phase"] = "verification"
        elif action == "verify":
            verify(root, folder, state)
        elif action == "repair":
            if not reason or state["repairs"] >= repair_limit(state):
                raise ContractError("Repair requires a changed hypothesis and remaining allowance.")
            state["repairs"] += 1
            state["repair_reasons"] = state.get("repair_reasons", []) + [reason]
            state["phase"] = "implementation"
        elif action == "review":
            verified_evidence(root, folder, state)
            review = read_json(folder / "review.json")
            if (review.get("schema_version") != VERSION or review.get("candidate_id") != state["candidate"]["id"]
                    or not review.get("reviewer") or review["reviewer"] == state["spec"]["writer"]
                    or review.get("verdict") not in {"pass", "fail"}):
                raise ContractError("A separate reviewer must report pass/fail for this exact candidate.")
            state["review"] = {**text_receipt(folder, "review.json"), "report": text_receipt(folder, "review.md")}
            state["phase"] = "documentation" if review["verdict"] == "pass" else ("repair" if state["repairs"] < repair_limit(state) else "blocked")
        elif action == "document":
            verified_evidence(root, folder, state)
            if (text_receipt(folder, "review.json") != {k: state["review"][k] for k in ("file", "sha256")}
                    or text_receipt(folder, "review.md") != state["review"]["report"]):
                raise ContractError("Review evidence changed.")
            state["documentation"] = text_receipt(folder, "docs-update.md")
            state["phase"] = "awaiting_user"
    save(folder, state, action)
    return state


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["init", "plan", "candidate", "verify", "repair", "grant", "invalidate", "review", "document", "status"])
    parser.add_argument("--run", required=True, help="Existing project-relative folder under workspace/.")
    parser.add_argument("--reason")
    parser.add_argument("--approval", help="Exact project-relative approval file in this run.")
    parser.add_argument("--approval-sha256", help="Reviewed approval bytes SHA256; a local record, not authentication.")
    args = parser.parse_args(argv)
    try:
        folder = relative_file(ROOT, args.run, exists=False)
        if not folder.is_dir() or not folder.is_relative_to(ROOT / "workspace"):
            raise ContractError("Use an existing task-owned folder below project workspace/.")
        if args.action == "status":
            state = read_json(folder / "dev-state.json")
        else:
            with exclusive(folder):
                if args.action == "init":
                    state = initialize(ROOT, folder, read_json(folder / "dev-spec.json"))
                else:
                    state = read_json(folder / "dev-state.json")
                    if state.get("schema_version") != VERSION or state.get("root") != str(ROOT.resolve()):
                        raise ContractError("Run schema or project identity mismatch.")
                    state = (grant_repairs(ROOT, folder, state, args.approval, args.approval_sha256)
                             if args.action == "grant" else transition(ROOT, folder, state, args.action, args.reason))
        fresh = "candidate" not in state or manifest(ROOT, state["spec"]["files"]) == state["candidate"]["files"]
        print(json.dumps({"phase": state["phase"], "repairs": state["repairs"], "repair_limit": repair_limit(state), "revision": state["revision"],
                          "candidate_id": state.get("candidate", {}).get("id"), "candidate_current": fresh,
                          "next_action": NEXT[state["phase"]] if fresh else "Candidate changed; diagnose and invalidate before continuing."}, ensure_ascii=False))
        return 1 if state["phase"] in {"repair", "blocked"} and args.action in {"verify", "review"} else 0
    except (ContractError, OSError, KeyError, TypeError, UnicodeError) as error:
        print(json.dumps({"error": str(error) if isinstance(error, ContractError) else type(error).__name__}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
