"""Unicode checks that preserve the original note and its PHI offsets."""
import unicodedata

import regex

# Includes invisible Mn/Lo characters such as variation selectors, combining
# grapheme joiner and Hangul fillers, as well as format/control characters.
UNSAFE_CHARACTERS = regex.compile(r"[\p{Default_Ignorable_Code_Point}\p{Cc}\p{Cs}\p{Cf}]")


def validate_note_characters(value):
    if any(match.group() not in "\t\n\r" for match in UNSAFE_CHARACTERS.finditer(value)):
        raise ValueError("Unsupported control or invisible character")
    return value


def classification_text(value):
    # Classification only: never use this string to locate or replace PHI spans.
    validate_note_characters(value)
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())
