"""Persist audition ordering and move removed samples to a local trash folder."""

from pathlib import Path
import re
import uuid


def ordered_records(root, bridge, library):
    records = library.sample_records(root, bridge)
    path = root / "record-order.json"
    order = bridge.read_json(path) if path.exists() else []
    if not isinstance(order, list) or any(not isinstance(item, str) for item in order):
        raise bridge.BridgeError("Invalid saved sample order.")
    ranks = {value: index for index, value in enumerate(order)}
    return sorted(records, key=lambda record: (
        record["fingerprint"] in ranks, ranks.get(record["fingerprint"], 0)
    ))


def manage(root, payload, action, bridge, library):
    expected = {"fingerprint", "direction"} if action == "move" else {"fingerprint"}
    if not isinstance(payload, dict) or set(payload) != expected:
        raise bridge.BridgeError("Invalid record action.")
    fingerprint = payload["fingerprint"]
    if not isinstance(fingerprint, str) or not re.fullmatch("[a-f0-9]{64}", fingerprint):
        raise bridge.BridgeError("Invalid sample ID.")
    records = ordered_records(root, bridge, library)
    index = next((i for i, record in enumerate(records) if record["fingerprint"] == fingerprint), None)
    if index is None:
        raise bridge.BridgeError("Sample not found. Refresh the record list.")
    if action == "move":
        if payload["direction"] not in ("up", "down"):
            raise bridge.BridgeError("Choose up or down.")
        indices = [i for i, record in enumerate(records) if record["provider"] == records[index]["provider"]]
        position = indices.index(index)
        neighbor = position + (-1 if payload["direction"] == "up" else 1)
        if 0 <= neighbor < len(indices):
            other = indices[neighbor]
            records[index], records[other] = records[other], records[index]
    elif action == "delete":
        root = Path(root).resolve()
        folder = root / fingerprint
        trash = root / ".trash"
        # Resolve both sides before any directory move, including on Windows.
        if folder.resolve().parent != root or folder.is_symlink() or trash.resolve().parent != root:
            raise bridge.BridgeError("Sample paths must stay inside the sample library.")
        if (folder / "generating.lock").exists():
            raise bridge.BridgeError("This sample is generating. Wait before removing it.")
        trash.mkdir(exist_ok=True)
        target = trash / f"{fingerprint}-{uuid.uuid4().hex}"
        if target.resolve().parent != trash.resolve():
            raise bridge.BridgeError("Invalid sample trash path.")
        folder.rename(target)
        records.pop(index)
    else:
        raise bridge.BridgeError("Unsupported record action.")
    bridge.atomic_json(root / "record-order.json", [record["fingerprint"] for record in records])
    return {"saved": True, "samples": records, "networkRequestsMade": 0}
