"""Direct messages."""
from .accounts import get_user, is_blocked
from .models import Message

MAX_MESSAGE = 1000


def send(store, sender_id, recipient_id, text):
    if sender_id == recipient_id:
        raise ValueError("cannot message yourself")
    get_user(store, recipient_id)
    if is_blocked(store, sender_id, recipient_id):
        raise PermissionError("blocked")
    text = text.strip()
    if not text or len(text) > MAX_MESSAGE:
        raise ValueError("message must be 1-1000 characters")
    msg = Message(store.new_id(), sender_id, recipient_id, text, store.tick())
    store.messages[msg.id] = msg
    return msg


def conversation(store, a, b):
    """All messages between a and b, oldest first."""
    msgs = [m for m in store.messages.values() if {m.sender_id, m.recipient_id} == {a, b}]
    return sorted(msgs, key=lambda m: (m.created_at, m.id))


def inbox(store, user_id):
    """One entry per conversation partner, most recent conversation first: (partner_id, last_message, unread)."""
    latest, unread = {}, {}
    for m in store.messages.values():
        if user_id not in (m.sender_id, m.recipient_id):
            continue
        partner = m.recipient_id if m.sender_id == user_id else m.sender_id
        if partner not in latest or (m.created_at, m.id) > (latest[partner].created_at, latest[partner].id):
            latest[partner] = m
        if m.recipient_id == user_id and not m.read:
            unread[partner] = unread.get(partner, 0) + 1
    order = sorted(latest, key=lambda p: (latest[p].created_at, latest[p].id), reverse=True)
    return [(p, latest[p], unread.get(p, 0)) for p in order]


def unread_count(store, user_id):
    return sum(1 for m in store.messages.values() if m.recipient_id == user_id and not m.read)


def mark_read(store, user_id, partner_id):
    """Mark every message from partner to user as read; returns how many changed."""
    changed = 0
    for m in store.messages.values():
        if m.recipient_id == user_id and m.sender_id == partner_id and not m.read:
            m.read = True
            changed += 1
    return changed
