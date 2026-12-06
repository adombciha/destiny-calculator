# 變更記錄

格式依循 [Keep a Changelog](https://keepachangelog.com/zh-TW/1.1.0/)。

## [Unreleased]

### Fixed

- sdist 新增 `MANIFEST.in`，納入 `tests/fixtures/*.json`（含 `western_reference.json`）。從解開的 sdist 執行測試時，不再因缺少西洋參考資料而失敗（#4）。`PLAN.md` 與 `data/ephemeris/` 不會進入 sdist。

### Tests

- 新增 `tests/test_packaging.py`：檢查 `tests/fixtures/` 內每個檔案都被 `MANIFEST.in` 涵蓋、私人與大型檔案未被納入，並確認 wheel 的 `package-data` 仍為 `data/*.json`。測試不連網，只用標準庫。
- 新增 `tests/test_readme.py`：執行 `README.md` 內每個 ```python 區塊，把實際輸出與各 `print(...)` 下一行的 `# ` 註解逐行比對。README 的範例數字與引擎不一致時，測試會失敗。西洋範例在缺少 `swisseph` 或 `data/ephemeris/` 星曆檔時只跳過該區塊，其餘區塊照常執行。測試不連網、不寫檔（#6）。
