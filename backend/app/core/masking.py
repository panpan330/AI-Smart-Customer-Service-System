"""User-identifier masking for admin surfaces (v1.3).

Never leak full e-mail / phone / password / token / prompt to admin APIs.
Only the masked identifier is exposed; every other sensitive field (password
hash, tokens, prompts, connection strings) is simply not part of any admin
output schema.
"""


def mask_email(email: str | None) -> str | None:
    """Mask an email: keep first char and the domain, hide the local remainder.

    ``a***@example.com`` for ``abc@example.com``; a short local part keeps at
    least one char.
    """
    if not email:
        return None
    local, sep, domain = email.partition("@")
    if not sep:
        # not a valid-looking email: mask all but first char
        if not local:
            return "***"
        return local[0] + "***"
    if not local:
        return "***@" + domain
    return local[0] + "***@" + domain


def mask_phone(phone: str | None) -> str | None:
    """Mask a phone: keep first 3 and last 2, hide the middle.

    ``138****1234`` for ``13812341234``.
    """
    if not phone:
        return None
    digits = "".join(ch for ch in str(phone) if ch.isdigit())
    if len(digits) <= 5:
        return "****"
    return f"{digits[:3]}****{digits[-2:]}"


def mask_user(account: str | None, *, kind: str) -> str | None:
    """Mask one identifier by kind ('email' | 'phone')."""
    if kind == "phone":
        return mask_phone(account)
    return mask_email(account)
