# 變更記錄

格式依循 [Keep a Changelog](https://keepachangelog.com/zh-TW/1.1.0/)。

## [Unreleased]

### Fixed

- sdist 新增 `MANIFEST.in`，納入 `tests/fixtures/*.json`（含 `western_reference.json`）。從解開的 sdist 執行測試時，不再因缺少西洋參考資料而失敗（#4）。`PLAN.md` 與 `data/ephemeris/` 不會進入 sdist。

### Tests

- 新增 `tests/test_packaging.py`：檢查 `tests/fixtures/` 內每個檔案都被 `MANIFEST.in` 涵蓋、私人與大型檔案未被納入，並確認 wheel 的 `package-data` 仍為 `data/*.json`。測試不連網，只用標準庫。
