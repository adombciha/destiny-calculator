# 變更記錄

格式依循 [Keep a Changelog](https://keepachangelog.com/zh-TW/1.1.0/)。

## [Unreleased]

### Added

- 在 `src/destiny_calculator/charts_extra.py` 新增 `render_jyotish_svg(chart, *, division="d1")` 並由 `destiny_calculator` 匯出。它用傳統南印度 4×4 固定星座方盤繪製印度占星的 D1／D9／D10 分盤，標示 Lagna 雙斜線、同宮多星雙欄排版、動態高度與中央摘要（分盤、上升、歲差、月宿、宿主與版本），版面版本為 `jyotish-svg-v1`；不改動 `jyotish.py` 的計算規則與 JSON 匯出格式，也不接入網頁下載按鈕（#56 第二步）。
- 新增純標準庫的獨立 SVG 渲染模組 `src/destiny_calculator/charts_extra.py`，內含共用的 XML 檢查、換行與典藏版面輔助函式，以及 `render_heluo_svg(chart)`，並由 `destiny_calculator` 匯出。`render_heluo_svg()` 會繪製河洛理數的四柱干支、天地數、先天與後天六爻卦象（由下而上初爻至上爻、陰陽爻條、元堂標示與主層虛歲區間），版面版本為 `heluo-svg-v1`，不匯入 `bazi`、`izthon`、`swisseph`、`streamlit` 或 `charts.py`，也不改動既有介面與匯出 JSON 格式（#56 第一步）。
- 新增專案層級的 **Apache License 2.0**（`LICENSE`），於 `pyproject.toml` 宣告 `license = "Apache-2.0"` 與 `license-files = ["LICENSE"]`，並在 `README.md` 補充程式碼與第三方資料／選配相依套件的授權說明。

- 「出生時辰對照」新增「西洋上升星座」欄，列出每個時段起點至終點的回歸黃道 Placidus 上升星座（同星座顯示單一星座，跨星座顯示「雙子 → 巨蟹」）。`western.py` 抽出 `_placidus_houses()` 並新增 `placidus_ascendant_signs()`；`birth_hours.compare_birth_hours()` 新增選用參數 `ephemeris_path`，在單一星曆連線內批次計算去重後的起訖時刻並處理夏令時間跳過／重複與 2099-12-31 晚子跨年邊界。缺少 `swisseph`／星曆檔或高緯度宮位無解時，只有該欄顯示「無法計算」，不影響四柱、紫微、河洛與稱骨；`nonexistent` 列顯示「—」。不改動匯出 JSON 格式（#47 第二部分）。
- 結果頁分頁上方新增預設摺疊的「出生時辰對照」面板：展開後才以 `destiny_calculator.birth_hours.compare_birth_hours()` 計算同一民用日期與出生地的 13 個時段（早子 00:00–01:00 至晚子 23:00–24:00），並列四柱、紫微命宮干支、命宮主星、五行局、河洛先天卦與稱骨重量。表格只供比對差異，不判斷或校正時辰；不改動匯出 JSON 格式，也不依賴星曆或可選套件（#47 第一部分）。
- 「運限時間軸」的「接下來的換運日期」新增 `.ics` 行事曆檔下載：篩選後有項目時顯示「下載行事曆檔（.ics）」，由純標準庫模組 `destiny_calculator.ics.export_transitions_ics()` 產生 RFC 5545 UTF-8 內容（UTC `DTSTART`、無 `TZID`／`VALARM`／`DTEND`、`TRANSP:TRANSPARENT`、75 位元組折行、雜湊 `UID`），標題只含系統與區段名稱、不含出生資料，按鈕旁提醒匯入雲端行事曆後內容由該服務保管；不改動匯出 JSON 格式（#50 第二部分）。
- 「運限時間軸」新增「接下來的換運日期」清單：把既有六個運限系統在未來 1／3／10 年（預設 1 年，上限 2099-12-31）的區段交接時刻依時間由近到遠排列，可依系統勾選並切換是否包含流年、次運等較短期間，按該列的「查看」可把整份報告移到該交接時刻。新增 `systems.TIMING_SYSTEMS` 與 `timing.upcoming_transitions()`，不改動匯出 JSON 格式（#50 第一部分）。
- 出生資料表單上方新增「載入以前下載的報告」：選本程式下載的單盤或合併 JSON（`destiny-report-v1`／`v2`，上限 10 MB），出生地、出生日期與時間、性別和重複時刻的第幾次會填回表單並列出，按「開始排盤」後全部重新計算，不沿用舊結果。查詢時間預設用目前時間，也可勾選沿用報告裡的查詢時間。匯出格式不變（#49）。
- 「運限時間軸」新增「八字大運」與「紫微大限」兩列。只列大運、大限這一層，標籤是干支（紫微另附宮名），不加吉凶或解讀；起運前或進入首個大限前，該列沒有區段。匯出格式不變（#30）。
- 「AI 問答」的「想問的方向」選「流年」時，摘要附上今年各節氣月與農曆月的資料，閏月分前後兩半，AI 回答「重點月份」時有資料可看。其他方向與匯出格式不變（#41）。
- 八字分頁新增「八字多年流年流月瀏覽」面板（預設收合）：先選節氣流年，再選整年或其中的節氣月，按「查看命盤」直接跳到該期間，不必一直按「下一節氣月」。可選範圍跟隨側欄「多年瀏覽與 JSON 匯出範圍」。計算規則與匯出格式不變（#42）。
- 「AI 問答」分頁（選用）：表單新增「想問的方向（選填）」；排盤後在「AI 問答」分頁用按鈕登入 Claude 或 ChatGPT 帳號，選 AI（Claude 快速／深入、ChatGPT、這台電腦上的模型），挑建議問題或自己輸入，按「送出」後把 `build_brief()` 產生的精簡命盤（約 2K 字元，不含經緯度與手動地點名稱）和問題交給該工具，回答標示為 AI 的意見。只用訂閱登入：子程序不帶任何按量計費的設定，用 API key 登入的帳號不算已登入。Claude 不載入使用者自己的設定、hooks 與外掛；Codex 關掉 hooks。分頁只在打開時才檢查登入與本機模型。PRODUCT.md 的中立與隱私條款改為「排盤中立，AI 解讀為使用者主動送出的選用功能」。
- 「AI 問答」可以一直追問：畫面改成聊天的樣子，追問接續同一段對話（Claude `--resume`、`codex exec resume`、agy `--conversation`），只送新問題，吃得到供應商的快取；本機模型每次帶上前面的問答。換出生資料、AI 或模型會開新對話；換查詢時間或方向時，下一題會附上新的摘要；「重新開始」清掉這段對話。對話由各工具存在本機。加回 Gemini（agy，快速 `gemini-helium-medium`、深入 `gemini-4-neon-high`，plan 模式），用按鈕登入。回答去掉標籤後少於 5 個字時，顯示「這次的回答不完整，請再送一次」，不當成回答。呼叫 AI 的程式搬到 `app_ui/ai_engines.py`。追問時只有工具明確說找不到對話才請使用者「重新開始」，其他失敗保留對話；本機模型的對話紀錄依字數修剪，被剪掉的摘要會再送；工具輸出格式不對時不會讓頁面出錯。畫面說明 Gemini 會用這台電腦上 Gemini 程式原有的設定（含外掛與記憶工具）。
- 紫微命主兩派並列：`ZiweiChart.soul_by_palace` 是按命宮地支取的命主星（izthon 預設），原本的 `soul` 仍按生年地支（reference-v2）。命盤 SVG 表頭顯示「命主：年支…／命宮…」，JSON 報告同時包含兩者。
- 八字自動標出合沖刑害。新增 `find_bazi_relations()` 與 `BaziRelation`（種類、柱位、干支字）。`BaziChart.relations` 是本命四柱之間的關係；大運、流年、流月（含流年預測清單）的 `BaziPeriod.relations` 是該期間柱與本命四柱之間的關係。單盤與合併 JSON 報告都包含這些關係，Streamlit 八字頁在四柱表下方逐行列出。三合局、三會須三支齊全；不判斷合化，不列相破、半合、拱合、暗合。由 multi-agents-orch 試點產出，經人工審查。

### Changed

- 匯出格式升為 `destiny-report-v2`。八字、紫微、西洋的 `rules_version` 欄位改名為 `rule_version`，命盤物件與 JSON 都一樣，沒有保留舊名稱；讀 v1 報告的程式要改欄位名。各系統的特性（是否隨查詢時刻變動、是否有運限期間、運限層級名稱）集中在 `destiny_calculator.systems`，`export.py`、`app.py` 與 `app_ui/classic.py` 不再各自維護一份（#14）。
- 新增 `calendar_rules.py`，本命四柱干支的規則只寫一處；河洛、九星不再呼叫整個 `calculate_bazi`，八字失敗時不會連帶失敗；稱骨、宿曜、七政不再 import `bazi` 的私有函式。`bazi._pillar` 改名為 `bazi.pillar`。結果不變（#18 第一部分）。
- 時區與 `fold` 解析（含 `AmbiguousTimeError`、`NonexistentTimeError`）、支援年份 1900–2099 和 23:00 的輔助函式移到 `calendar_rules.py`。`time_utils.py` 只剩流年範圍的限制，舊的匯入路徑不保留；從 `destiny_calculator` 匯入的名稱不變。八字與紫微的 `_flow_forecast` 改為公開的 `flow_forecast`。新增測試，在節氣時刻和當天 23:00 比對 lunar-python 與紫微的農曆日期。命盤結果、錯誤訊息、規則版本與匯出格式不變（#18 部分）。
- 系統目錄 `SystemInfo` 新增 `leap_month`（`LeapMonthRule`：規則與來源），紫微、稱骨、宿曜、河洛四個用農曆月的系統各記一條，河洛的來源標「未查證」；頁面「計算規則與資料來源」會顯示。命盤結果不變（#18 部分）。
- izthon 的農曆換算和五年農曆表修正從 `ziwei.py` 移到 `calendar_rules.py`。稱骨、宿曜、河洛改用同一個 `lunar_date()` 取農曆年月日與閏月，不再各自判讀 lunar-python 以負數表示的閏月。命盤結果、規則版本與匯出格式不變（#18 部分）。
- 排盤結果由 tuple 改為有欄位的 `Report`（`app_ui/report.py`：出生資料、查詢時間、各系統命盤、錯誤），頁面與 AI 問答改讀欄位；`build_brief()` 改收四個具名參數。畫面、匯出與命盤結果不變（#16 第一部分）。
- 上下月按鈕、「回到現在」、紫微瀏覽的「查看命盤」和時間軸的「查看當日運限」改用 `app_ui/report.py` 的函式移動查詢時間，每次回傳新的 `Report`；移動失敗時保留原本的結果。畫面、匯出與命盤結果不變（#16 第二部分）。

### Fixed

- AI 問答：帳號的登入過期或被撤銷時，「AI 帳號登入」會展開，該帳號改顯示「登入已失效，請重新登入」和登入按鈕。原本只看登入檔在不在，仍顯示「已登入」、沒有按鈕，畫面卻要求使用者去登入。重新登入成功或該帳號再次回答後，恢復「已登入」。
- AI 問答：回答和問題裡的 `~`、`$` 照原樣顯示。原本同一段有兩個範圍時（例如「32~41歲…42~51歲」），`~` 會消失、中間的字被劃掉，看起來像「3241歲」；兩個金額的 `$` 會被當成數學式。
- AI 問答：設了 `CLAUDE_CONFIG_DIR` 或 `CODEX_HOME` 時，改從那個資料夾判斷 Claude、ChatGPT 是否已登入。原本只看預設資料夾，登入成功後仍顯示「還沒登入」，預設資料夾留有舊登入檔時則誤顯示已登入。
- AI 問答：環境設了 Microsoft Foundry、Bedrock Mantle、Claude Platform on AWS、Google Cloud（Anthropic 代管）的切換變數，或 `ANTHROPIC_PROFILE`、`ANTHROPIC_FEDERATION_RULE_ID` 時，不再傳給 Claude，避免改走按量計費的服務。
- 紫微的農曆日期改與 lunar-python 一致：izthon 0.2.0 的農曆表在 1933、1954、1956、2033、2060 年有錯，出生於 1933-07-22–08-20、1954-11-25–12-24、1956-12-02–31、2033-08-25–2034-01-19、2060-04-30–05-29 的紫微命盤原本差一天（星曜位置不同），查詢這些日期的流月也錯；2033 年閏月由閏七月改為閏十一月。
- 每個系統的結果只有一個狀態（ok／partial／error），頁面頂端橫幅、圖表面板、側欄標示、下載按鈕標籤與 JSON 匯出都讀它。原本西洋時間主星失敗或高緯度宮位無解時，只有西洋面板有提示，匯出卻是 `partial`；現在頂端橫幅也會列出「西洋占星（時間主星）」之類的部分失敗。`destiny-report-v2` 的 partial 結果新增 `problems`（`houses`／`timing` → 原因）。`systems.py` 新增 `SystemStatus`、`system_status()`、`PART_LABELS`，`RenderContext.timing_error` 改為 `statuses`（#15）。
- 紫微：閏月十六日起（含閏月最後一天）23 時出生，命宮、身宮與按月安的星曜改取次月。原本引擎在晚子時不做閏月修正，同一張盤的子斗用次月、命宮用本月，兩者互相矛盾。現在程式以次日子時排盤；閏月十五日及之前、非閏月與其他時辰的結果不變，`lunar_date` 仍顯示實際出生日，流年、流月預測也一併套用（#17）。
- sdist 新增 `MANIFEST.in`，納入 `tests/fixtures/*.json`（含 `western_reference.json`）。從解開的 sdist 執行測試時，不再因缺少西洋參考資料而失敗（#4）。`PLAN.md` 與 `data/ephemeris/` 不會進入 sdist。
- AI 問答摘要：極圈內出生、西洋宮位算不出時，西洋占星段落附上「無法計算的部分」與原因，不再只送出 null 的上升與天頂（#26）。
- AI 問答摘要：還沒進入首個大限的幼兒，紫微段落改標「目前童限」，「目前大限」留空；原本把童限當成大限送給 AI，和頁面標示不一致。
- `OLLAMA_HOST` 沒寫連接埠時（例如 `0.0.0.0` 或 `192.168.1.5`）改用 11434。原本會連到 80 埠，偵測不到本機模型。連接埠打錯時顯示一般的連不上訊息，頁面不再出錯。
- AI 問答：判斷失敗原因時，改以工具在 JSON 輸出回報的錯誤為準。原本只要 stderr 有警告就會蓋掉真正的錯誤：ChatGPT 暫時無法更新憑證會被誤報成登入失效，憑證真的失效時可能不出現登入按鈕，「技術細節」也看不到用量上限等原因。

### Tests

- 新增 `tests/test_packaging.py`：檢查 `tests/fixtures/` 內每個檔案都被 `MANIFEST.in` 涵蓋、私人與大型檔案未被納入，並確認 wheel 的 `package-data` 仍為 `data/*.json`。測試不連網，只用標準庫。
- 新增 `tests/test_readme.py`：執行 `README.md` 內每個 ```python 區塊，把實際輸出與各 `print(...)` 下一行的 `# ` 註解逐行比對。README 的範例數字與引擎不一致時，測試會失敗。西洋範例在缺少 `swisseph` 或 `data/ephemeris/` 星曆檔時只跳過該區塊，其餘區塊照常執行。測試不連網、不寫檔（#6）。
- 新增 `tests/test_minimal_env.py`：用子行程模擬 `swisseph`、`streamlit` 無法匯入且網路被封鎖的環境，確認套件仍可匯入，八字、紫微、河洛能從排盤做到 SVG 與 JSON 匯出，並檢查西洋、吠陀、七政四餘在缺少依賴時回報提示安裝 `[western]` 的 `ValueError`，而不是當機。測試不連網、不寫檔，也不需要安裝 `pyswisseph`（#7）。
- 河洛理數天地數「只減一次」的規則定案，補上固定值測試與文件，出處標「原典未查證」，命盤結果與規則版本不變（#21）。
