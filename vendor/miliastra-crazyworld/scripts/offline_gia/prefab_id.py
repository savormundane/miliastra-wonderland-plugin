"""Native model IDs shared by scene construction and the offline GIA encoders."""
from typing import TypeGuard

HOST_PREFAB_ID = 10005018


def is_prefab_id(value: object) -> TypeGuard[int]:
    # bool is an int subclass and int(1.5) silently truncates to 1.
    return type(value) is int and 1 <= value <= 0xFFFFFFFF


def parse_prefab_id(value: object) -> int:
    """Validate the wire range without requiring a local model catalog."""
    if isinstance(value, str) and value.strip().isdecimal():
        value = int(value)
    if not is_prefab_id(value):
        raise ValueError(f"Expected prefab_id in 1..4294967295, got {value!r}")
    return value
