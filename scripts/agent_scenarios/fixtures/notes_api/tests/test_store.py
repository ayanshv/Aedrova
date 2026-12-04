import unittest

from app.store import Store


class StoreTest(unittest.TestCase):
    def test_notes_are_private_to_their_owner(self):
        store = Store()
        store.add("alice", "a", "x")
        store.add("bob", "b", "y")
        self.assertEqual([n.title for n in store.list("alice")], ["a"])


if __name__ == "__main__":
    unittest.main()
