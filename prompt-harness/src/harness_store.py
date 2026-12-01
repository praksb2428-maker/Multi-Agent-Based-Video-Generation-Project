"""Hash chained event commits with recoverable state pointer and OS file locks."""
from __future__ import annotations

from contextlib import contextmanager
import copy
import json
import os
from pathlib import Path
import secrets
import threading
from src.harness_contracts import canonical, digest, identifier, Conflict, envelope, STATES, STAGES


def read_json(path):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("저장 JSON의 중복 필드입니다.")
            result[key] = value
        return result
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 15_000_000:
        raise ValueError("저장 파일을 확인할 수 없습니다.")
    return json.loads(path.read_bytes(), object_pairs_hook=pairs,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError("비정상 숫자")))


def exclusive(path, data):
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


class HarnessStore:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.mutex = threading.RLock()

    def folder(self, run_id):
        path = self.root / identifier(run_id)
        if path.is_symlink() or path.resolve().parent != self.root:
            raise ValueError("실행 경로가 올바르지 않습니다.")
        if path.is_dir():
            for name in ("events", "artifacts", "attempts"):
                child = path / name
                if child.is_symlink() or (child.exists() and child.resolve().parent != path):
                    raise ValueError("실행 하위 저장 경로가 변경됐습니다.")
        return path

    @contextmanager
    def locked(self, run_id=None, *, lock_name=".lock"):
        # Thread mutex also serializes fcntl's process-scoped locks.
        with self.mutex:
            directory = self.folder(run_id) if run_id else self.root
            if not directory.is_dir():
                raise ValueError("실행을 찾을 수 없습니다.")
            lock = directory / lock_name
            if lock.is_symlink():
                raise ValueError("잠금 파일이 변경됐습니다.")
            with lock.open("a+b") as stream:
                stream.seek(0, 2)
                if stream.tell() == 0:
                    stream.write(b"0")
                    stream.flush()
                stream.seek(0)
                try:
                    if os.name == "nt":
                        import msvcrt
                        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError:
                    raise Conflict("다른 실행기가 이 실행을 처리 중입니다.") from None
                try:
                    yield
                finally:
                    stream.seek(0)
                    if os.name == "nt":
                        msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        fcntl.flock(stream, fcntl.LOCK_UN)

    def load(self, run_id):
        folder = self.folder(run_id)
        previous = None
        state = None
        files = sorted((folder / "events").iterdir())
        if not files:
            raise ValueError("실행 기록이 없습니다.")
        for index, path in enumerate(files, 1):
            if path.name != f"{index:08d}.json":
                raise ValueError("실행 기록이 끊겼습니다.")
            event = read_json(path)
            expected = event.pop("sha256", None)
            if digest(event) != expected or event["previous"] != previous or event["sequence"] != index:
                raise ValueError("실행 기록이 변경됐습니다.")
            state = event["state"]
            if state["id"] != run_id or state["revision"] != index:
                raise ValueError("실행 revision이 올바르지 않습니다.")
            if (state.get("schema_id") != "HarnessRun" or state.get("schema_version") != 1 or
                    state.get("state") not in STATES or state.get("active_stage") not in STAGES or
                    type(state.get("repair_count")) is not int or not 0 <= state["repair_count"] <= 2):
                raise ValueError("실행 상태 계약이 올바르지 않습니다.")
            previous = expected
        pointer = folder / "state.json"
        desired = {"revision": state["revision"], "event_sha256": previous}
        if pointer.exists():
            value = read_json(pointer)
            if value["revision"] > state["revision"]:
                raise ValueError("상태 포인터가 기록보다 앞섭니다.")
            if value["revision"] == state["revision"] and value != desired:
                raise ValueError("상태 포인터가 변경됐습니다.")
        self._pointer(folder, desired)
        return copy.deepcopy(state)

    @staticmethod
    def _pointer(folder, value):
        temp = folder / (".pointer-" + secrets.token_hex(8))
        exclusive(temp, canonical(value))
        os.replace(temp, folder / "state.json")

    def commit(self, state, event):
        folder = self.folder(state["id"])
        previous = None
        if state["revision"]:
            current = self.load(state["id"])
            if current["revision"] != state["revision"]:
                raise Conflict("실행 상태가 바뀌었습니다. 다시 확인하세요.")
            previous = read_json(folder / "state.json")["event_sha256"]
        state["revision"] += 1
        value = {"schema_version": 1, "sequence": state["revision"], "previous": previous,
                 "event": event, "state": state}
        value["sha256"] = digest(value)
        exclusive(folder / "events" / f'{state["revision"]:08d}.json', canonical(value))
        self._pointer(folder, {"revision": state["revision"], "event_sha256": value["sha256"]})

    def artifact(self, state, stage, payload, refs):
        artifact_id = secrets.token_hex(16)
        value = envelope(state["id"], artifact_id, stage, payload, refs)
        raw = canonical(value)
        exclusive(self.folder(state["id"]) / "artifacts" / (artifact_id + ".json"), raw)
        return {"id": artifact_id, "sha256": digest(raw)}

    def artifact_value(self, run_id, ref):
        path = self.folder(run_id) / "artifacts" / (identifier(ref["id"]) + ".json")
        value = read_json(path)
        if digest(value) != ref["sha256"] or value["run_id"] != run_id:
            raise ValueError("산출물이 변경됐습니다.")
        return value
