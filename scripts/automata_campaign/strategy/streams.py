"""A collision-free allocation of synthetic deals in java.util.Random's 48-bit space."""
import secrets

CAPACITY = 12_000_000
SPACE = 1 << 48
MASK = SPACE - 1


def _fold(value):
    # Involutive on 48 bits. Mix high bits into the low ones before multiplying.
    return value ^ (value >> 24)


def seed(config, idx):
    """Map an absolute deal index to a seed. Retries must use the same index."""
    if type(idx) is not int or not 0 <= idx < CAPACITY:
        raise ValueError("Deal index outside the campaign allocation")
    allocation = config["streams"]
    raw = (allocation["stride"] * idx + allocation["offset"]) & MASK
    return _fold((_fold(raw) * allocation["mix"]) & MASK)


def _overlaps(allocation, excluded):
    # Both multipliers are odd, so they have inverses modulo 2^48. Testing index
    # preimages avoids materializing millions of deal IDs, even for adaptive banks.
    undo_mix = pow(allocation["mix"], -1, SPACE)
    undo_stride = pow(allocation["stride"], -1, SPACE)
    for prior in excluded:
        raw = _fold((_fold(prior & MASK) * undo_mix) & MASK)
        index = ((raw - allocation["offset"]) * undo_stride) & MASK
        if index < CAPACITY:
            return True
    return False


def _reservation(allocation):
    """Read only the seed reservation, independent of how far the earlier run got."""
    if (not isinstance(allocation, dict) or type(allocation.get("capacity")) is not int
            or allocation["capacity"] != CAPACITY
            or any(type(allocation.get(key)) is not int or not 0 <= allocation[key] < SPACE
                   for key in ("offset", "stride", "mix"))
            or allocation["stride"] % 2 == 0 or allocation["mix"] % 2 == 0):
        raise ValueError("Unsupported previous campaign seed reservation")
    return {"streams": allocation}


def allocate(excluded, previous=()):
    """Exclude individual seeds and full reservations from earlier strategy manifests.

    Keep the explicit exclusions reusable. Stream earlier reservations anew on each
    attempt so each prior campaign costs constant memory even if a collision occurs.
    """
    reservations = tuple(_reservation(allocation) for allocation in previous)
    prior = set(excluded)
    while True:
        allocation = dict(offset=secrets.randbits(48), stride=secrets.randbits(48) | 1,
                          mix=secrets.randbits(48) | 1, excluded=len(prior), capacity=CAPACITY)
        reserved = (seed(config, i) for config in reservations for i in range(CAPACITY))
        if not _overlaps(allocation, prior) and not _overlaps(allocation, reserved):
            return allocation
