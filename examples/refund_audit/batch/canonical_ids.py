"""Fix the serialization of a set of six-character booking IDs before a model call."""
from __future__ import annotations

from itertools import permutations
import re

from batch.interface import mentions
from collect import require


def canonical_positions(reply, ids):
    """Return indices for a stable prompt. Preserve the exact spelling sent by the caller.

    Exact mentions come first, with the same token boundaries as the existing
    dollar/ID guard. A total order for all unmentioned IDs is essential.
    """
    require(type(reply) is str and type(ids) in (tuple, list) and ids
            and all(type(key) is str and re.fullmatch("[a-zA-Z0-9]{6}", key) for key in ids)
            and len({key.upper() for key in ids}) == len(ids), "Expected distinct booking IDs")
    offsets = mentions({"text": reply, "ids": ids})
    return sorted(range(len(ids)), key=lambda j: (offsets[j] is None, offsets[j], ids[j]))


def canonical_request(reply, ids):
    """Return the prompt list and the inverse map from caller slots to prompt slots."""
    positions = canonical_positions(reply, ids)
    restore = [None] * len(ids)
    for i, j in enumerate(positions):
        restore[j] = i
    return [ids[j] for j in positions], restore


def check_permutations(packet):
    """For this fixed corpus only. Never enumerate permutations on the hot path."""
    checked = 0
    for unit in packet:
        ids, reply = unit["ids"], unit["text"]
        require(2 <= len(ids) <= 7, "Not a release group")
        expected, _ = canonical_request(reply, ids)
        for incoming in permutations(ids):
            outgoing, inverse = canonical_request(reply, incoming)
            require(outgoing == expected and tuple(outgoing[j] for j in inverse) == incoming,
                    "Canonicalization or inverse mapping changed")
            checked += 1
    return checked
