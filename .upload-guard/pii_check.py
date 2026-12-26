#!/usr/bin/env python3
"""擋個資進 GitHub。所有 repo 共用，由大腦的 .upload-guard/ 同步，不要在別的 repo 改這份。

  pii_check.py                    查現在的全部檔案（驗收用）
  pii_check.py --staged           查這次要提交的內容（pre-commit 鉤子用）
  pii_check.py --pre-push         查這次要上傳的每一個版本（pre-push 鉤子用）
  pii_check.py --commits A..B     查這段的每一個版本和 commit 訊息（GitHub 用）
  pii_check.py --text             查從 stdin 給的文字（PR 標題和說明）
  pii_check.py --dir 資料夾       查一個還不是 repo 的資料夾（公開網頁發布前用）
  --patterns-only                 不讀本機真值清單，只認寫法；只有 GitHub 可以用
  --root 資料夾                   要查的 repo；沒給就是目前所在的 repo

查三件事：檔案有沒有列在「可上傳檔案表.md」、有沒有個資的寫法、有沒有本機清單裡的真值。
錯誤訊息只印檔名、行號和種類，不印內容。沒有例外清單。
"""
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
GUARD = ".upload-guard"
TABLE = "可上傳檔案表.md"
RULE = f"{GUARD}/上傳規則.md"
EXTRA = "private-patterns.txt"
BINARY = (".pdf", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".zip", ".gz", ".docx", ".xlsx", ".pptx", ".woff", ".woff2")
MAX_SHOWN = 40

# 西元或民國的完整日期，或民國年月
DAY = r"(?:19|20)\d\d\s*[-/.年]\s*\d{1,2}\s*[-/.月]\s*\d{1,2}|民國\s*\d{2,3}\s*年\s*\d{1,2}\s*月"
# 前面連著代號、後面又接數字的不是車牌，是一長串代號的中段（例：X9-ABC○-1234-56）
_PLATE = r"(?:\d{3}-[A-Z]{3}|[A-Z]{3}-\d{4})"
PLATE = rf"(?<![A-Za-z0-9])(?!(?<=[A-Z0-9]-){_PLATE}-\d){_PLATE}(?![A-Za-z0-9])"
# 種類 → (整份文字至少要有其中一個字才需要細查, 樣式)。前者只為了快，不能漏。
PATTERNS = {
    "出生日期": (("生",),
        rf"(?:出生|(?<!發)生日|生於)[^\n|]{{0,12}}?(?:{DAY}|(?<!\d)\d{{2,3}}[-/.]\d{{1,2}}[-/.]\d{{1,2}}(?!\d))|(?:{DAY})\s*日?\s*(?:出?生(?![效活產前貿技])|誕生)"),
    "最後投保日（可推回生日）": (("最後投保", "保險年齡"),
        rf"最後投保[^\n|]{{0,8}}?(?:{DAY})|(?:{DAY})\s*起?[^\n|]{{0,6}}保險年齡"),
    "保單號碼": (("保單", "報告編號", "我的主約", "壽險", "防癌", "保險"),
        r"(?:保單(?:號碼|編號)?|報告編號|我的主約)\D{0,8}(?=[A-Z0-9]*\d{6})[A-Z0-9]{9,}"
        r"|(?<![A-Za-z0-9])[A-Z]\d{9}(?!\d)[^\n]{0,14}(?:壽險|防癌|保險)"),
    "車牌": (("保期", "保單", "續保", "報廢", "山葉", "機車", "車牌"),
        rf"{PLATE}(?=[^\n]{{0,30}}(?:保期|保單|續保|報廢|山葉|機車|車牌))"
        rf"|(?:車牌|機車|機車險)[^\n]{{0,12}}?{PLATE}"),
    "台灣證號": ((), r"(?<![A-Za-z0-9])[A-Z][1289]\d{8}(?!\d)"),
    "外國證號": ((), r"\b[STFGM]\d{7}[A-Z]\b"),
    "護照號碼": ((), r"\bP\d{7}[A-Z]\b"),
    "帳號": ((), r"\b\d{3}-\d{6}-\d\b"),
    "卡號": ((), r"\b\d{4}-\d{4}-\d{4}-\d{4}\b"),
}

RULES = {name: (need, re.compile(p)) for name, (need, p) in PATTERNS.items()}

# 清單裡只有年月日的，前後 NEAR 行內要有這些字才算（表格的標題常在上面幾行）；不然會打到剛好同一天的法規截止日
BARE_DATE = re.compile(r"\d{4}[-/]\d{1,2}(?:[-/]\d{1,2})?\Z")
DATE_WORDS = ("生日", "出生", "生於", "投保", "保險", "保單", "保期", "續保", "護照", "歲", "年齡", "birth", "dob")
NEAR = 10


def load_extra(folder=HERE):
    """只放在私有 repo 的加擋樣式：一行一個「種類<Tab>樣式」。公開 repo 沒有這個檔。"""
    path = os.path.join(folder, EXTRA)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                if line.strip() and not line.startswith("#"):
                    name, pattern = line.rstrip("\n").split("\t")
                    RULES[name] = ((), re.compile(pattern))


def git(root, *args, data=None):
    return subprocess.run(["git", "-C", root, "-c", "core.quotepath=off", *args],
                          input=data, stdout=subprocess.PIPE, check=True).stdout


def split0(raw):
    return [p for p in raw.decode("utf-8", "surrogateescape").split("\0") if p]


class Blobs:
    """一個 git cat-file 行程讀完所有內容，不用每個檔開一次 git。"""

    def __init__(self, root):
        self.p = subprocess.Popen(["git", "-C", root, "cat-file", "--batch"],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def read(self, spec):
        """回傳 (sha, 內容)；不是檔案（例如 submodule）回傳 (None, None)。"""
        self.p.stdin.write(spec.encode("utf-8", "surrogateescape") + b"\n")
        self.p.stdin.flush()
        head = self.p.stdout.readline().split()
        if len(head) < 3 or not head[-1].isdigit():
            return None, None
        body = self.p.stdout.read(int(head[-1]))
        self.p.stdout.read(1)
        return (head[0].decode(), body) if head[1] == b"blob" else (None, None)

    def close(self):
        self.p.stdin.close()
        self.p.wait()


def allowed(table_text):
    """檔案表 → [(正則, 最多幾個, 原樣式)]。`*` 不跨資料夾，`**` 會跨，`{a,b}` 是任一個。"""
    out = []
    for glob, cap in re.findall(r"^\| `([^`]+)` \| (不限|\d+) \|", table_text, re.M):
        regex = re.escape(glob).replace(r"\*\*/", "(?:.+/)?").replace(r"\*\*", ".+").replace(r"\*", "[^/]*")
        regex = re.sub(r"\\\{(.+?)\\\}", lambda m: "(?:" + m[1].replace(",", "|") + ")", regex)
        out.append((re.compile(regex + r"\Z"), None if cap == "不限" else int(cap), glob))
    return out


def list_path():
    return os.environ.get("PII_LIST") or os.path.join(os.path.expanduser("~"), "Documents", "family", "documents", "個資清單.txt")


def known_values():
    """本機真值清單，一律轉小寫（比對不分大小寫）。兩個字的中文名也要比；更短的會誤擋，印出筆數。找不到回傳 None。"""
    try:
        with open(list_path(), encoding="utf-8-sig") as f:
            values = [line.split("#")[0].strip().lower() for line in f]
    except OSError:
        return None
    values = [v for v in values if v]
    kept = [v for v in values if len(v) >= 3 or re.fullmatch(r"[\u4e00-\u9fff]{2}", v)]
    if len(kept) < len(values):
        print(f"注意：清單有 {len(values) - len(kept)} 筆太短，沒有比對")
    return kept or None


def scan_text(text, known=()):
    """回傳 [(行號, 種類)]。先整份找一次，有中才逐行找。"""
    live = [(name, p) for name, (need, p) in RULES.items()
            if (not need or any(w in text for w in need)) and p.search(text)]
    low = text.lower()
    values = [v for v in known if v in low]
    if not live and not values:
        return []
    hits, lines = [], text.splitlines()
    lows = [line.lower() for line in lines] if values else []
    for n, line in enumerate(lines, 1):
        hits += [(n, name) for name, p in live if p.search(line)]
        for v in values:
            if v in lows[n - 1]:
                near = "\n".join(lows[max(0, n - 1 - NEAR):n + NEAR])
                if not BARE_DATE.match(v) or any(w in near for w in DATE_WORDS):
                    hits.append((n, "本機清單"))
    return hits


def mask(text, known):
    for v in known:
        text = re.sub(re.escape(v), "＊", text, flags=re.I)
    for _, p in RULES.values():
        text = p.sub("＊", text)
    return text.encode("utf-8", "replace").decode("utf-8")


def scan_names(paths, known=()):
    out = []
    for path in paths:
        shown = mask(path, known)
        if any(v in path.lower() for v in known) or scan_text(path):
            out.append((shown, "檔名有個資"))
        if "\n" in path:
            out.append((shown.replace("\n", "⏎"), "檔名有換行"))
    return out


def scan_table(paths, rules, known=()):
    """不在表上、超過數量。"""
    errors, count = [], {}
    for path in paths:
        hit = next((r for r in rules if r[0].match(path)), None)
        if hit is None:
            errors.append((mask(path, known), f"不在 {GUARD}/{TABLE} 上"))
        else:
            count.setdefault(hit[2], [hit[1], 0])[1] += 1
    return errors + [(glob, f"有 {n} 個檔，表上最多 {cap} 個") for glob, (cap, n) in count.items() if cap is not None and n > cap]


def scan_body(path, body, known):
    """回傳 [(行號, 種類)]。二進位檔看不懂內容，只靠檔案表擋；其他檔不管編碼都要查。"""
    if path.lower().endswith(BINARY):
        return []
    if body is None:
        return [(0, "讀不到內容")]
    wide = body[:2] in (b"\xff\xfe", b"\xfe\xff")
    return scan_text(body.decode("utf-16" if wide else "utf-8", "replace").replace("\0", ""), known)


def check_index(root, rules, known, staged_only):
    """提交前：檔案表看全部，內容只看這次要提交的。合併時，兩邊原有的內容不重查。"""
    every = sorted(set(split0(git(root, "ls-files", "-z", "--cached"))))
    paths = every
    if staged_only:
        paths = split0(git(root, "diff", "--cached", "--name-only", "--no-renames", "--diff-filter=d", "-z"))
        merge = subprocess.run(["git", "-C", root, "rev-parse", "-q", "--verify", "MERGE_HEAD"], stdout=subprocess.PIPE)
        if merge.returncode == 0:
            other = split0(git(root, "diff", "--cached", "--name-only", "--no-renames", "--diff-filter=d", "-z", "MERGE_HEAD"))
            paths = sorted(set(paths) & set(other))
    errors = scan_table(every, rules, known) + scan_names(paths, known)
    blobs = Blobs(root)
    for path in paths:
        if "\n" not in path:
            errors += [(f"{mask(path, known)}:{n}", kind) for n, kind in scan_body(path, blobs.read(f":{path}")[1], known)]
    blobs.close()
    return errors, f"{len(paths)} 個檔"


def check_commits(root, commits, rules, known):
    """每個版本都查：訊息、新增或改過的檔案。中途加了又刪掉的也抓得到；同樣內容只查一次。"""
    errors, seen, blobs = [], set(), Blobs(root)
    for c in commits:
        short = c[:7]
        message = git(root, "log", "-1", "--format=%B", c).decode("utf-8", "replace")
        errors += [(f"{short} 的 commit 訊息:{n}", kind) for n, kind in scan_text(message, known)]
        # -c：合併的版本只列和每一邊都不同的檔，兩邊原有的內容在各自的版本查
        paths = sorted(set(split0(git(root, "diff-tree", "-r", "-c", "-z", "--root", "--no-commit-id", "--name-only",
                                      "--no-renames", "--diff-filter=d", c))))
        errors += [(f"{short} {p}", why) for p, why in scan_table(paths, rules, known) + scan_names(paths, known)]
        for path in paths:
            if "\n" in path:
                continue
            sha, body = blobs.read(f"{c}:{path}")
            if (path, sha) not in seen:
                seen.add((path, sha))
                errors += [(f"{short} {mask(path, known)}:{n}", kind) for n, kind in scan_body(path, body, known)]
    blobs.close()
    return errors


def pushed_commits(root, lines):
    """pre-push 從 stdin 給的每一行：本地 ref、本地 sha、遠端 ref、遠端 sha。"""
    commits, names = [], []
    for line in filter(str.strip, lines):
        _, sha, remote_ref, _ = line.rsplit(" ", 3)
        if set(sha) != {"0"}:
            names.append(remote_ref)
            commits += git(root, "rev-list", sha, "--not", "--remotes").decode().split()
    return list(dict.fromkeys(commits)), names


def check_dir(folder, known):
    errors, n = [], 0
    for base, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d != ".git"]
        for name in files:
            full = os.path.join(base, name)
            path = os.path.relpath(full, folder)
            n += 1
            errors += scan_names([path], known)
            with open(full, "rb") as f:
                errors += [(f"{mask(path, known)}:{line}", kind) for line, kind in scan_body(path, f.read(), known)]
    return errors, f"{n} 個檔"


def main(argv):
    def value(flag):
        return argv[argv.index(flag) + 1]

    load_extra()
    known = [] if "--patterns-only" in argv else known_values()
    if known is None:
        print("PII_FAIL 找不到本機的個資清單，不能上傳。先問 Wen 清單在哪裡（位置可用環境變數 PII_LIST 指定）")
        return 1
    if "--text" in argv:
        errors, what = [(f"文字:{n}", kind) for n, kind in scan_text(sys.stdin.read(), known)], "文字"
    elif "--dir" in argv:
        errors, what = check_dir(value("--dir"), known)
    else:
        root = os.path.abspath(value("--root")) if "--root" in argv else git(os.getcwd(), "rev-parse", "--show-toplevel").decode().strip()
        table = os.path.join(root, GUARD, TABLE)
        with open(table if os.path.exists(table) else os.path.join(HERE, TABLE), encoding="utf-8") as f:
            rules = allowed(f.read())
        if "--commits" in argv:  # 用那個版本自己的檔案表，不用目前資料夾剛好停在的那一份
            blobs = Blobs(root)
            sha, body = blobs.read(f"{value('--commits').split('..')[-1] or 'HEAD'}:{GUARD}/{TABLE}")
            blobs.close()
            rules = allowed(body.decode("utf-8")) if sha else rules
        if "--pre-push" in argv:
            commits, names = pushed_commits(root, sys.stdin.read().splitlines())
            errors = [("分支名稱", "有個資") for n in names if any(v in n.lower() for v in known) or scan_text(n)]
            errors += check_commits(root, commits, rules, known)
            what = f"{len(commits)} 個要上傳的版本"
        elif "--commits" in argv:
            commits = git(root, "rev-list", value("--commits")).decode().split()
            errors, what = check_commits(root, commits, rules, known), f"{len(commits)} 個版本"
        else:
            errors, what = check_index(root, rules, known, "--staged" in argv)
    for where, why in errors[:MAX_SHOWN]:
        print(f"ERROR 個資： {where} [{why}]")
    if len(errors) > MAX_SHOWN:
        print(f"……另外還有 {len(errors) - MAX_SHOWN} 處")
    if errors:
        print(f"PII_FAIL {len(errors)} 處。要改的是文件，不是檢查；做法在 {RULE} 第 4 節")
        return 1
    print(f"PII_OK {what}（真值清單 {len(known)} 筆）")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
