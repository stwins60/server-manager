"""A defense-in-depth blocklist for commands proposed autonomously by the AI
assistant or the MCP server (i.e. commands a *model* decided to run, not
something the human typed themselves into the manual terminal).

This is intentionally blunt -- it is not a sandbox and not a substitute for
running the assistant against servers you don't mind an LLM poking at. It
exists to catch the obviously catastrophic single-line cases (wipe a disk,
drop a database, shut the box down) before they ever reach the SSH channel.
"""
import re

DESTRUCTIVE_PATTERNS = [
    r"\brm\s+(-\w*r\w*f\w*|-\w*f\w*r\w*)\s",   # rm -rf / rm -fr and variants
    r"\brm\s+-\w*r\w*\s+/(\s|$)",               # rm -r /
    r"\bmkfs(\.\w+)?\b",
    r"\bdd\s+if=",
    r":\(\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;",   # fork bomb
    r"\bshutdown\b",
    r"\breboot\b",
    r"\bhalt\b",
    r"\bpoweroff\b",
    r">\s*/dev/sd[a-z]",
    r">\s*/dev/nvme",
    r"\buserdel\b",
    r"\bpasswd\b",
    r"\biptables\s+-F\b",
    r"\bkill\s+-9\s+1\b",
    r"\bchmod\s+-R\s+777\s+/(\s|$)",
    r"\bchown\s+-R\b.*\s+/(\s|$)",
    r">\s*/etc/passwd",
    r">\s*/etc/shadow",
    r"\bcrontab\s+-r\b",
    r"\bdrop\s+database\b",
    r"\btruncate\s+table\b",
    r"\bmv\s+/\S*\s+/dev/null",
    r"\b(wget|curl)\b.*\|\s*(ba)?sh\b",         # pipe-to-shell
]

_COMPILED = [re.compile(p, re.IGNORECASE) for p in DESTRUCTIVE_PATTERNS]


def is_destructive(command: str) -> bool:
    if not command:
        return False
    return any(p.search(command) for p in _COMPILED)
