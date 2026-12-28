"""Verify the complete release inventory, including files absent from an old list."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("check_repo",Path(__file__).resolve().parents[1]/"scripts/check_repo.py")
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


class Manifest(unittest.TestCase):
    def test_verify_and_refresh_are_separate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root/check.MANIFEST
            a,b = root/"first.py", root/"new file.il"
            a.write_bytes(b"first")
            self.assertTrue(check.check_manifest(root,[a]))
            self.assertFalse(path.exists())
            self.assertEqual(check.check_manifest(root,[a],True),[])
            saved = path.read_bytes()
            a.write_bytes(b"changed")
            b.write_bytes(b"second")
            files = [b,path,a]
            self.assertEqual(check.check_manifest(root,files),[
                [a.name,"Release hash mismatch"],[b.name,"Missing from manifest"]])
            self.assertEqual(saved,path.read_bytes())
            self.assertEqual(check.check_manifest(root,files,True),[])
            content = path.read_bytes()
            self.assertEqual(check.check_manifest(root,files[::-1],True),[])
            self.assertEqual(content,path.read_bytes())
            self.assertEqual(check.check_manifest(root,[a,path]),[[b.name,"Unexpected manifest path"]])

    def test_untrusted_entries_are_never_used_as_file_paths(self):
        digest = "0"*64
        manifest = f"{digest}  a\n{digest}  a\n{digest}  ../x\nbroken entry\n"
        self.assertEqual(check.manifest_issues(manifest,{"a":digest}),[
            ["a","Repeated manifest path"],["../x","Unexpected manifest path"],
            [check.MANIFEST,"Malformed entry",4]])
