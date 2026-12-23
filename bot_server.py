import yfinance as yf
import pandas as pd
import requests
import os, json
from datetime import datetime, time
import pytz

# --- PUT YOUR DETAILS HERE (same as before) ---
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN" , "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID" , "")
# ----------------------------------------------

LONDON = pytz.timezone("Europe/London")
STATE_FILE = "bot_state.json"
KILL_FILE = "KILL_SWITCH.txt"

def send(msg):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    requests.post(url, data={"chat_id": TELEGRAM_CHAT_ID, "text": msg}, timeout=15)

def load_state():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except FileNotFoundError:
        return {"date": str(datetime.now(pytz.timezone("Europe/London")).date()), "count": 0}

def save_state(s):
    with open(STATE_FILE, "w") as f: json.dump(s, f)

def main():
    now = datetime.now(LONDON)
    today = now.strftime("%Y-%m-%d")

    # Kill-switch
    if os.path.exists(KILL_FILE):
        return

    if now.weekday() >= 5:
        return   
    t = now.time()
    in_morning = time(8, 0) <= t <= time(10, 30)
    in_afternoon = time(14, 30) <= t <= time(16, 30)
    if not (in_morning or in_afternoon):
        return
    # UK CPI mornings: stand aside, 07:00 release makes 8-10:30 messy
    UK_CPI_2027 = {"2027-01-20", "2027-02-17", "2027-03-24", "2027-04-21", "2027-05-19", "2027-06-16", "2027-07-21", "2027-08-18", "2027-09-15", "2027-10-20", "2027-11-17", "2027-12-15"}
       if today in UK_CPI_2027:
        send("UK CPI day - standing aside today")
        return

    if today in FED_NEXT_DAY_2027:
        send("Fed meeting was yesterday - normal running today, stay alert")
        
    state = load_state()
    if state.get("date") != today:
        state = {"date": today, "count": 0}
    if state["count"] >= 3:
        return
    assets = [("GC=F", "GOLD", 12, 24, "0.83"), ("ES=F", "S&P 500", 20, 40, "0.50")]
    for ticker, label, stop_pts, target_pts, size in assets:
        if state["count"] >= 3:
            break
        

            # Get Gold data
        df = yf.download(ticker, period="1y" , interval="1d" , progress=False)
        if df is None or len(df) < 60:
            continue
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df = df.dropna()
    
        df_h1 = yf.download(ticker, period="10d", interval="1h", progress=False, auto_adjust=True)
        if isinstance(df_h1.columns, pd.MultiIndex):
            df_h1.columns = df_h1.columns.get_level_values(0)
        df_h1 = df_h1.dropna()
        df_h1["EMA50"] = df_h1["Close"].ewm(span=50).mean()
        trend_up = df_h1["Close"].iloc[-1] > df_h1["EMA50"].iloc[-1]
    
        df["EMA20"] = df["Close"].ewm(span=20).mean()
        # RSI 14
        delta = df["Close"].diff()
        gain = delta.where(delta > 0, 0).rolling(14).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
        rs = gain / loss
        df["RSI"] = 100 - (100 / (1 + rs))
    
        last = df.iloc[-1]
        prev = df.iloc[-2]
        price = float(last["Close"])
        ema20 = float(last["EMA20"])
        rsi = float(last["RSI"])
        # HTF bias: H1 close vs H1 EMA20
        htf = yf.download("GC=F", period="5d", interval="1h", progress=False, auto_adjust=True)
        if isinstance(htf.columns, pd.MultiIndex):
            htf.columns = htf.columns.get_level_values(0)
        htf = htf.dropna()
        htf_ema20 = htf["Close"].ewm(span=20, adjust=False).mean()
        htf_up = float(htf["Close"].iloc[-1]) > float(htf_ema20.iloc[-1])
        htf_bias = "UP" if htf_up else "DOWN"
        # Pullback setup: price near EMA20 + RSI not overbought/oversold
        signal = None
        if trend_up and htf_up and abs(price - ema20) / ema20 < 0.0015 and 40 < rsi < 65:
            signal = "LONG"
        elif not trend_up and not htf_up and abs(price - ema20) / ema20 < 0.0015 and 35 < rsi < 60:
            signal = "SHORT"
    
        if not signal:
            send(f"Checked {label} - no pullback setup yet, bot is alive\nPrice: {price:.2f} | EMA20: {ema20:.2f} | RSI 15m: {rsi:.1f}")
            continue
    
        state["count"] += 1
        save_state(state)
    
        if signal == "LONG":
            stop = price - stop_pts
            target = price + target_pts
        else:
            stop = price + stop_pts
            target = price - target_pts
    
        msg = (
            f"{label} SIGNAL\n\nPULLBACK SETUP #{state['count']}/3\n"
            f"Price: {price:.2f}\n"
            f"Stop: {stop:.2f} ({stop_pts} pts)\n"
            f"Target: {target:.2f} ({target_pts} pts)\n"
            f"Size for £10 risk: {size}\n"
            f"Trend 1H: {'UP' if trend_up else 'DOWN'} | RSI 15m: {rsi:.1f}\n"
            f"Check IG demo, place manually. Max 3/day."
        )
        send(msg)

if __name__ == "__main__":
    main()
