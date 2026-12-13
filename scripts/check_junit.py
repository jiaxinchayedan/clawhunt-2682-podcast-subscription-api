"""解析 pytest --junitxml 产物，输出 tests/failures/errors/skipped。

用法：python scripts/check_junit.py evidence/junit.xml
退出码：全部为 0 且 tests>0 时返回 0，否则返回 1。
"""
from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def main(path: str) -> int:
    root = ET.parse(Path(path)).getroot()
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    tests = failures = errors = skipped = 0
    for s in suites:
        tests += int(s.get("tests", 0))
        failures += int(s.get("failures", 0))
        errors += int(s.get("errors", 0))
        skipped += int(s.get("skipped", 0))
    print(
        f"tests={tests} failures={failures} errors={errors} skipped={skipped}"
    )
    return 0 if tests > 0 and failures == 0 and errors == 0 and skipped == 0 else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: python scripts/check_junit.py <junit.xml>", file=sys.stderr)
        raise SystemExit(2)
    raise SystemExit(main(sys.argv[1]))
