"""Email and phone normalization helpers."""

import phonenumbers


def normalize_email(raw: str) -> str:
    """Trim surrounding whitespace and lowercase."""
    return (raw or "").strip().lower()


def normalize_phone(raw: str) -> str:
    """Validate a mainland-China phone number and return its E.164 form.

    Raises ValueError for unparseable, invalid, or extension-bearing numbers.
    """
    if not raw or not raw.strip():
        raise ValueError("phone number is required")
    try:
        parsed = phonenumbers.parse(raw, "CN")
    except phonenumbers.NumberParseException as exc:
        raise ValueError("invalid phone number") from exc
    if parsed.extension:
        raise ValueError("phone extensions are not supported")
    if not phonenumbers.is_valid_number(parsed):
        raise ValueError("invalid phone number")
    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
