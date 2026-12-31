import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import collab_store


class TestV08CollabStore(unittest.TestCase):
    def test_share_links_and_rbac(self):
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            self.assertEqual(collab_store.resolve_role(proj, ""), "owner")
            lk = collab_store.create_share_link(proj, role="reviewer", label="Copyeditor")
            self.assertEqual(collab_store.resolve_role(proj, lk["token"]), "reviewer")
            self.assertTrue(collab_store.role_allows("reviewer", "viewer"))
            self.assertTrue(collab_store.role_allows("reviewer", "reviewer"))
            self.assertFalse(collab_store.role_allows("reviewer", "editor"))
            self.assertFalse(collab_store.role_allows("reviewer", "owner"))
            self.assertEqual(collab_store.resolve_role(proj, "bad_token"), "")
            self.assertTrue(collab_store.revoke_share_link(proj, lk["token"]))
            self.assertEqual(collab_store.resolve_role(proj, lk["token"]), "")

    def test_blame_line_attribution(self):
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            old = "line 1\nline 2\nline 3\n"
            b1 = collab_store.update_blame(proj, "main.tex", "", old, author="Pradip", color="#22c55e")
            self.assertEqual(len(b1), 3)
            self.assertEqual(b1[0]["author"], "Pradip")
            new = "line 1\nline 2 edited\nline 3\nline 4\n"
            b2 = collab_store.update_blame(proj, "main.tex", old, new, author="Maya", color="#f59e0b")
            self.assertEqual([x["author"] for x in b2], ["Pradip", "Maya", "Pradip", "Maya"])

    def test_comments_and_resolve(self):
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            c = collab_store.add_comment(proj, "sections/01.tex", 14, "Check unit here.", author="Maya")
            self.assertFalse(c["resolved"])
            items = collab_store.list_comments(proj, "sections/01.tex")
            self.assertEqual(len(items), 1)
            collab_store.set_comment_resolved(proj, c["id"], True)
            self.assertTrue(collab_store.list_comments(proj)[0]["resolved"])

    def test_soft_file_lock_and_unlock(self):
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            r1 = collab_store.toggle_lock(proj, "main.tex", author="Maya")
            self.assertTrue(r1["locked"])
            r2 = collab_store.toggle_lock(proj, "main.tex", author="Pradip")
            self.assertIn("error", r2)
            r3 = collab_store.toggle_lock(proj, "main.tex", author="Pradip", force_unlock=True)
            self.assertFalse(r3["locked"])

    def test_presence_and_sse_broker(self):
        users = collab_store.presence_heartbeat("demo_proj", "c1", "Maya", "#3b82f6", "main.tex")
        self.assertTrue(any(u["id"] == "c1" for u in users))
        q = collab_store.BROKER.subscribe("demo_proj")
        try:
            collab_store.BROKER.publish("demo_proj", "file_saved", {"file": "main.tex"})
            msg = q.get(timeout=1.0)
            self.assertIn("file_saved", msg)
        finally:
            collab_store.BROKER.unsubscribe("demo_proj", q)


if __name__ == "__main__":
    unittest.main()
