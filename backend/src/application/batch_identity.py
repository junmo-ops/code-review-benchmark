"""Stable fingerprint of the planned case identities, independent of execution order."""
import hashlib
import json


def case_set_digest(ids):
    if not ids or not all(isinstance(key, str) and key for key in ids):
        return None
    encoded = json.dumps(sorted(ids), ensure_ascii=False, separators=(',', ':')).encode()
    return hashlib.sha256(encoded).hexdigest()
