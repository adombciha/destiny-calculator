# 變更記錄

格式依循 [Keep a Changelog](https://keepachangelog.com/zh-TW/1.1.0/)。

## [Unreleased]

### Added

- 紫微命主兩派並列：`ZiweiChart.soul_by_palace` 是按命宮地支取的命主星（izthon 預設），原本的 `soul` 仍按生年地支（reference-v2）。命盤 SVG 表頭顯示「命主：年支…／命宮…」，JSON 報告同時包含兩者。
- 八字自動標出合沖刑害。新增 `find_bazi_relations()` 與 `BaziRelation`（種類、柱位、干支字）。`BaziChart.relations` 是本命四柱之間的關係；大運、流年、流月（含流年預測清單）的 `BaziPeriod.relations` 是該期間柱與本命四柱之間的關係。單盤與合併 JSON 報告都包含這些關係，Streamlit 八字頁在四柱表下方逐行列出。三合局、三會須三支齊全；不判斷合化，不列相破、半合、拱合、暗合。由 multi-agents-orch 試點產出，經人工審查。

### Fixed

- sdist 新增 `MANIFEST.in`，納入 `tests/fixtures/*.json`（含 `western_reference.json`）。從解開的 sdist 執行測試時，不再因缺少西洋參考資料而失敗（#4）。`PLAN.md` 與 `data/ephemeris/` 不會進入 sdist。

### Tests

- 新增 `tests/test_packaging.py`：檢查 `tests/fixtures/` 內每個檔案都被 `MANIFEST.in` 涵蓋、私人與大型檔案未被納入，並確認 wheel 的 `package-data` 仍為 `data/*.json`。測試不連網，只用標準庫。
- 新增 `tests/test_readme.py`：執行 `README.md` 內每個 ```python 區塊，把實際輸出與各 `print(...)` 下一行的 `# ` 註解逐行比對。README 的範例數字與引擎不一致時，測試會失敗。西洋範例在缺少 `swisseph` 或 `data/ephemeris/` 星曆檔時只跳過該區塊，其餘區塊照常執行。測試不連網、不寫檔（#6）。
- 新增 `tests/test_minimal_env.py`：用子行程模擬 `swisseph`、`streamlit` 無法匯入且網路被封鎖的環境，確認套件仍可匯入，八字、紫微、河洛能從排盤做到 SVG 與 JSON 匯出，並檢查西洋、吠陀、七政四餘在缺少依賴時回報提示安裝 `[western]` 的 `ValueError`，而不是當機。測試不連網、不寫檔，也不需要安裝 `pyswisseph`（#7）。
