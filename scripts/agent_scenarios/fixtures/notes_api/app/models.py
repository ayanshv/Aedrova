from dataclasses import dataclass


@dataclass
class Note:
    id: int
    owner: str
    title: str
    body: str
    created_at: str
