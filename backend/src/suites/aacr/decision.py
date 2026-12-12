"""Versioned response grammar for the inherited AACR yes/no prompt."""
import re

VERSION = 'aacr_original_yes_no_v2'
MAX_INVALID = 3


def parse(answer):
    if not isinstance(answer, str):
        return None
    match = re.fullmatch(r'(yes|no)[.!。！]?', answer.strip(), re.IGNORECASE | re.ASCII)
    return match[1].lower() if match else None
