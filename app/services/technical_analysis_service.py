import pandas as pd
import pandas_ta as ta
from sqlalchemy.orm import Session
from ..db import models
from ..services import data_storage_service

def _get_nifty_volatility(db: Session):
    try:
        nifty_data = data_storage_service.get_historical_data("^NSEI", models.AssetType.STOCK)
        if len(nifty_data) < 20:
            return 2.0
        nifty_data = nifty_data[~nifty_data.index.duplicated(keep='last')]
        nifty_data = nifty_data.rename(columns={'close': 'Close', 'high': 'High', 'low': 'Low'})
        nifty_data.ta.atr(append=True)
        latest_atr_pct = nifty_data.iloc[-1].get("ATRr_14")
        return latest_atr_pct if pd.notna(latest_atr_pct) else 2.0
    except Exception:
        return 2.0

def get_technical_indicators(db: Session, symbol: str):
    try:
        data = data_storage_service.get_historical_data(symbol, models.AssetType.STOCK)
        if len(data) < 50: 
            return {}
        data = data[~data.index.duplicated(keep='last')]
        data = data.rename(columns={
            'open': 'Open', 'high': 'High', 'low': 'Low', 'close': 'Close', 'volume': 'Volume'
        })
        data.ta.rsi(append=True)
        data.ta.macd(append=True)
        data.ta.bbands(append=True)
        data.ta.ema(length=20, append=True)
        data.ta.ema(length=50, append=True)
        data.ta.adx(append=True)
        data.ta.atr(append=True)
        data.ta.obv(append=True)
        latest_indicators = data.iloc[-1]
        indicators = {
            "rsi": latest_indicators.get("RSI_14"),
            "macd": latest_indicators.get("MACD_12_26_9"),
            "ema_20": latest_indicators.get("EMA_20"),
            "ema_50": latest_indicators.get("EMA_50"),
            "adx": latest_indicators.get("ADX_14"),
            "atr_pct": latest_indicators.get("ATRr_14"),
        }
        if "BBL_20_2.0" in latest_indicators and pd.notna(latest_indicators["BBL_20_2.0"]):
            indicators["bb_lower"] = latest_indicators["BBL_20_2.0"]
            indicators["bb_upper"] = latest_indicators["BBU_20_2.0"]
        if "OBV" in data.columns and len(data) > 5:
            obv_series = data["OBV"]
            prev_obv = obv_series.iloc[-6]
            if prev_obv and prev_obv != 0:
                indicators["obv_5d_pct_change"] = ((latest_indicators["OBV"] - prev_obv) / abs(prev_obv)) * 100
            else:
                indicators["obv_5d_pct_change"] = 0.0
        if symbol != "^NSEI":
            indicators["nifty_atr_pct"] = _get_nifty_volatility(db)
        return {k: v for k, v in indicators.items() if v is not None and pd.notna(v)}
    except Exception:
        return {}