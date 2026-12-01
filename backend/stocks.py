"""
stocks.py - Pre-Market Stock Brief using free public Yahoo Finance data.
"""

import math
from typing import Any
import yfinance as yf
from backend import config


def _finite_or_none(val: Any) -> float | None:
    try:
        num = float(val)
        return round(num, 2) if math.isfinite(num) else None
    except (TypeError, ValueError):
        return None


def get_market_brief(symbols: list[str] | None = None) -> dict[str, Any]:
    """Fetch latest price and daily change for configured symbols."""
    target_symbols = symbols or config.STOCK_SYMBOLS
    items: list[dict[str, Any]] = []

    for sym in target_symbols:
        try:
            ticker = yf.Ticker(sym)
            hist = ticker.history(period="5d")
            if not hist.empty and "Close" in hist:
                hist = hist.dropna(subset=["Close"])
            if hist.empty:
                items.append({"symbol": sym, "error": "No data returned"})
                continue

            latest = hist.iloc[-1]
            close = _finite_or_none(latest["Close"])
            if close is None:
                items.append({"symbol": sym, "error": "No valid price"})
                continue
            prev_close = _finite_or_none(hist.iloc[-2]["Close"]) if len(hist) >= 2 else close
            if prev_close is None:
                prev_close = close
            change = round(close - prev_close, 2)
            change_pct = round((change / prev_close * 100) if prev_close else 0.0, 2)

            items.append(
                {
                    "symbol": sym,
                    "price": close,
                    "change": change,
                    "change_pct": change_pct,
                    "high": _finite_or_none(latest.get("High")) or close,
                    "low": _finite_or_none(latest.get("Low")) or close,
                }
            )
        except Exception as exc:
            items.append({"symbol": sym, "error": str(exc)})

    return {"items": items}


def format_market_text(brief: dict[str, Any]) -> str:
    """Turn market data into a short spoken/readable summary."""
    lines = []
    for item in brief.get("items", []):
        if "error" in item:
            lines.append(f"{item['symbol']}: unavailable")
        else:
            sign = "+" if item["change"] >= 0 else ""
            lines.append(
                f"{item['symbol']}: {item['price']} ({sign}{item['change_pct']}%)"
            )
    return " | ".join(lines) if lines else "No market data available."
