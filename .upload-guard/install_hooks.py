#!/usr/bin/env python3
"""把上傳檢查接到這個 repo 的 pre-commit 和 pre-push。原有的鉤子保留，檢查插在第一行之後。

  install_hooks.py           裝好（可重複跑）
  install_hooks.py --check   只看有沒有裝好，不改東西
"""
import os
import re
import subprocess
import sys

BEGIN, END = "# >>> upload-guard（大腦同步，不要手改）", "# <<< upload-guard"
MODES = {"pre-commit": "--staged", "pre-push": "--pre-push"}


def block(mode):
    """還沒有這套檢查的舊分支，用主資料夾那一份。pre-push 的 stdin 讀完要還給後面原有的鉤子。"""
    run = f'python3 -I "$UG" --root "$UG_ROOT" {mode} || exit 1'
    if mode == "--pre-push":
        run = "\n".join(['UG_IN="$(cat)"', "printf '%s\\n' \"$UG_IN\" | " + run,
                         'if [ -n "$UG_IN" ]; then exec <<UG_EOF', "$UG_IN", "UG_EOF", "else exec </dev/null; fi"])
    return "\n".join([
        BEGIN,
        'UG_ROOT="$(git rev-parse --show-toplevel)"',
        'UG="$UG_ROOT/.upload-guard/pii_check.py"',
        '[ -f "$UG" ] || UG="$(git rev-parse --path-format=absolute --git-common-dir)/../.upload-guard/pii_check.py"',
        run,
        END, ""])


def merged(old, mode):
    if old is None:
        return "#!/bin/sh\n" + block(mode)
    rest = re.sub(re.escape(BEGIN) + r".*?" + re.escape(END) + r"\n", "", old, flags=re.S)
    first, _, tail = rest.partition("\n")
    if not first.startswith("#!"):
        first, tail = "#!/bin/sh", rest
    return first + "\n" + block(mode) + tail


def main(argv):
    out = subprocess.check_output(["git", "rev-parse", "--path-format=absolute", "--git-path", "hooks"])
    folder, bad = out.decode().strip(), 0
    for name, mode in MODES.items():
        path = os.path.join(folder, name)
        old = None
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                old = f.read()
        new = merged(old, mode)
        ready = old == new and os.access(path, os.X_OK)
        if "--check" in argv:
            if not ready:
                bad = 1
                print(f"ERROR {name} 沒接上傳檢查，先跑 python3 .upload-guard/install_hooks.py")
        elif not ready:
            os.makedirs(folder, exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:  # 鉤子是符號連結時，改到它指的檔
                f.write(new)
            os.chmod(path, 0o755)
            print(f"裝好 {name}")
    if not bad:
        print("HOOKS_OK")
    return bad


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
