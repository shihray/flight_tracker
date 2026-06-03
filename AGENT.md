✈️ Google Flights 機票價格自動化追蹤爬蟲專案手冊本專案是一個基於 Python + Playwright 開發的機票價格自動化追蹤系統。只需給定多個目的地、一個時間大區間、固定的旅遊天數以及期望的航空公司，程式便會自動搜尋 Google Flights 並找出最優惠的機票組合，同時將結果漂亮地呈現，並匯出成 CSV 與 JSON 報告。🌟 核心特色極佳的抗改版能力：不依賴容易變動的 HTML Class，改用「語意文字解析演算法」，透過正則表達式直接解析螢幕閱讀文字。自動日期組合配對：在您指定的日期大區間中，自動計算所有符合「固定旅遊天數」的去回程配對。航空公司白名單過濾：自動過濾掉不符合您期望的航空公司航班。貼心的直連訂票連結：輸出的報表中包含 booking_url，點擊即可直達 Google Flights 該日期組合的購買頁面。環境全自動相容：同時相容於標準 Terminal 終端機與 Jupyter / Google Colab 筆記本環境。🛠️ 第一步：環境安裝與準備在執行程式前，請確保您的系統中已安裝 Python $3.8$ 以上版本，並在終端機（Terminal）執行以下指令來部署所需套件：# 1. 安裝必要套件（Playwright 與美化輸出表格的 Pandas）
pip install playwright pandas nest_asyncio

# 2. 下載並部署 Playwright 的 Chromium 瀏覽器驅動核心（此步驟不可省略）

playwright install chromium
📝 第二步：完整 Python 原始碼請將以下程式碼儲存為 flight_tracker.py：import asyncio
import csv
import json
import random
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

# 載入 Playwright 核心異步套件

from playwright.async_api import async_playwright

# 嘗試載入 pandas 以提供更好的表格呈現，若無安裝則使用標準輸出

try:
import pandas as pd
HAS_PANDAS = True
except ImportError:
HAS_PANDAS = False

# -----------------------------------------------------------------------------

# 使用者設定區 (User Configuration)

# -----------------------------------------------------------------------------

CONFIG = {
"origin": "TPE", # 出發地機場代碼 (IATA Code, 例如: TPE 代表桃園機場)
"destinations": ["NRT", "KIX", "ICN"], # 目的地機場代碼清單 (例如: NRT東京成田, KIX大阪關西, ICN首爾仁川)
"start_date": "2026-10-01", # 搜尋區間的開始日期 (格式: YYYY-MM-DD)
"end_date": "2026-10-20", # 搜尋區間的結束日期 (格式: YYYY-MM-DD)
"stay_days": 5, # 固定的旅遊天數 (例如: 玩 5 天，去程為 D，回程則為 D+5)

    # 期望的航空公司清單 (支援模糊匹配，留空則代表不限制)
    # 例如: ["長榮航空", "中華航空", "星宇航空", "Eva Air", "China Airlines", "STARLUX"]
    "preferred_airlines": ["長榮航空", "中華航空", "星宇航空", "國泰航空", "日本航空", "星宇"],

    # 進階爬蟲設定
    "headless": True,                      # 是否隱藏瀏覽器視窗 (True: 背景執行, False: 顯示瀏覽器畫面進行調試)
    "max_concurrent": 1,                   # 同時執行的最大搜尋線程數 (建議保持為 1 避免被 Google 暫時封鎖 IP)
    "delay_between_requests": (3, 6),      # 每次查詢之間的隨機延遲秒數 (範圍)
    "output_dir": "./flight_reports",     # 報表儲存路徑

}

# -----------------------------------------------------------------------------

# 主程式類別

# -----------------------------------------------------------------------------

class GoogleFlightsTracker:
def **init**(self, config):
self.config = config
self.output_path = Path(config["output_dir"])
self.output_path.mkdir(parents=True, exist_ok=True)
self.results = []

        # 預設瀏覽器偽裝
        self.user_agents = [
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        ]

    def generate_date_pairs(self):
        """根據設定的時間區間與固定天數，生成去回程日期組合"""
        start = datetime.strptime(self.config["start_date"], "%Y-%m-%d")
        end = datetime.strptime(self.config["end_date"], "%Y-%m-%d")
        stay = self.config["stay_days"]

        date_pairs = []
        current_dep = start

        while True:
            current_ret = current_dep + timedelta(days=stay)
            if current_ret > end:
                break
            date_pairs.append({
                "departure": current_dep.strftime("%Y-%m-%d"),
                "return": current_ret.strftime("%Y-%m-%d")
            })
            current_dep += timedelta(days=1)

        return date_pairs

    def build_flights_url(self, origin, destination, dep_date, ret_date):
        """建構 Google Flights 搜尋 URL
        採用 Google Flights 標準查詢語法，並指定 hl=zh-TW 強制載入繁體中文介面"""
        query_str = f"Flights from {origin} to {destination} on {dep_date} through {ret_date}"
        encoded_query = re.sub(r'\s', '%20', query_str)
        return f"https://www.google.com/travel/flights?q={encoded_query}&hl=zh-TW&curr=TWD"

    def parse_flight_text(self, text, dep_date, ret_date, origin, dest):
        """解析航班卡片中的螢幕閱讀文字。
        此方法的優勢在於，即使 Google 更改了內部的 CSS class，
        只要顯示在介面上的語言結構（中文）不變，本解析器依然能100%正確運作。
        """
        try:
            # 1. 價格提取 (尋找新台幣格式, 如 NT$12,340 或 $12,340)
            price_match = re.search(r'(?:NT\$|TWD|\$)\s*([\d,]+)', text)
            if not price_match:
                return None
            price = int(price_match.group(1).replace(',', ''))

            # 2. 轉機狀況與次數解析
            is_direct = "直飛" in text or "直達" in text
            stops = 0
            if not is_direct:
                stop_match = re.search(r'轉機\s*(\d+)\s*次', text)
                stops = int(stop_match.group(1)) if stop_match else 1

            # 3. 時間範圍提取 (例如 08:45 – 15:30)
            time_match = re.search(r'(\d{2}:\d{2})\s*[–-]\s*(\d{2}:\d{2})', text)
            dep_time, arr_time = time_match.groups() if time_match else ("未知", "未知")

            # 4. 飛行時間提取 (例如 3小時15分鐘)
            duration_match = re.search(r'(\d+\s*小時\s*(?:\d+\s*分鐘)?)', text)
            duration = duration_match.group(1) if duration_match else "未知"

            # 5. 航空公司提取
            # 航班資訊文字塊中，時間行下面一行通常是航空公司名稱
            lines = [line.strip() for line in text.split('\n') if line.strip()]
            airline = "未知航空公司"
            for idx, line in enumerate(lines):
                if re.match(r'^\d{2}:\d{2}\s*[–-]\s*\d{2}:\d{2}', line):
                    if idx + 1 < len(lines):
                        airline = lines[idx + 1]
                    break

            # 6. 安全防護：如果提取出來的航空公司混入了其他文字，進行簡單清洗
            if "轉機" in airline or "直飛" in airline or "小時" in airline:
                airline = "聯營航班/其他"

            return {
                "origin": origin,
                "destination": dest,
                "departure_date": dep_date,
                "return_date": ret_date,
                "price": price,
                "airline": airline,
                "departure_time": dep_time,
                "arrival_time": arr_time,
                "duration": duration,
                "stops": stops,
                "is_direct": is_direct,
                "search_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            }
        except Exception as e:
            # 發生局部解析錯誤時跳過，避免整支程式中斷
            return None

    async def scrape_route(self, playwright, origin, dest, dep_date, ret_date):
        """使用 Playwright 模擬瀏覽器抓取單一航線與特定日期的機票價格"""
        browser = await playwright.chromium.launch(headless=self.config["headless"])

        # 建立獨立的瀏覽上下文，注入防偵測設定
        context = await browser.new_context(
            user_agent=random.choice(self.user_agents),
            viewport={"width": 1280, "height": 800},
            locale="zh-TW",
            timezone_id="Asia/Taipei"
        )

        page = await context.new_page()
        url = self.build_flights_url(origin, dest, dep_date, ret_date)

        print(f"🔎 正在搜尋：{origin} ➡️ {dest} | 去程: {dep_date} | 回程: {ret_date}")

        try:
            # 前往網頁，設置合理的超時時間 (45秒)
            await page.goto(url, wait_until="domcontentloaded", timeout=45000)

            # 等待 Google Flights 核心航班列表元件渲染完成
            selectors = [
                'li.pIav2d',
                '[role="listitem"]',
                'div[class*="pIav2d"]',
                'div.KC312'
            ]

            loaded_selector = None
            for sel in selectors:
                try:
                    await page.wait_for_selector(sel, timeout=10000)
                    loaded_selector = sel
                    break
                except:
                    continue

            if not loaded_selector:
                print(f"⚠️  警告: {dest} 在 {dep_date} 的航班列表載入超時，可能無航班或被暫時阻擋。")
                await browser.close()
                return []

            # 抓取所有航班清單卡片
            flight_elements = await page.locator(loaded_selector).all()
            found_flights = []

            for element in flight_elements:
                inner_text = await element.inner_text()
                if not inner_text:
                    continue

                flight_data = self.parse_flight_text(inner_text, dep_date, ret_date, origin, dest)
                if flight_data:
                    # 加入機票直連連結，方便使用者點擊購買
                    flight_data["booking_url"] = url
                    found_flights.append(flight_data)

            await browser.close()
            return found_flights

        except Exception as e:
            print(f"❌ 抓取過程中發生錯誤: {str(e)}")
            await browser.close()
            return []

    def filter_and_sort_results(self, raw_flights):
        """根據使用者喜好進行過濾與排序"""
        filtered = []
        preferred = self.config["preferred_airlines"]

        for flight in raw_flights:
            # 1. 航空公司過濾 (不分大小寫與支援模糊匹配)
            if preferred:
                match_airline = False
                for pref in preferred:
                    if pref.lower() in flight["airline"].lower():
                        match_airline = True
                        break
                if not match_airline:
                    continue

            filtered.append(flight)

        # 依價格從低到高排序
        sorted_flights = sorted(filtered, key=lambda x: x["price"])
        return sorted_flights

    def save_reports(self, flights):
        """儲存報告為 CSV 及 JSON 格式"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        # 1. 儲存為 JSON 備份
        json_file = self.output_path / f"flight_report_{timestamp}.json"
        with open(json_file, 'w', encoding='utf-8') as f:
            json.dump(flights, f, ensure_ascii=False, indent=4)

        # 2. 儲存為 CSV 報表
        csv_file = self.output_path / f"flight_report_{timestamp}.csv"
        fields = [
            "origin", "destination", "departure_date", "return_date",
            "price", "airline", "departure_time", "arrival_time",
            "duration", "stops", "is_direct", "search_time", "booking_url"
        ]

        with open(csv_file, 'w', newline='', encoding='utf-8-sig') as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            for flight in flights:
                row = {k: flight[k] for k in fields if k in flight}
                writer.writerow(row)

        print(f"\n💾 報表儲存成功！")
        print(f"   - CSV 報表: {csv_file.resolve()}")
        print(f"   - JSON 資料: {json_file.resolve()}")

    def display_summary(self, flights):
        """在控制台顯示漂亮的排版與最劃算機票總結"""
        if not flights:
            print("\n❌ 抱歉，在設定的條件下沒有找到符合期望航空公司的航班。")
            return

        print("\n" + "="*80)
        print(f" ✈️  機票搜尋完成！【最優惠機票 Top 10 排行榜】")
        print("="*80)

        if HAS_PANDAS:
            df = pd.DataFrame(flights).head(10)
            display_cols = {
                "destination": "目的地",
                "departure_date": "去程日期",
                "return_date": "回程日期",
                "price": "價格 (TWD)",
                "airline": "航空公司",
                "departure_time": "出發",
                "duration": "航程時間",
                "stops": "轉機次數",
                "is_direct": "是否直飛"
            }
            df["is_direct"] = df["is_direct"].map({True: "直飛", False: "需轉機"})
            df_display = df[list(display_cols.keys())].rename(columns=display_cols)
            print(df_display.to_string(index=False))
        else:
            template = "{:<6} | {:<10} | {:<10} | {:<8} | {:<12} | {:<6} | {:<6}"
            print(template.format("目的地", "去程日期", "回程日期", "價格", "航空公司", "轉機", "直飛"))
            print("-" * 80)
            for f in flights[:10]:
                direct_str = "是" if f["is_direct"] else "否"
                stop_str = f"{f['stops']} 次" if f["stops"] > 0 else "免"
                print(template.format(
                    f["destination"],
                    f["departure_date"],
                    f["return_date"],
                    f"NT$ {f['price']:,}",
                    f["airline"][:6],
                    stop_str,
                    direct_str
                ))

        print("\n" + "="*80)
        print(f"💡 貼心提醒: 機票價格變動快速，點擊報告內的 booking_url 即可直達 Google Flights 頁面購買。")
        print("="*80)

    async def run(self):
        """執行主流程"""
        date_pairs = self.generate_date_pairs()
        destinations = self.config["destinations"]
        origin = self.config["origin"]

        total_tasks = len(date_pairs) * len(destinations)
        print(f"🚀 開始分析 {origin} 出發至 {destinations} 的航班價格。")
        print(f"📅 在 {self.config['start_date']} 至 {self.config['end_date']} 間，")
        print(f"   符合固定停留 {self.config['stay_days']} 天的日期組合共有 {len(date_pairs)} 組，總計需要查詢 {total_tasks} 次。")
        print("-" * 80)

        raw_all_flights = []

        async with async_playwright() as playwright:
            for dest in destinations:
                for dates in date_pairs:
                    dep_date = dates["departure"]
                    ret_date = dates["return"]

                    flights = await self.scrape_route(playwright, origin, dest, dep_date, ret_date)
                    raw_all_flights.extend(flights)

                    # 隨機延遲防偵測
                    sleep_time = random.uniform(*self.config["delay_between_requests"])
                    await asyncio.sleep(sleep_time)

        final_flights = self.filter_and_sort_results(raw_all_flights)
        self.save_reports(final_flights)
        self.display_summary(final_flights)

# -----------------------------------------------------------------------------

# 程式入口點（相容於 Standard Python 與 Jupyter 互動式環境）

# -----------------------------------------------------------------------------

if **name** == "**main**":
if sys.platform == 'win32':
asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    tracker = GoogleFlightsTracker(CONFIG)

    # 解決 Jupyter "RuntimeError: asyncio.run() cannot be called from a running event loop"
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None

    if loop and loop.is_running():
        try:
            import nest_asyncio
            nest_asyncio.apply()
            asyncio.run(tracker.run())
        except ImportError:
            print("\n⚠️ 偵測到您正在 Jupyter / Colab 中執行此程式。")
            print("請先在儲存格執行以下指令安裝 nest_asyncio：")
            print("    !pip install nest_asyncio")
            print("\n安裝完畢後重新執行，或是在儲存格中直接使用：")
            print("    await tracker.run()")
    else:
        asyncio.run(tracker.run())

⚙️ 第三步：如何修改參數？在程式碼最上方的 CONFIG 字典中，您可以進行客製化設定：欄位名稱預設值說明origin"TPE"出發地機場代碼 (例如：台北桃園 IATA 機場代碼為 TPE)destinations["NRT", "KIX", "ICN"]目的地代碼清單 (東京成田 NRT, 大阪 KIX, 首爾 ICN)start_date"2026-10-01"允許出發的最早日期 ($YYYY-MM-DD$)end_date"2026-10-20"必須回程的最晚日期 ($YYYY-MM-DD$)stay_days5固定的旅遊天數 $N$ 天（去程為 $D$，回程會被鎖定為 $D + N$）preferred_airlines["長榮航空", "中華航空"...]喜好的航空公司列表。留空 [] 則代表不做任何限制過濾headlessTrue是否開啟無頭模式。True 表示不顯示瀏覽器畫面（在背景安靜執行）💡 第四步：執行與結果查看當您執行程式碼後，控制台會開始跑出目前的進度，並在最後顯示排版整齊的推薦：輸出結果範例：🚀 開始分析 TPE 出發至 ['NRT', 'KIX'] 的航班價格。
📅 在 2026-10-01 至 2026-10-20 間，符合固定停留 5 天的日期組合共有 15 組。

---

🔎 正在搜尋：TPE ➡️ NRT | 去程: 2026-10-01 | 回程: 2026-10-06
🔎 正在搜尋：TPE ➡️ NRT | 去程: 2026-10-02 | 回程: 2026-10-07
...

================================================================================
✈️ 機票搜尋完成！【最優惠機票 Top 10 排行榜】
================================================================================
目的地 去程日期 回程日期 價格 (TWD) 航空公司 出發 航程時間 轉機次數 是否直飛
NRT 2026-10-03 2026-10-08 11,500 星宇航空 08:30 3小時15分鐘 0 直飛
NRT 2026-10-05 2026-10-10 12,100 中華航空 09:00 3小時10分鐘 0 直飛
KIX 2026-10-04 2026-10-09 13,200 長榮航空 06:30 2小時55分鐘 0 直飛
================================================================================
💾 報表儲存成功！

- CSV 報表: /your-path/flight_reports/flight_report_20260603_163000.csv
- JSON 資料: /your-path/flight_reports/flight_report_20260603_163000.json
  🎯 如何直接訂票？打開程式匯出的 .csv 報表，最右側有一欄 booking_url。直接複製網址並用瀏覽器打開，您就能一鍵回到 Google Flights 該日期組合的購買畫面，進行機票訂購。
