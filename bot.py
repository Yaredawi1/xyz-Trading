import os
import asyncio
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes
import yfinance as yf
import requests
from datetime import datetime

# ─── CONFIG ───────────────────────────────────────────────────────────────────
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "8620810878:AAEysVzqg-kbLBDnRiW5SGt9HGe7Z4kiGaY")
NEWS_API_KEY    = os.getenv("NEWS_API_KEY",    "4f15795a6b43425a9c47d6ca5a2e3afb")

GOLD_SYMBOL = "GC=F"
OIL_SYMBOL  = "CL=F"

# ─── HELPERS ──────────────────────────────────────────────────────────────────
def get_history(symbol, period="3mo", interval="1d"):
    return yf.Ticker(symbol).history(period=period, interval=interval)

def calc_rsi(prices, period=14):
    delta = prices.diff()
    gain  = delta.where(delta > 0, 0).rolling(period).mean()
    loss  = (-delta.where(delta < 0, 0)).rolling(period).mean()
    rs    = gain / loss
    return 100 - (100 / (1 + rs))

def build_signals(rsi, sma20, sma50, price):
    lines = []
    if   rsi < 30: lines.append("🟢 RSI Oversold → BUY signal")
    elif rsi > 70: lines.append("🔴 RSI Overbought → SELL signal")
    else:          lines.append("🟡 RSI Neutral (no extreme reading)")

    if   price > sma20 > sma50: lines.append("🟢 Above SMA20 & SMA50 → Bullish trend")
    elif price < sma20 < sma50: lines.append("🔴 Below SMA20 & SMA50 → Bearish trend")
    else:                        lines.append("🟡 Mixed moving-average signals")

    score = lines[0][0] + lines[1][0]          # emoji combo
    if score.count("🟢") == 2:   overall = "✅ STRONG BUY"
    elif score.count("🔴") == 2: overall = "🚫 STRONG SELL"
    elif "🟢" in score:          overall = "📈 WEAK BUY"
    elif "🔴" in score:          overall = "📉 WEAK SELL"
    else:                         overall = "⏸️ HOLD / NEUTRAL"
    return lines, overall

def analyze(symbol, label):
    try:
        hist = get_history(symbol)
        if hist.empty:
            return f"❌ No data for {label}"

        close         = hist["Close"]
        cur           = close.iloc[-1]
        prev          = close.iloc[-2]
        d_chg         = cur - prev
        d_pct         = d_chg / prev * 100
        w_pct         = (cur - close.iloc[-6]) / close.iloc[-6] * 100 if len(close) >= 6 else 0
        rsi_val       = calc_rsi(close).iloc[-1]
        sma20         = close.rolling(20).mean().iloc[-1]
        sma50         = close.rolling(50).mean().iloc[-1]
        high52        = hist["High"].max()
        low52         = hist["Low"].min()
        vol_avg       = hist["Volume"].rolling(20).mean().iloc[-1]
        vol_cur       = hist["Volume"].iloc[-1]
        vol_note      = "🔥 High" if vol_cur > vol_avg * 1.5 else ("💤 Low" if vol_cur < vol_avg * 0.5 else "Normal")

        sig_lines, overall = build_signals(rsi_val, sma20, sma50, cur)
        icon = "🥇" if "Gold" in label else "🛢️"
        arrow = "▲" if d_chg >= 0 else "▼"
        color = "🟢" if d_chg >= 0 else "🔴"

        return (
            f"{icon} *{label.upper()} ANALYSIS*\n"
            f"━━━━━━━━━━━━━━━━━━━━\n\n"
            f"💰 *Price:* ${cur:,.2f}\n"
            f"{color} *Daily:* {arrow} ${abs(d_chg):.2f}  ({d_pct:+.2f}%)\n"
            f"📅 *Weekly:* {w_pct:+.2f}%\n\n"
            f"📊 *Technical Indicators*\n"
            f"• RSI (14): `{rsi_val:.1f}`\n"
            f"• SMA 20:  `${sma20:.2f}`\n"
            f"• SMA 50:  `${sma50:.2f}`\n"
            f"• Volume:   {vol_note}\n\n"
            f"📏 *52-Week Range*\n"
            f"• High: `${high52:,.2f}`\n"
            f"• Low:  `${low52:,.2f}`\n\n"
            f"📡 *Signals*\n"
            + "\n".join(f"• {s}" for s in sig_lines) +
            f"\n\n🎯 *Overall:* {overall}\n\n"
            f"🕐 _{datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC_"
        )
    except Exception as e:
        return f"❌ Error analyzing {label}: {e}"

def fetch_news(query, label):
    try:
        url = (
            f"https://newsapi.org/v2/everything"
            f"?q={query}&sortBy=publishedAt&pageSize=4&language=en"
            f"&apiKey={NEWS_API_KEY}"
        )
        data = requests.get(url, timeout=10).json()
        if data.get("status") != "ok" or not data.get("articles"):
            return f"📰 *{label} News* — No articles found right now."

        out = f"📰 *{label} News*\n━━━━━━━━━━━━━━━━━━━━\n\n"
        for i, a in enumerate(data["articles"][:4], 1):
            title  = a["title"][:75] + "…" if len(a["title"]) > 75 else a["title"]
            source = a["source"]["name"]
            date   = a["publishedAt"][:10]
            link   = a["url"]
            out   += f"*{i}. {title}*\n📌 {source}  ·  {date}\n🔗 [Read more]({link})\n\n"
        return out.strip()
    except Exception as e:
        return f"❌ News error: {e}"

# ─── KEYBOARDS ────────────────────────────────────────────────────────────────
MAIN_KB = InlineKeyboardMarkup([
    [InlineKeyboardButton("🥇 Gold",    callback_data="gold"),
     InlineKeyboardButton("🛢️ Oil",    callback_data="oil")],
    [InlineKeyboardButton("📡 Signals", callback_data="signals"),
     InlineKeyboardButton("📰 News",   callback_data="news")],
    [InlineKeyboardButton("🔔 Price Alerts", callback_data="alert_info")],
])

# ─── HANDLERS ─────────────────────────────────────────────────────────────────
async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 *Welcome to CommodityBot!*\n\n"
        "I track *Gold 🥇* and *Oil 🛢️* markets in real time.\n\n"
        "Pick an option below:",
        parse_mode="Markdown",
        reply_markup=MAIN_KB,
    )

async def cmd_gold(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    m = await update.message.reply_text("⏳ Fetching Gold data…")
    await m.edit_text(analyze(GOLD_SYMBOL, "Gold"), parse_mode="Markdown")

async def cmd_oil(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    m = await update.message.reply_text("⏳ Fetching Oil data…")
    await m.edit_text(analyze(OIL_SYMBOL, "Crude Oil"), parse_mode="Markdown")

async def cmd_signals(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    m = await update.message.reply_text("⏳ Calculating signals…")
    text = analyze(GOLD_SYMBOL, "Gold") + "\n\n" + "━"*20 + "\n\n" + analyze(OIL_SYMBOL, "Crude Oil")
    await m.edit_text(text, parse_mode="Markdown")

async def cmd_news(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    m = await update.message.reply_text("⏳ Fetching news…")
    text = (fetch_news("gold commodity market price", "Gold") + "\n\n" +
            "━"*20 + "\n\n" +
            fetch_news("crude oil market price", "Oil"))
    await m.edit_text(text, parse_mode="Markdown", disable_web_page_preview=True)

async def cmd_alert(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    args = ctx.args
    if len(args) < 3:
        await update.message.reply_text(
            "🔔 *Alert Usage:*\n\n"
            "`/alert gold above 2100`\n"
            "`/alert oil below 75`\n\n"
            "Checked every 15 minutes.",
            parse_mode="Markdown",
        )
        return

    commodity, direction = args[0].lower(), args[1].lower()
    try:    price = float(args[2])
    except: await update.message.reply_text("❌ Invalid price."); return

    if commodity not in ("gold","oil"):
        await update.message.reply_text("❌ Use `gold` or `oil`."); return
    if direction not in ("above","below"):
        await update.message.reply_text("❌ Use `above` or `below`."); return

    ctx.bot_data.setdefault("alerts", []).append({
        "chat_id": update.effective_chat.id,
        "commodity": commodity, "direction": direction, "price": price,
    })
    icon = "🥇" if commodity == "gold" else "🛢️"
    await update.message.reply_text(
        f"✅ Alert saved!\n\n{icon} *{commodity.title()}* {direction} *${price:,.2f}*\n\n"
        f"You'll be notified when triggered.",
        parse_mode="Markdown",
    )

async def cmd_myalerts(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    alerts = [a for a in ctx.bot_data.get("alerts",[])
              if a["chat_id"] == update.effective_chat.id]
    if not alerts:
        await update.message.reply_text("You have no active alerts. Use `/alert` to set one.", parse_mode="Markdown")
        return
    lines = ["🔔 *Your Active Alerts*\n"]
    for i, a in enumerate(alerts, 1):
        icon = "🥇" if a["commodity"]=="gold" else "🛢️"
        lines.append(f"{i}. {icon} {a['commodity'].title()} {a['direction']} ${a['price']:,.2f}")
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")

async def cmd_help(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🤖 *CommodityBot — Commands*\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "/start — Main menu\n"
        "/gold — Gold price & analysis\n"
        "/oil — Oil price & analysis\n"
        "/signals — Buy/Sell signals for both\n"
        "/news — Latest commodity news\n"
        "/alert gold above 2100 — Set alert\n"
        "/myalerts — View your alerts\n"
        "/help — This message\n\n"
        "📡 *Signal Logic*\n"
        "• RSI < 30 → Oversold (BUY)\n"
        "• RSI > 70 → Overbought (SELL)\n"
        "• Price > SMA20 > SMA50 → Bullish\n"
        "• Price < SMA20 < SMA50 → Bearish",
        parse_mode="Markdown",
    )

# ─── BUTTON CALLBACK ──────────────────────────────────────────────────────────
async def on_button(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    d = q.data

    if d == "gold":
        await q.edit_message_text("⏳ Fetching Gold data…")
        await q.edit_message_text(analyze(GOLD_SYMBOL, "Gold"), parse_mode="Markdown")
    elif d == "oil":
        await q.edit_message_text("⏳ Fetching Oil data…")
        await q.edit_message_text(analyze(OIL_SYMBOL, "Crude Oil"), parse_mode="Markdown")
    elif d == "signals":
        await q.edit_message_text("⏳ Calculating signals…")
        text = analyze(GOLD_SYMBOL, "Gold") + "\n\n" + "━"*20 + "\n\n" + analyze(OIL_SYMBOL, "Crude Oil")
        await q.edit_message_text(text, parse_mode="Markdown")
    elif d == "news":
        await q.edit_message_text("⏳ Fetching news…")
        text = (fetch_news("gold commodity market", "Gold") + "\n\n" + "━"*20 + "\n\n" +
                fetch_news("crude oil price market", "Oil"))
        await q.edit_message_text(text, parse_mode="Markdown", disable_web_page_preview=True)
    elif d == "alert_info":
        await q.edit_message_text(
            "🔔 *Set a Price Alert*\n\nSend a command like:\n"
            "`/alert gold above 2100`\n`/alert oil below 75`",
            parse_mode="Markdown",
        )

# ─── ALERT JOB (runs every 15 min) ────────────────────────────────────────────
async def check_alerts(ctx: ContextTypes.DEFAULT_TYPE):
    alerts   = ctx.bot_data.get("alerts", [])
    if not alerts: return

    prices = {}
    remaining = []
    for a in alerts:
        sym = GOLD_SYMBOL if a["commodity"] == "gold" else OIL_SYMBOL
        if sym not in prices:
            try:
                hist = yf.Ticker(sym).history(period="1d", interval="5m")
                prices[sym] = hist["Close"].iloc[-1]
            except:
                remaining.append(a); continue

        cur = prices[sym]
        hit = (a["direction"] == "above" and cur >= a["price"]) or \
              (a["direction"] == "below" and cur <= a["price"])
        if hit:
            icon = "🥇" if a["commodity"] == "gold" else "🛢️"
            try:
                await ctx.bot.send_message(
                    chat_id=a["chat_id"],
                    text=(f"🔔 *ALERT TRIGGERED!*\n\n"
                          f"{icon} *{a['commodity'].title()}* is now *${cur:,.2f}*\n"
                          f"Your condition: {a['direction']} ${a['price']:,.2f}\n\n"
                          f"✅ Alert removed."),
                    parse_mode="Markdown",
                )
            except: remaining.append(a)
        else:
            remaining.append(a)
    ctx.bot_data["alerts"] = remaining

# ─── MAIN ─────────────────────────────────────────────────────────────────────
def main():
    app = Application.builder().token(TELEGRAM_TOKEN).build()

    app.add_handler(CommandHandler("start",    cmd_start))
    app.add_handler(CommandHandler("gold",     cmd_gold))
    app.add_handler(CommandHandler("oil",      cmd_oil))
    app.add_handler(CommandHandler("signals",  cmd_signals))
    app.add_handler(CommandHandler("news",     cmd_news))
    app.add_handler(CommandHandler("alert",    cmd_alert))
    app.add_handler(CommandHandler("myalerts", cmd_myalerts))
    app.add_handler(CommandHandler("help",     cmd_help))
    app.add_handler(CallbackQueryHandler(on_button))

    app.job_queue.run_repeating(check_alerts, interval=900, first=30)

    print("🤖 CommodityBot is live! Press Ctrl+C to stop.")
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
