"""Vietnamese accent removal and abbreviation generation for search columns."""

import re
import unicodedata


# ******************************************************************
# Purpose: Normalize text for accent-insensitive search: lowercase, collapse
#          whitespace, map đ/Đ to d and strip Unicode combining marks (NFD).
# Inputs: text: Raw text to normalize; None is treated as an empty string.
# Returns: Lowercase, diacritic-free text with single spaces.
# Author: Sirinne
# last modified:
# ******************************************************************
def normalize_vi(text: str) -> str:
    if not text:
        return ""
    value = str(text).strip().lower().replace("đ", "d")
    decomposed = unicodedata.normalize("NFD", value)
    stripped = "".join(
        char for char in decomposed if unicodedata.category(char) != "Mn"
    )
    return re.sub(r"\s+", " ", stripped).strip()


# ******************************************************************
# Purpose: Build a compact abbreviation from normalized text by concatenating
#          the first character of every alphanumeric token.
# Inputs: text: Raw text whose initials are wanted.
# Returns: Lowercase initials joined together, e.g. "Kỹ Thuật Lập Trình" -> "ktlt".
# Author: Sirinne
# last modified:
# ******************************************************************
def make_abbr(text: str) -> str:
    normalized = normalize_vi(text)
    return "".join(
        token[0] for token in re.split(r"[^a-z0-9]+", normalized) if token
    )
