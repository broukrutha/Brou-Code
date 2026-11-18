import pytest

from photogram.accounts import block
from photogram.messages import conversation, inbox, mark_read, send, unread_count


def test_send_and_conversation(store, people):
    """Messages between two users form a conversation, oldest first."""
    a, b = people["ana"].id, people["ben"].id
    m1 = send(store, a, b, "hi")
    m2 = send(store, b, a, "hello")
    assert [m.id for m in conversation(store, a, b)] == [m1.id, m2.id]


def test_message_validation(store, people):
    """Messages must be 1-1000 characters after trimming, not to yourself, and not when blocked."""
    a, b = people["ana"].id, people["ben"].id
    with pytest.raises(ValueError):
        send(store, a, b, "   ")
    with pytest.raises(ValueError):
        send(store, a, b, "x" * 1001)
    send(store, a, b, "x" * 1000)
    with pytest.raises(ValueError):
        send(store, a, a, "me")
    block(store, b, a)
    with pytest.raises(PermissionError):
        send(store, a, b, "hey")


def test_message_unknown_recipient(store, people):
    """Messaging a user that does not exist raises KeyError."""
    with pytest.raises(KeyError):
        send(store, people["ana"].id, 999, "hi")


def test_inbox_order_and_unread(store, people):
    """The inbox lists each partner once, most recent first, with your unread count from them."""
    a, b, c = people["ana"].id, people["ben"].id, people["cai"].id
    send(store, b, a, "1")
    send(store, b, a, "2")
    send(store, c, a, "3")
    send(store, a, b, "4")
    rows = inbox(store, a)
    assert [(p, unread) for p, _, unread in rows] == [(b, 2), (c, 1)]
    assert rows[0][1].text == "4"


def test_unread_and_mark_read(store, people):
    """Unread count drops when you read a conversation; mark_read reports how many changed."""
    a, b, c = people["ana"].id, people["ben"].id, people["cai"].id
    send(store, b, a, "1")
    send(store, b, a, "2")
    send(store, c, a, "3")
    assert unread_count(store, a) == 3
    assert mark_read(store, a, b) == 2
    assert unread_count(store, a) == 1
    assert mark_read(store, a, b) == 0
