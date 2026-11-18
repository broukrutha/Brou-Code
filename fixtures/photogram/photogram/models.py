"""Domain objects."""
from dataclasses import dataclass, field


@dataclass
class User:
    id: int
    username: str
    bio: str = ""
    private: bool = False


@dataclass
class Post:
    id: int
    author_id: int
    caption: str
    created_at: int
    image: str = ""
    archived: bool = False


@dataclass
class Comment:
    id: int
    post_id: int
    author_id: int
    text: str
    created_at: int


@dataclass
class Message:
    id: int
    sender_id: int
    recipient_id: int
    text: str
    created_at: int
    read: bool = False


@dataclass
class Store:
    """In-memory database. Every service function takes the store as its first argument."""
    users: dict = field(default_factory=dict)
    posts: dict = field(default_factory=dict)
    comments: dict = field(default_factory=dict)
    messages: dict = field(default_factory=dict)
    follows: set = field(default_factory=set)        # (follower_id, followee_id)
    requests: set = field(default_factory=set)       # pending (follower_id, followee_id) for private accounts
    likes: set = field(default_factory=set)          # (user_id, post_id)
    blocks: set = field(default_factory=set)         # (blocker_id, blocked_id)
    next_id: int = 1
    clock: int = 0

    def new_id(self):
        value = self.next_id
        self.next_id += 1
        return value

    def tick(self):
        """Monotonic fake time in seconds, so tests are deterministic."""
        self.clock += 1
        return self.clock
