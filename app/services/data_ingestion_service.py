import requests
import pandas as pd
import yfinance as yf
from sqlalchemy.orm import Session
from sqlalchemy import func
from datetime import date, timedelta
from io import StringIO
import time
from ..db import models
from ..services import prediction_service, analysis_service, rl_agent_service, data_storage_service

NIFTY_500_URL = "https://archives.nseindia.com/content/indices/ind_nifty500list.csv"
INDICES_SYMBOLS = ["^NSEI", "^BSESN"]

def _yf_download_with_retry(tickers, period, retries=3, delay=3):
    for i in range(retries):
        try:
            data = yf.download(tickers, period=period, progress=False, auto_adjust=False)
            if not data.empty or len(tickers) == 1:
                return data
        except Exception as e:
            print(f"    -> yfinance download failed (attempt {i+1}/{retries}): {e}")
            if i < retries - 1:
                time.sleep(delay)
    return pd.DataFrame()

def populate_and_train_new_asset(db: Session, symbol: str, asset_type: models.AssetType):
    try:
        populate_historical_data(db, symbol, asset_type)
        prediction_service.get_daily_prediction(db, symbol, asset_type)
        analysis_service.train_save_anomaly_model(db, symbol, asset_type)
        if asset_type == models.AssetType.STOCK:
            analysis_service.train_save_price_target_model(db, symbol)
            rl_agent_service.train_rl_agent_for_stock(db, symbol)
    except Exception as e:
        print(f"--- FAILED processing new asset: {symbol}. Error: {e} ---")

def update_stock_master_list(db: Session):
    try:
        headers = {'User-Agent': 'Mozilla/5.0'}
        response = requests.get(NIFTY_500_URL, headers=headers, timeout=10)
        response.raise_for_status()
        df = pd.read_csv(StringIO(response.text))
        newly_added_symbols = []
        for _, row in df.iterrows():
            symbol = f"{row['Symbol']}.NS"
            exists = db.query(models.StockMaster).filter_by(symbol=symbol).first()
            if not exists:
                db.add(models.StockMaster(
                    symbol=symbol, 
                    company_name=row['Company Name'], 
                    industry=row['Industry'], 
                    sector=row['Industry'],
                    is_active=True
                ))
                newly_added_symbols.append(symbol)
        db.commit()
        print(f"Successfully added {len(newly_added_symbols)} stocks to Master List.")
        return {"added_count": len(newly_added_symbols), "new_symbols": newly_added_symbols}
    except Exception as e:
        print(f"ERROR updating stock master list: {e}")
        db.rollback()
        return {"added_count": 0, "new_symbols": []}

def update_critical_daily_data(db: Session):
    try:
        user_symbols_q = db.query(models.WatchlistItem.symbol).all()
        user_symbols = {s[0] for s in user_symbols_q if s[0]}
        stock_symbols = list(set([s for s in user_symbols if s.endswith('.NS')] + INDICES_SYMBOLS))
        if stock_symbols:
            _fetch_and_store_batch_stock_data(db, stock_symbols, period="5d")
    except Exception as e:
        print(f"CRITICAL ERROR in daily update: {e}")
        db.rollback()

def update_market_wide_data_and_learn(db: Session):
    market_stocks_q = db.query(models.StockMaster.symbol).filter(models.StockMaster.is_active == True).all()
    market_stock_symbols = [s[0] for s in market_stocks_q if s[0]]
    if market_stock_symbols:
        _fetch_and_store_batch_stock_data(db, market_stock_symbols, period="2y")

def populate_historical_data(db: Session, symbol: str, asset_type: models.AssetType):
    if asset_type == models.AssetType.STOCK:
        _fetch_and_store_batch_stock_data(db, [symbol], period="2y")

def _fetch_and_store_batch_stock_data(db: Session, symbols: list, period: str):
    if not symbols: return
    batch_size = 50
    for i in range(0, len(symbols), batch_size):
        batch = [s for s in symbols[i:i + batch_size] if s]
        if not batch: continue
        data = _yf_download_with_retry(batch, period=period)
        if data.empty: continue
        for symbol in batch:
            try:
                ticker_data = data.loc[:, (slice(None), symbol)] if len(batch) > 1 else data
                if len(batch) > 1: ticker_data.columns = ticker_data.columns.droplevel(1)
                ticker_data = ticker_data.dropna(subset=['Close'])
                if ticker_data.empty: continue
                ticker_data.index.name = 'date'
                ticker_data.rename(columns={'Open': 'open', 'High': 'high', 'Low': 'low', 'Close': 'close', 'Volume': 'volume'}, inplace=True)
                df_to_save = ticker_data[['open', 'high', 'low', 'close', 'volume']]
                data_storage_service.save_historical_data(df_to_save, symbol, models.AssetType.STOCK)
                latest_record = df_to_save.iloc[-1]
                _safely_update_price(db, symbol, models.AssetType.STOCK, latest_record.name.date(), float(latest_record['close']))
            except Exception: pass

def _safely_update_price(db: Session, symbol: str, asset_type: models.AssetType, date_val, price_val: float):
    try:
        existing = db.query(models.AssetCurrentPrice).filter_by(symbol=symbol).first()
        if existing:
            existing.date, existing.price = date_val, price_val
        else:
            db.add(models.AssetCurrentPrice(symbol=symbol, asset_type=asset_type, date=date_val, price=price_val))
        db.commit()
    except Exception:
        db.rollback()
        try:
            db.merge(models.AssetCurrentPrice(symbol=symbol, asset_type=asset_type, date=date_val, price=price_val))
            db.commit()
        except Exception: db.rollback()