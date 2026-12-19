"""`secret set` trims whitespace around a pasted value. No network, no real secret store."""
import getpass
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import library_session as ls


class _Stdin(io.StringIO):
    def __init__(self, text, tty):
        super().__init__(text)
        self._tty = tty

    def isatty(self):
        return self._tty


class SecretSetStrip(unittest.TestCase):
    def run_set(self, raw, tty):
        store = {}
        with mock.patch.object(ls, "SECRETS_BACKEND", "dpapi"), \
                mock.patch.object(ls, "secret_set", store.__setitem__), \
                mock.patch.object(ls, "secret_get_opt", store.get), \
                mock.patch.object(getpass, "getpass", lambda prompt: raw), \
                mock.patch.object(sys, "stdin", _Stdin(raw, tty)), \
                mock.patch.object(sys, "stdout", io.StringIO()), \
                mock.patch.object(sys, "stderr", io.StringIO()):
            return ls.secret_cli(["set", "DUMMY_KEY"]), store

    def test_trimmed_from_prompt_and_pipe(self):
        for tty in (True, False):
            with self.subTest(tty=tty):
                self.assertEqual(self.run_set("\tabc123 \r\n", tty), (0, {"DUMMY_KEY": "abc123"}))

    def test_inner_space_kept(self):
        self.assertEqual(self.run_set(" a b \n", False), (0, {"DUMMY_KEY": "a b"}))

    def test_whitespace_only_is_empty(self):
        self.assertEqual(self.run_set(" \t\n", False), (1, {}))


if __name__ == "__main__":
    unittest.main()
