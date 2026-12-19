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


def allocate(excluded):
    """Freeze one permutation avoiding all prior streams, including unused final deals."""
    prior = set(excluded)
    while True:
        allocation = dict(offset=secrets.randbits(48), stride=secrets.randbits(48) | 1,
                          mix=secrets.randbits(48) | 1, excluded=len(prior), capacity=CAPACITY)
        if not _overlaps(allocation, prior):
            return allocation
