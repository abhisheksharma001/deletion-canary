"""Shared canary definitions and byte patterns. Pure standard library.

Three canaries:
  DEL  - inserted, then deleted through the tool's documented call
  KEEP - inserted, never deleted. Must always be found (proves the scanner works)
  NONE - never inserted. Must never be found (proves there are no false positives)

Vectors are "sign vectors": every number is +0.125 or -0.125 (64 numbers, a hash picks the signs).
Why: the length of such a vector is exactly 1.0, and 0.125 is exact in float32 and float64. So a
database that normalises vectors (cosine distance) or converts float64 to float32 stores the SAME bytes
we can predict. A random vector could change in the last bit and make the scan miss it.
"""
import base64
import hashlib
import json
import struct

DEL = "ZQX-4471-CANARY-DEL"
KEEP = "ZQX-4471-CANARY-KEEP"
NONE = "ZQX-4471-CANARY-NONE"
DIM = 64


def sign_vector(seed: str, dim: int = DIM):
    bits = int.from_bytes(hashlib.sha256(seed.encode()).digest(), "big")
    return [0.125 if (bits >> i) & 1 else -0.125 for i in range(dim)]


def b64_variants(raw: bytes):
    """Base64 of `raw` as it would appear at each of the 3 possible alignments inside a bigger base64 stream.
    Only the characters that do not depend on neighbouring bytes are kept."""
    out = {}
    for k in range(3):
        enc = base64.b64encode(b"\x00" * k + raw).decode()
        n = k + len(raw)
        start = {0: 0, 1: 2, 2: 3}[k]
        tail_drop = 3 if n % 3 == 1 else 2 if n % 3 == 2 else 0
        out[f"b64_align{k}"] = enc[start: len(enc) - tail_drop].encode()
    return out


def text_patterns(s: str):
    p = {
        "utf8": s.encode("utf-8"),
        "utf16le": s.encode("utf-16-le"),
        "utf16be": s.encode("utf-16-be"),
    }
    p.update(b64_variants(s.encode("utf-8")))
    return p


def _cbor_float(x):
    try:
        if struct.unpack(">e", struct.pack(">e", x))[0] == x:
            return b"\xf9" + struct.pack(">e", x)
    except OverflowError:
        pass
    if struct.unpack(">f", struct.pack(">f", x))[0] == x:
        return b"\xfa" + struct.pack(">f", x)
    return b"\xfb" + struct.pack(">d", x)


def vector_patterns(v):
    d = len(v)
    out = {}
    for name, vals in (("full", v), ("half", v[: d // 2])):
        n = len(vals)
        out[f"f32le_{name}"] = struct.pack(f"<{n}f", *vals)
        out[f"f64le_{name}"] = struct.pack(f"<{n}d", *vals)
        out[f"f64be_{name}"] = struct.pack(f">{n}d", *vals)
        # pickle writes each float as opcode 'G' + 8 bytes big-endian
        out[f"f64pickle_{name}"] = b"".join(b"G" + struct.pack(">d", x) for x in vals)
        # CBOR (used by the Qdrant write-ahead log): each float in its shortest exact form: half 0xf9, single 0xfa, double 0xfb
        out[f"cbor_{name}"] = b"".join(_cbor_float(x) for x in vals)
    out["json_text"] = json.dumps(v[:32])[1:-1].encode()
    out["json_text_compact"] = json.dumps(v[:32], separators=(",", ":"))[1:-1].encode()
    return out
