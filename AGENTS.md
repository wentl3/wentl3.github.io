# wentl3.github.io

<!-- cow-upload-rules：大腦 ops/global-claude/UPLOAD-BLOCK.md 同步而來，CLAUDE.md、AGENTS.md、GEMINI.md 同一段，不要手改 -->
## 上傳前必讀（所有 AI 工具都一樣）
- 這個 repo 會上傳到 GitHub。**家人和 Wen 的生日、證號、保單號碼、車牌、帳號、卡號、住址、家人姓名、密碼，一律不能寫進來**；檔名、分支名稱、commit 訊息、PR 說明也不行，私有 repo 也不行。
- 真值只放 Google Drive 或本機不進 git 的地方，文件裡寫「見雲端」。測試資料用編的。
- 只能放 `.upload-guard/可上傳檔案表.md` 列出的檔案。**沒列到、判斷不出來的，當作不能上傳，先問 Wen。** 完整規則在 `.upload-guard/上傳規則.md`。
- 第一次用這個資料夾先跑 `python3 .upload-guard/install_hooks.py`；上傳前把改過的檔案讀一遍，再跑 `python3 .upload-guard/pii_check.py`，要看到 `PII_OK`。
- 檢查擋下來就改文件。**不准加例外、不准用 `--no-verify`、不准改檢查讓它過**；覺得是誤判，停下來問 Wen。
<!-- /cow-upload-rules -->

其他規則在 `CLAUDE.md`，動手前也要讀。
