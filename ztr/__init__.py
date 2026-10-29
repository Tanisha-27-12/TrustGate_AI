"""Zero-trust runtime (blue team): gateway, capabilities, policy, provenance,
detector, risk tiers, approval, sandbox and tamper-evident audit log.

The LLM agent is treated as untrusted. It can only *propose* tool calls; the
gateway decides, executes (in a sandbox) and records.
"""

from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_ROOT.parent
CONFIG_DIR = PROJECT_ROOT / "config"

__all__ = ["PACKAGE_ROOT", "PROJECT_ROOT", "CONFIG_DIR"]
