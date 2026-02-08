# main.py
import os
import time

from dotenv import load_dotenv
import requests

from app.models import init_db
from app.binance_client import BinanceFuturesDataClient
from app.services.state_store import StateStore
from app.services.regime_engine import RegimeEngine, MarketMode

from app.services.entry_engine import EntryEngine, EntrySide
from app.services.position_manager import PositionManager
from app.services.pnl_updater import PnLUpdater


# =========================
# Utils
# =========================

def parse_symbols(raw: str) -> list[str]:
    parts = [s.strip().upper() for s in raw.split(",")]
    return [s for s in parts if s]


def tg_send(token: str, chat_id: str, text: str) -> None:
    if not token or not chat_id:
        return
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        resp = requests.post(
            url,
            json={
                "chat_id": chat_id,
                "text": text,
                "disable_web_page_preview": True,
            },
            timeout=10,
        )
        if resp.status_code != 200:
            print(f"[Telegram] sendMessage failed status={resp.status_code} body={resp.text[:200]}")
    except Exception as e:
        print(f"[Telegram] error: {e}")


# =========================
# Main system
# =========================

def start_system():
    load_dotenv()
    init_db()

    api_key = os.getenv("BINANCE_API_KEY", "")
    api_secret = os.getenv("BINANCE_API_SECRET", "")
    testnet = os.getenv("BINANCE_TESTNET", "false").lower() == "true"

    tg_token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    tg_chat_id = os.getenv("TELEGRAM_CHAT_ID", "")

    symbols_raw = os.getenv(
        "SYMBOLS",
        "BTCUSDT,ETHUSDT,SOLUSDT,TAOUSDT,ASRUSDT,MEUSDT",
    )
    symbols = parse_symbols(symbols_raw)

    trend_confirm_loops = int(os.getenv("TREND_CONFIRM_LOOPS", "15"))
    system_sleep = int(os.getenv("SYSTEM_LOOP_SLEEP", "60"))
    symbol_sleep = float(os.getenv("SYMBOL_LOOP_SLEEP", "0.2"))

    entry_notional = float(os.getenv("ENTRY_NOTIONAL", "100"))
    entry_leverage = float(os.getenv("ENTRY_LEVERAGE", "1"))

    pnl_updater = PnLUpdater(timeframe_price="15m")
    pnl_every_sec = int(os.getenv("PNL_UPDATE_EVERY_SEC", "15"))
    last_pnl_ts = 0

    if not api_key or not api_secret:
        raise RuntimeError("Missing BINANCE_API_KEY / BINANCE_API_SECRET")

    client = BinanceFuturesDataClient(
        api_key=api_key,
        api_secret=api_secret,
        testnet=testnet,
    )

    store = StateStore()

    regime_engines = [
        RegimeEngine(data_client=client, state_store=store, symbol=s)
        for s in symbols
    ]

    entry_engine = EntryEngine()
    position_manager = PositionManager()

    print(f"[System] symbols={symbols} testnet={testnet}")
    print(
        f"[Config] trend_confirm_loops={trend_confirm_loops}, "
        f"system_sleep={system_sleep}s, symbol_sleep={symbol_sleep}s"
    )

    # =========================
    # Loop
    # =========================

    while True:
        for eng in regime_engines:
            try:
                # ===== REGIME =====
                prev_mode = store.get_state(f"market_mode:{eng.symbol}")

                res = eng.evaluate()
                eng.persist(res)

                print(f"[Regime] {eng.symbol} mode={res.mode.value}")

                # ===== TREND CONFIRM =====
                count_key = f"trend_count:{eng.symbol}"
                last_key = f"trend_last_mode:{eng.symbol}"

                last_mode = store.get_state(last_key)
                count = int(store.get_state(count_key) or 0)

                trend_confirmed = False

                if res.mode in (MarketMode.TREND_UP, MarketMode.TREND_DOWN):
                    if last_mode == res.mode.value:
                        count += 1
                    else:
                        count = 1
                        store.set_state(last_key, res.mode.value)

                    store.set_state(count_key, str(count))
                    trend_confirmed = count >= trend_confirm_loops
                else:
                    store.set_state(count_key, "0")
                    store.set_state(last_key, "")
                    count = 0

                print(
                    f"[TrendConfirm] {eng.symbol} "
                    f"{count}/{trend_confirm_loops} confirmed={trend_confirmed}"
                )

                # ===== TELEGRAM =====
                if prev_mode != res.mode.value and res.mode != MarketMode.SIDEWAY:
                    tg_send(
                        tg_token,
                        tg_chat_id,
                        (
                            f"[TREND DETECTED]\n"
                            f"{eng.symbol}\n"
                            f"{prev_mode} → {res.mode.value}\n"
                            f"confirmed: {trend_confirmed}\n"
                            f"time: {time.strftime('%Y-%m-%d %H:%M:%S')}"
                        ),
                    )

                # ===== ENTRY =====
                if not trend_confirmed:
                    continue

                # lấy candles 15m để entry
                kl_15 = client.klines_15m(eng.symbol, limit=200)
                candles_15m = entry_engine.__class__.__module__  # placeholder
                # đúng cách:
                from app.services.trend_structure_detector import TrendStructureDetector
                candles_15m = TrendStructureDetector.from_binance_klines(kl_15)

                side = (
                    EntrySide.LONG
                    if res.mode == MarketMode.TREND_UP
                    else EntrySide.SHORT
                )

                signal = entry_engine.generate(
                    symbol=eng.symbol,
                    side=side,
                    candles_15m=candles_15m,
                    context=res.debug,
                )

                if not signal.allowed:
                    continue

                opened = position_manager.open_position(
                    symbol=eng.symbol,
                    side=signal.side.value,
                    strategy="trend_pullback",
                    regime=res.mode.value,
                    timeframe="15m",
                    entry_price=signal.params["entry_price"],
                    stop_loss=None,
                    take_profit=None,
                    notional_value=entry_notional,
                    leverage=entry_leverage,
                )

                if opened:
                    tg_send(
                        tg_token,
                        tg_chat_id,
                        (
                            f"[PAPER ENTRY]\n"
                            f"{eng.symbol} {signal.side.value}\n"
                            f"price: {signal.params['entry_price']}\n"
                            f"conf: {signal.confidence:.2f}"
                        ),
                    )

            except Exception as e:
                store.log(
                    level="ERROR",
                    source="MainLoop",
                    message=f"[{eng.symbol}] error: {e}",
                    context={},
                )

            now = int(time.time())
            if now - last_pnl_ts >= pnl_every_sec:
                try:
                    pnl_updater.update_all(client)
                    print("[PnLUpdater] updated positions + account_snapshot")
                except Exception as e:
                    store.log(level="ERROR", source="PnLUpdater", message=f"update_all error: {e}", context={})
                last_pnl_ts = now


            time.sleep(symbol_sleep)

        time.sleep(system_sleep)


if __name__ == "__main__":
    start_system()
