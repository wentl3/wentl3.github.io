#!/usr/bin/env python3
"""pii_check.py 的正反例。內容都是編的；「○」在執行時拿掉，免得這個檔自己被擋。"""
import importlib.util
import os
import sys
import tempfile

sys.dont_write_bytecode = True  # 不留 __pycache__：公開站的閘門不准多出檔案
HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("pii_check", os.path.join(HERE, "pii_check.py"))
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)

BLOCK = [
    "媽媽生日 1970○-02-03", "爸爸 1970○/2/3 出生", "民國 59 ○年 2 月生", "出生日期：民國59○年2月3日",
    "生日 59○.2.3", "生日：59○/02/03",
    "實支最後投保 2030○-05-06", "2030○-05-07 起保險年齡 71",
    "保單號碼 12345○67890", "我的主約 98765○43210", "B1234○56789 某某終身壽險", "報告編號 000000○12345678",
    "機車險（123○-ABC）續保", "車牌 ABC○-1234", "ABC○-1234 已報廢", "機車-ABC○-1234-2026.pdf", "車牌 123○-ABC-01",
    "身分證 A1234○56789", "居留證 A8000○00014", "證號 S1234○567D", "護照 P1234○567A",
    "帳號 123-4567○89-0", "卡號 1234-5678○-9012-3456",
]
PASS = [
    "2026-12-26 更新", "母 2026-12 底前送件", "機車保單 2026-12-16 到期", "Law Instruction No. 33",
    "114-01-01 前設籍", "公司統編 12345678", "事實發生日 2020.01.01",
    "https://law.moj.gov.tw/LawAll.aspx?pcode=G0390060", "保單號碼見本機個資對照", "生日月海外 2 倍",
    "BE-238 道路救援", "某壽字第1142320101號附約", "HGX-1024 與 NVL-7200", "法規截止 2031-05-06",
    "費用/2025/2025.11/18生貿_管理費", "BOOKED-AMT-1234-1231 保單攤提",
]
TABLE = """| 路徑 | 最多幾個 | 內容 |
| --- | --- | --- |
| `*.md` | 不限 | 說明 |
| `docs/**/*.{md,json}` | 不限 | 文件 |
| `條款/**/*.pdf` | 2 | 公開條款 |
"""
PATHS_BLOCK = ["護照.jpg", "docs/a.jpg", "documents/a.txt", "docs/保單.pdf", "新資料夾/a.md", "對話紀錄.txt"]
PATHS_PASS = ["README.md", "docs/a.json", "docs/a.md", "docs/x/y/b.md", "條款/國泰/a.pdf"]
KNOWN = ["王小明", "chen dawen", "2031-05-06"]


def main():
    bad = []
    for example in BLOCK:
        text = example.replace("○", "")
        if not c.scan_text(text) or not c.scan_text("第一行\n" + text + "\n最後一行"):
            bad.append(f"該擋卻放過：{example}")
    bad += [f"該放卻擋下：{t}" for t in PASS if c.scan_text(t, KNOWN)]
    rules = c.allowed(TABLE)
    bad += [f"不該收的檔案放過：{p}" for p in PATHS_BLOCK if not c.scan_table([p], rules)]
    bad += [f"該收的檔案擋下：{p}" for p in PATHS_PASS if c.scan_table([p], rules)]
    if not c.scan_table([f"條款/{i}.pdf" for i in range(3)], rules):
        bad.append("超過數量上限卻放過")
    if not c.scan_text("王小明的護照", KNOWN) or not c.scan_names(["王小明.md"], KNOWN):
        bad.append("本機清單的人名沒擋下")
    if any("王小明" in str(e) for e in c.scan_names(["王小明.md"], KNOWN) + c.scan_table(["王小明.jpg"], rules, KNOWN)):
        bad.append("錯誤訊息印出了個資")
    if not c.scan_text("CHEN Dawen 的房子", KNOWN) or c.mask("Chen Dawen.md", KNOWN) != "＊.md":
        bad.append("大小寫不同就漏掉")
    if not c.scan_text("爸爸投保 2031-05-06", KNOWN):
        bad.append("清單裡的日期和投保寫在同一行卻放過")
    if not c.scan_text("| 誰 | 出生 |\n| --- | --- |\n| 爸爸 | 2031-05-06 |", KNOWN):
        bad.append("清單裡的日期和標題不在同一行就漏掉")
    if c.scan_text("投保\n" + "\n" * c.NEAR + "2031-05-06", KNOWN):
        bad.append("清單裡的日期離投保超過範圍還擋")
    number = "A1234○56789".replace("○", "")
    for name, body in {"UTF-16": number.encode("utf-16"), "開頭有 NUL": b"\0" + number.encode(), "讀不到": None}.items():
        if not c.scan_body("a.md", body, []):
            bad.append(f"內容沒查就放過：{name}")
    if number in str(c.scan_names([f"docs/{number}.md"], [])):
        bad.append("錯誤訊息印出了檔名裡的證號")
    with tempfile.TemporaryDirectory() as folder:
        os.environ["PII_LIST"] = os.path.join(folder, "list.txt")
        with open(os.environ["PII_LIST"], "w", encoding="utf-8-sig") as f:
            f.write("王小明\n大同\n甲\n")
        if c.known_values() != ["王小明", "大同"]:
            bad.append("清單的第一筆或兩個字的名字沒有比對")
    for b in bad:
        print("ERROR", b)
    print("PII_TEST_FAIL" if bad else f"PII_TEST_OK 擋 {len(BLOCK) + len(PATHS_BLOCK) + 11}、放 {len(PASS) + len(PATHS_PASS) + 1}")
    return int(bool(bad))


if __name__ == "__main__":
    sys.exit(main())
