import time
from config.settings import MESSAGE_COOLDOWN

_users_cooldown = {}

def check_cooldown(user_id: int):
    now = time.monotonic()
    last = _users_cooldown.get(user_id, 0)
    remaining = MESSAGE_COOLDOWN - (now - last)
    if remaining > 0:
        return False, round(remaining, 1)
    _users_cooldown[user_id] = now
    return True, 0
