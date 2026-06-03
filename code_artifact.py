import asyncio
import csv
import json
import os
import random
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

# 載入 .env 檔案（若存在），優先於系統環境變數
try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent / ".env")
except ImportError:
    pass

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
# 支援透過環境變數覆蓋，環境變數優先於預設值
# -----------------------------------------------------------------------------
CONFIG = {
    "origin": os.getenv("FLIGHT_ORIGIN", "TPE"),
    "destinations": os.getenv("FLIGHT_DESTINATIONS", "NRT,KIX,ICN").split(","),
    "start_date": os.getenv("FLIGHT_START_DATE", "2026-10-01"),
    "end_date": os.getenv("FLIGHT_END_DATE", "2026-10-20"),
    "stay_days": int(os.getenv("FLIGHT_STAY_DAYS", "5")),

    # 期望的航空公司清單 (逗號分隔，留空則不限制)
    "preferred_airlines": [
        a for a in os.getenv(
            "FLIGHT_PREFERRED_AIRLINES",
            "長榮航空,中華航空,星宇航空,國泰航空,日本航空,星宇"
        ).split(",") if a
    ],

    # 進階爬蟲設定
    "headless": os.getenv("FLIGHT_HEADLESS", "true").lower() == "true",
    "max_concurrent": int(os.getenv("FLIGHT_MAX_CONCURRENT", "1")),
    "delay_between_requests": tuple(
        int(x) for x in os.getenv("FLIGHT_DELAY_RANGE", "3,6").split(",")
    ),
    "output_dir": os.getenv("FLIGHT_OUTPUT_DIR", "./flight_reports"),
}

# -----------------------------------------------------------------------------
# 主程式類別
# -----------------------------------------------------------------------------
class GoogleFlightsTracker:
    def __init__(self, config):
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

            # 3. 時間範圍提取 (支援 08:45 – 15:30 或 下午3:30 – 晚上7:55 格式)
            time_match = re.search(
                r'(?:上午|下午|晚上|清晨)?(\d{1,2}:\d{2})\s*[–\-]\s*(?:上午|下午|晚上|清晨)?(\d{1,2}:\d{2})',
                text
            )
            dep_time, arr_time = time_match.groups() if time_match else ("未知", "未知")

            # 4. 飛行時間提取 (例如 3小時15分鐘)
            duration_match = re.search(r'(\d+\s*小時\s*(?:\d+\s*分鐘)?)', text)
            duration = duration_match.group(1) if duration_match else "未知"

            # 5. 航空公司提取
            # Google Flights 將時間拆成三行: "下午3:30" / "–" / "晚上7:55"，下一個非時間非破折行即為航空公司
            lines = [line.strip() for line in text.split('\n') if line.strip()]
            airline = "未知航空公司"
            standalone_time = re.compile(r'^(?:上午|下午|晚上|清晨)?\d{1,2}:\d{2}$')
            dash_only = re.compile(r'^[–\-]+$')
            for idx, line in enumerate(lines):
                if standalone_time.match(line):
                    for j in range(idx + 1, len(lines)):
                        if not dash_only.match(lines[j]) and not standalone_time.match(lines[j]):
                            airline = lines[j]
                            break
                    break

            # 6. 安全防護：如果提取出來的航空公司混入了其他文字，進行簡單清洗
            if "轉機" in airline or "直飛" in airline or "小時" in airline:
                airline = "聯營航班/其他"

            # 7. 航班編號提取 (如 BR 221, CI 105, JL 809；支援多個聯營編號)
            flight_number_matches = re.findall(r'\b([A-Z]{2})\s*(\d{3,4})\b', text)
            if flight_number_matches:
                flight_number = ", ".join(f"{code}{num}" for code, num in flight_number_matches)
            else:
                flight_number = "未知"

            return {
                "origin": origin,
                "destination": dest,
                "departure_date": dep_date,
                "return_date": ret_date,
                "price": price,
                "airline": airline,
                "flight_number": flight_number,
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
        
        # 建立獨立的瀏覽上下文，注入裝飾特徵防止阻擋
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
            # 前往網頁，設置合理的超時時間 (30秒)
            await page.goto(url, wait_until="domcontentloaded", timeout=45000)
            
            # 等待 Google Flights 核心航班列表元件渲染完成
            # 使用多種可能的選擇器確保相容性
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
            "price", "airline", "flight_number", "departure_time", "arrival_time", 
            "duration", "stops", "is_direct", "search_time", "booking_url"
        ]
        
        with open(csv_file, 'w', newline='', encoding='utf-8-sig') as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            for flight in flights:
                # 只寫入定義好的欄位，過濾多餘資料
                row = {k: flight[k] for k in fields if k in flight}
                writer.writerow(row)
                
        print(f"\n💾 報表儲存成功！")
        print(f"   - CSV 報表: {csv_file.resolve()}")
        print(f"   - JSON 資料: {json_file.resolve()}")

    def display_summary(self, flights):
        """在控制台顯示漂亮的排版與最划算機票總結"""
        if not flights:
            print("\n❌ 抱歉，在設定的條件下沒有找到符合期望航空公司的航班。")
            return
            
        print("\n" + "="*80)
        print(f" ✈️  機票搜尋完成！【最優惠機票 Top 10 排行榜】")
        print("="*80)
        
        if HAS_PANDAS:
            df = pd.DataFrame(flights).head(10)
            # 重命名欄位名稱使其更具可讀性
            display_cols = {
                "destination": "目的地",
                "departure_date": "去程日期",
                "return_date": "回程日期",
                "price": "價格 (TWD)",
                "airline": "航空公司",
                "flight_number": "航班編號",
                "departure_time": "出發",
                "duration": "航程時間",
                "stops": "轉機次數",
                "is_direct": "是否直飛"
            }
            # 轉換轉機次數顯示
            df["is_direct"] = df["is_direct"].map({True: "直飛", False: "需轉機"})
            df_display = df[list(display_cols.keys())].rename(columns=display_cols)
            print(df_display.to_string(index=False))
        else:
            # 備用純文字排版輸出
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
        
        # 啟動 Playwright
        async with async_playwright() as playwright:
            for dest in destinations:
                for dates in date_pairs:
                    dep_date = dates["departure"]
                    ret_date = dates["return"]
                    
                    # 抓取單一組合
                    flights = await self.scrape_route(playwright, origin, dest, dep_date, ret_date)
                    raw_all_flights.extend(flights)
                    
                    # 避免請求過快，加入隨機延遲
                    sleep_time = random.uniform(*self.config["delay_between_requests"])
                    await asyncio.sleep(sleep_time)
                    
        # 過濾與排序
        final_flights = self.filter_and_sort_results(raw_all_flights)
        
        # 儲存報告
        self.save_reports(final_flights)
        
        # 控制台顯示摘要
        self.display_summary(final_flights)


# -----------------------------------------------------------------------------
# 程式入口點（已修正 Jupyter / IPython 異步衝突錯誤）
# -----------------------------------------------------------------------------
if __name__ == "__main__":
    # 在 Windows 上，Playwright 推薦使用 ProactorEventLoop
    if sys.platform == 'win32':
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        
    tracker = GoogleFlightsTracker(CONFIG)
    
    # 解決 Jupyter/Colab 中 "asyncio.run() cannot be called from a running event loop" 的錯誤
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None

    if loop and loop.is_running():
        # 若在 Jupyter 環境中
        try:
            import nest_asyncio
            nest_asyncio.apply()
            # 透過 nest_asyncio 允許巢狀事件循環
            asyncio.run(tracker.run())
        except ImportError:
            print("\n⚠️ 偵測到您正在 Jupyter Notebook 或 Google Colab 中執行此程式。")
            print("請先在儲存格中執行以下安裝指令：")
            print("    !pip install nest_asyncio")
            print("\n安裝完畢後，請重新執行此程式碼。")
            print("（或者：您也可以直接在儲存格中改寫成直接 `await tracker.run()` 執行）")
    else:
        # 在標準 Python 終端機/腳本中，正常呼叫 asyncio.run()
        asyncio.run(tracker.run())