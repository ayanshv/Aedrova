import hmac

TOKENS = {"alice-token": "alice", "bob-token": "bob"}


def user_for(header):
    """Bearer token to user name, or None."""
    if not header or not header.startswith("Bearer "):
        return None
    token = header.removeprefix("Bearer ")
    for known, user in TOKENS.items():
        if hmac.compare_digest(known, token):
            return user
    return None
