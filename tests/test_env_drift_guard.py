import os
import subprocess
import sys
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(__file__), "..", ".chainguard",
                      "env_drift_guard.py")


def run(files):
    with tempfile.TemporaryDirectory() as root:
        for rel, content in files.items():
            path = os.path.join(root, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as fh:
                fh.write(content)
        proc = subprocess.run([sys.executable, SCRIPT, root],
                              capture_output=True, text=True)
        return proc.returncode, proc.stdout


class EnvDriftGuardTest(unittest.TestCase):
    def test_documented_var_passes(self):
        code, out = run({".env.example": "API_KEY=changeme\n",
                         "app.py": "import os\nk = os.environ['API_KEY']\n"})
        self.assertEqual(code, 0, out)

    def test_undocumented_var_fails_with_location(self):
        code, out = run({".env.example": "API_KEY=changeme\n",
                         "app.js": "const x = process.env.NEW_FLAG;\n"})
        self.assertEqual(code, 1)
        self.assertIn("app.js", out)
        self.assertIn("NEW_FLAG", out)

    def test_no_example_file_passes_with_hint(self):
        code, out = run({"app.py": "import os\nk = os.getenv('ANYTHING')\n"})
        self.assertEqual(code, 0, out)
        self.assertIn("no example env file", out)

    def test_real_secret_in_example_fails(self):
        code, out = run({".env.example": "API_KEY=sk-1234567890abcdefghij\n",
                         "app.py": "import os\nk = os.environ['API_KEY']\n"})
        self.assertEqual(code, 1)
        self.assertIn("real secret", out)

    def test_allowlist_comment(self):
        code, out = run({".env.example": "API_KEY=changeme\n",
                         "app.py": "# env-drift: allow LOCAL_ONLY\n"
                                   "import os\n"
                                   "a = os.environ['API_KEY']\n"
                                   "b = os.environ['LOCAL_ONLY']\n"})
        self.assertEqual(code, 0, out)

    def test_stale_documentation_warns_but_passes(self):
        code, out = run({".env.example": "OLD_VAR=changeme\n",
                         "app.py": "print('hi')\n"})
        self.assertEqual(code, 0, out)
        self.assertIn("never", out)

    def test_go_and_shell_patterns(self):
        code, out = run({".env.sample": "DB_URL=postgres://localhost/db\n",
                         "main.go": 'package main\nimport "os"\n'
                                    'var u = os.Getenv("DB_URL")\n'
                                    'var v = os.Getenv("MISSING_ONE")\n'})
        self.assertEqual(code, 1)
        self.assertIn("MISSING_ONE", out)


if __name__ == "__main__":
    unittest.main()
