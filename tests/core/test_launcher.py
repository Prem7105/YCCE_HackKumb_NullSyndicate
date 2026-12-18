import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
POWERSHELL = shutil.which("powershell.exe")
CONFIG_NAMES = re.findall(
    r"^(?:# )?([A-Z][A-Z_]+)=",
    (ROOT / "env.example").read_text(encoding="utf-8"),
    re.MULTILINE,
)


@unittest.skipUnless(POWERSHELL and sys.version_info[:2] == (3, 11), "requires Windows PowerShell and Python 3.11")
class LauncherTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix="aaroh-launcher-")
        cls.addClassCleanup(temp.cleanup)
        cls.outside = Path(temp.name)
        cls.repo = cls.outside / "test checkout"
        cls.repo.mkdir()
        for name in ("requirements.txt", "run.ps1"):
            shutil.copyfile(ROOT / name, cls.repo / name)

        venv = cls.repo / ".venv"
        subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True)
        (venv / "Lib/site-packages/test-dependencies.pth").write_bytes(
            (sysconfig.get_path("purelib") + "\n").encode()
        )
        digest = hashlib.sha256((cls.repo / "requirements.txt").read_bytes()).hexdigest()
        (venv / "aaroh-requirements.sha256").write_text(digest.upper(), encoding="ascii")

        # Verify what the launcher hands to Uvicorn without sending provider requests.
        (cls.repo / "uvicorn.py").write_text(
            "import json, os, sys\n"
            "expected = json.loads(os.environ['AAROH_TEST_EXPECTED'])\n"
            "assert all(os.getenv(k) == v for k, v in expected.items()), 'unexpected server config'\n"
            "assert sys.argv[sys.argv.index('--port') + 1] == '8123'\n"
            "print('Server configuration verified')\n",
            encoding="utf-8",
        )
        cls.wrapper = cls.outside / "check-launcher.ps1"
        cls.wrapper.write_text(
            r"""param([string]$NoPromptFlag)
$ErrorActionPreference = 'Stop'
function Read-Host([string]$Prompt, [switch]$AsSecureString) {
    if (!$AsSecureString) { throw 'Credential prompt must be secure.' }
    Write-Host "Prompted: $Prompt"
    ConvertTo-SecureString 'test-prompt-value' -AsPlainText -Force
}
$before = @{}
foreach ($name in $env:AAROH_TEST_NAMES.Split(',')) {
    $before[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
}
$launcher = Join-Path $PSScriptRoot 'test checkout\run.ps1'
& $launcher -Port 8123 -NoPrompt:($NoPromptFlag -eq 'yes')
foreach ($name in $before.Keys) {
    if ([Environment]::GetEnvironmentVariable($name, 'Process') -cne $before[$name]) {
        throw "Launcher left a modified setting: $name"
    }
}
""",
            encoding="ascii",
        )

    def launch(self, dotenv, expected, *, process=None, no_prompt=False, ok=True):
        env_file = self.repo / ".env"
        env_file.unlink(missing_ok=True)
        if isinstance(dotenv, str):
            env_file.write_text(dotenv, encoding="utf-8-sig")
        elif dotenv is not None:
            env_file.write_bytes(dotenv)
        env = {key: value for key, value in os.environ.items() if key.upper() not in CONFIG_NAMES}
        env.update(process or {})
        env["AAROH_TEST_EXPECTED"] = json.dumps(expected)
        env["AAROH_TEST_NAMES"] = ",".join(CONFIG_NAMES)
        result = subprocess.run(
            [POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-File", str(self.wrapper), "yes" if no_prompt else "no"],
            cwd=self.outside, env=env, capture_output=True, text=True, errors="replace", timeout=45,
        )
        output = result.stdout + result.stderr
        for value in (*expected.values(), *(process or {}).values(), "test-file-secret"):
            if value and value.startswith("test-"):
                self.assertTrue(value not in output, "launcher exposed a test credential")
        self.assertEqual(result.returncode == 0, ok, output)
        if ok:
            self.assertIn("Server configuration verified", output)
        return output

    def test_root_env_supplies_documented_settings_and_literal_secrets(self):
        key = "test-file-secret #=${HOME} $(throw 'example') मराठी"
        settings = {name: f"test-setting-{name}" for name in CONFIG_NAMES}
        settings.update(SARVAM_API_KEY=key, CHAT_PROVIDER="gemini", CHAT_FALLBACK_PROVIDER="groq")
        dotenv = "# local settings\n\n" + "\n".join(
            f'{name}="{value}" # example' for name, value in settings.items()
        )
        dotenv += '\nAAROH_TEST_UNKNOWN="test-file-secret"\n'
        output = self.launch(dotenv, {**settings, "AAROH_TEST_UNKNOWN": None})
        self.assertNotIn("Prompted:", output)

    def test_process_key_and_provider_take_precedence(self):
        process = {"SARVAM_API_KEY": "test-process-value", "CHAT_PROVIDER": "sarvam"}
        output = self.launch(
            "SARVAM_API_KEY='test-file-secret'\nCHAT_PROVIDER=gemini\n",
            {**process, "GEMINI_API_KEY": None}, process=process,
        )
        self.assertNotIn("Prompted:", output)

    def test_missing_and_blank_keys_prompt_privately_after_loading_providers(self):
        output = self.launch(
            'SARVAM_API_KEY= # missing\nCHAT_PROVIDER=gemini\nCHAT_FALLBACK_PROVIDER=groq\nGROQ_API_KEY="  "\n',
            dict.fromkeys(("SARVAM_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY"), "test-prompt-value"),
        )
        for key in ("SARVAM_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY"):
            self.assertIn(f"Prompted: Enter {key}", output)

    def test_no_prompt_preserves_missing_keys_with_or_without_env(self):
        for dotenv, provider in ((None, None), ("CHAT_PROVIDER=gemini\n", "gemini")):
            with self.subTest(provider=provider):
                output = self.launch(
                    dotenv, {"SARVAM_API_KEY": None, "GEMINI_API_KEY": None, "CHAT_PROVIDER": provider},
                    no_prompt=True,
                )
                self.assertNotIn("Prompted:", output)

    def test_invalid_encoding_reports_error_without_printing_values(self):
        output = self.launch(b"SARVAM_API_KEY=test-file-secret\xff\n", {}, no_prompt=True, ok=False)
        self.assertIn("Could not read .env", output)
        self.assertNotIn("Server configuration verified", output)
