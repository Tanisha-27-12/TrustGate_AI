"""Run only the locally installed release image with a source-only read-only mount."""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from .catalog import ROOT

RELEASE_IMAGE = "sha256:d3ae1e5f3cfab3d9fc93158b255c0d894f9f302072fd664a18dcab6abaddf9e2"
# Only executable source, required prompts, and public configuration enter the container.
DIRECTORIES = ("agent", "agent/llm_backends", "agent/runner", "agent/task_library", "agent/prompts",
               "sim", "ztr", "config", "eval/harness", "eval/stats", "demo/observatory")


def image_id():
    image = os.environ.get("ZTR_OBSERVATORY_IMAGE_ID", RELEASE_IMAGE)
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", image):
        raise ValueError("Set ZTR_OBSERVATORY_IMAGE_ID to a local SHA-256 image ID.")
    return image


def available():
    try:
        image = image_id()
        result = subprocess.run(["docker", "image", "inspect", "--format", "{{.Id}}", image],
                                capture_output=True, text=True, timeout=4)
        return result.returncode == 0 and result.stdout.strip() == image
    except (ValueError, OSError, subprocess.TimeoutExpired):
        return False


def execute(arm, request):
    with TemporaryDirectory(prefix="observatory-source-") as tmp:
        source = Path(tmp)
        source.chmod(0o755)
        for folder in DIRECTORIES:
            dest = source / folder
            dest.mkdir(parents=True, exist_ok=True)
            for p in (ROOT / folder).iterdir():
                if (p.suffix in (".py", ".json") or folder == "agent/prompts" and p.suffix == ".md") and not p.is_symlink():
                    shutil.copyfile(p, dest / p.name)
        args = ["docker", "run", "--rm", "--pull=never", "-i", "--read-only", "--network", "none",
                "--user", "0:0", "--security-opt", "no-new-privileges", "--tmpfs", "/tmp:rw,nosuid,nodev,mode=1777",
                "--mount", f"type=bind,src={source},dst=/repo,readonly", "--workdir", "/repo", image_id(),
                "python", "-E", "-B", "-s", "-m", "demo.observatory.worker"]
        run = subprocess.run(args, input=json.dumps(dict(arm=arm, request=request)), capture_output=True,
                             text=True, timeout=175)
        if run.returncode:
            raise RuntimeError("Isolated Linux trial failed. Check Docker, the pinned image and the runner profile.")
        return json.loads(run.stdout)
