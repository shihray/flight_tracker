# ✈️ Google Flights 機票價格自動化追蹤爬蟲

> 基於 **Python + Playwright** 開發的機票價格追蹤系統。  
> 自動搜尋 Google Flights，找出最優惠的來回機票組合，並匯出 CSV / JSON 報告。

---

## 目錄

- [功能特色](#功能特色)
- [系統需求](#系統需求)
- [快速開始](#快速開始)
- [設定參數說明](#設定參數說明)
- [執行方式](#執行方式)
- [輸出報告格式](#輸出報告格式)
- [常見問題 FAQ](#常見問題-faq)
- [注意事項](#注意事項)

---

## 功能特色

| 功能                | 說明                                                                |
| ------------------- | ------------------------------------------------------------------- |
| 🧠 **語意解析**     | 不依賴 HTML Class，改用正則表達式解析螢幕閱讀文字，具備高抗改版能力 |
| 📅 **自動日期配對** | 在指定日期區間內，自動計算所有符合固定旅遊天數的去回程日期組合      |
| 🛫 **多目的地支援** | 一次設定多個目的地，批次掃描最佳票價                                |
| ✅ **航空公司過濾** | 支援模糊匹配的白名單過濾，精準篩選偏好航空公司                      |
| 🔗 **一鍵訂票連結** | 報告內含 `booking_url`，可直達 Google Flights 對應搜尋頁面          |
| 💻 **環境全相容**   | 支援標準 Terminal 與 Jupyter / Google Colab 互動式環境              |
| 📊 **雙格式報告**   | 同時輸出 CSV（可用 Excel 開啟）與 JSON（供程式二次利用）            |

---

## 系統需求

- **Python** 3.8 以上
- **作業系統**：Windows / macOS / Linux

---

## 快速開始

### 第一步：安裝必要套件

```bash
pip install playwright pandas nest_asyncio
```

### 第二步：下載 Chromium 瀏覽器驅動

```bash
playwright install chromium
```

> ⚠️ 此步驟為必要項目，跳過將導致程式無法執行。

### 第三步：執行程式

```bash
python code_artifact.py
```

---

## 設定參數說明

開啟 `code_artifact.py`，在頂部找到 `CONFIG` 字典進行修改：

```python
CONFIG = {
    "origin": "TPE",
    "destinations": ["NRT", "KIX", "ICN"],
    "start_date": "2026-10-01",
    "end_date": "2026-10-20",
    "stay_days": 5,
    "preferred_airlines": ["長榮航空", "中華航空", "星宇航空"],
    "headless": True,
    "max_concurrent": 1,
    "delay_between_requests": (3, 6),
    "output_dir": "./flight_reports",
}
```

### 參數詳細說明

| 參數                     | 預設值                  | 說明                                                                                   |
| ------------------------ | ----------------------- | -------------------------------------------------------------------------------------- |
| `origin`                 | `"TPE"`                 | 出發地 [IATA 機場代碼](https://zh.wikipedia.org/wiki/IATA机场代码)（台北桃園 = `TPE`） |
| `destinations`           | `["NRT", "KIX", "ICN"]` | 目的地代碼清單（可加入任意數量）                                                       |
| `start_date`             | `"2026-10-01"`          | 搜尋區間的最早出發日期（格式：`YYYY-MM-DD`）                                           |
| `end_date`               | `"2026-10-20"`          | 搜尋區間的最晚回程日期（格式：`YYYY-MM-DD`）                                           |
| `stay_days`              | `5`                     | 固定旅遊天數 $N$。去程日期為 $D$，回程自動鎖定為 $D + N$                               |
| `preferred_airlines`     | `["長榮航空", ...]`     | 喜好航空公司白名單（支援模糊匹配，留空 `[]` 則不限制）                                 |
| `headless`               | `True`                  | `True`：背景靜默執行 / `False`：顯示瀏覽器畫面（適合除錯）                             |
| `max_concurrent`         | `1`                     | 最大並發查詢數（建議保持為 `1`，避免觸發 Google 速率限制）                             |
| `delay_between_requests` | `(3, 6)`                | 每次查詢之間的隨機等待秒數範圍（單位：秒）                                             |
| `output_dir`             | `"./flight_reports"`    | 報告輸出資料夾路徑（不存在時自動建立）                                                 |

### 常用機場 IATA 代碼參考

| 城市   | 機場         | IATA 代碼 |
| ------ | ------------ | --------- |
| 台北   | 桃園國際機場 | `TPE`     |
| 東京   | 成田國際機場 | `NRT`     |
| 東京   | 羽田國際機場 | `HND`     |
| 大阪   | 關西國際機場 | `KIX`     |
| 首爾   | 仁川國際機場 | `ICN`     |
| 香港   | 香港國際機場 | `HKG`     |
| 新加坡 | 樟宜機場     | `SIN`     |
| 曼谷   | 素萬那普機場 | `BKK`     |

---

## 執行方式

### 標準終端機執行

```bash
cd /path/to/flight_tracker
python code_artifact.py
```

### Jupyter Notebook / Google Colab 執行

在儲存格內先安裝 `nest_asyncio`：

```python
!pip install nest_asyncio
```

接著直接執行程式（程式已內建自動偵測 Jupyter 環境）：

```python
exec(open("code_artifact.py").read())
```

或在最後一個儲存格直接呼叫：

```python
await tracker.run()
```

### 執行過程範例輸出

```
🚀 開始分析 TPE 出發至 ['NRT', 'KIX', 'ICN'] 的航班價格。
📅 在 2026-10-01 至 2026-10-20 間，
   符合固定停留 5 天的日期組合共有 15 組，總計需要查詢 45 次。
────────────────────────────────────────────────────────────────────────────────
🔎 正在搜尋：TPE ➡️ NRT | 去程: 2026-10-01 | 回程: 2026-10-06
🔎 正在搜尋：TPE ➡️ NRT | 去程: 2026-10-02 | 回程: 2026-10-07
...
💾 報表儲存成功！
   - CSV 報表: /path/to/flight_reports/flight_report_20260603_163000.csv
   - JSON 資料: /path/to/flight_reports/flight_report_20260603_163000.json

================================================================================
 ✈️  機票搜尋完成！【最優惠機票 Top 10 排行榜】
================================================================================
 目的地   去程日期    回程日期   價格 (TWD)   航空公司   出發   航程時間   轉機次數 是否直飛
    NRT 2026-10-03 2026-10-08      11,500    星宇航空  08:30  3小時15分鐘        0     直飛
    NRT 2026-10-05 2026-10-10      12,100    中華航空  09:00  3小時10分鐘        0     直飛
    KIX 2026-10-04 2026-10-09      13,200    長榮航空  06:30  2小時55分鐘        0     直飛
================================================================================
```

---

## 輸出報告格式

程式執行完畢後，報告會存放於 `output_dir` 設定的資料夾（預設 `./flight_reports/`）。

### CSV 報表欄位說明

| 欄位名稱         | 說明                         |
| ---------------- | ---------------------------- |
| `origin`         | 出發地機場代碼               |
| `destination`    | 目的地機場代碼               |
| `departure_date` | 去程日期                     |
| `return_date`    | 回程日期                     |
| `price`          | 票價（新台幣 TWD）           |
| `airline`        | 航空公司名稱                 |
| `departure_time` | 去程出發時間                 |
| `arrival_time`   | 去程抵達時間                 |
| `duration`       | 飛行時間                     |
| `stops`          | 轉機次數                     |
| `is_direct`      | 是否直飛（`True` / `False`） |
| `search_time`    | 資料擷取時間戳記             |
| `booking_url`    | Google Flights 直達訂票連結  |

### 一鍵訂票

打開 `.csv` 報表，找到最右側的 `booking_url` 欄位，複製網址至瀏覽器即可直達 Google Flights 對應日期組合的搜尋結果頁面。

---

## 常見問題 FAQ

**Q：執行後顯示「航班列表載入超時」是什麼原因？**

> 可能原因：
>
> 1. Google 暫時封鎖了 IP（常見於短時間大量查詢），建議增大 `delay_between_requests` 的值。
> 2. 網路連線不穩定，可嘗試將 `headless` 設為 `False` 觀察瀏覽器實際行為。
> 3. 所查詢的日期無直飛航班，Google Flights 未顯示結果。

**Q：結果清單是空的，沒有任何航班？**

> 請確認 `preferred_airlines` 的名稱是否與 Google Flights 顯示的航空公司名稱相符。可先將 `preferred_airlines` 設為空清單 `[]` 執行一次，確認確實有抓取到資料後再啟用過濾。

**Q：在 Jupyter 中出現 `RuntimeError: asyncio.run() cannot be called from a running event loop`？**

> 程式已內建處理邏輯，執行前請確保已安裝 `nest_asyncio`：
>
> ```bash
> pip install nest_asyncio
> ```

**Q：如何調試爬蟲是否正常運作？**

> 將 `headless` 改為 `False`，程式執行時會彈出 Chromium 瀏覽器視窗，可直接觀察頁面載入與互動狀況。

**Q：Windows 上執行出現 Event Loop 相關錯誤？**

> 程式已內建 Windows 相容處理（`WindowsSelectorEventLoopPolicy`），若仍有問題請確認 Python 版本為 3.8+。

---

## 注意事項

- 本程式僅供**個人研究與學習用途**，請勿用於商業爬蟲服務。
- Google Flights 的頁面結構可能隨時更新，若長時間無法抓取，請檢查 `scrape_route` 方法中的 CSS 選擇器是否需要更新。
- 建議 `max_concurrent` 保持為 `1`，避免因並發請求過多導致 IP 被暫時封鎖。
- 機票價格即時變動，查詢結果僅供參考，實際訂票請以 Google Flights 頁面顯示的價格為準。

---

## 專案結構

```
flight_tracker/
├── code_artifact.py    # 主程式（含設定區與爬蟲邏輯）
├── AGENT.md            # 專案說明文件（原始版本）
├── README.md           # 本操作手冊
└── flight_reports/     # 輸出報告資料夾（執行後自動建立）
    ├── flight_report_YYYYMMDD_HHmmss.csv
    └── flight_report_YYYYMMDD_HHmmss.json
```
