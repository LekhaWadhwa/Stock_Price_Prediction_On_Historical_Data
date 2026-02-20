import os
from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks
from sqlalchemy.orm import Session
from sqlalchemy import or_
from typing import List
import pandas as pd
import yfinance as yf
from datetime import datetime, timedelta
from ..db.database import get_db, SessionLocal
from ..db import models
from ..services import (
    prediction_service, technical_analysis_service, 
    data_ingestion_service, signal_service, 
    analysis_service, rl_agent_service, data_storage_service
)

router = APIRouter()

def run_full_eod_process_task():
    db = SessionLocal()
    try:
        data_ingestion_service.update_critical_daily_data(db)
        data_ingestion_service.update_market_wide_data_and_learn(db)
        analysis_service.train_all_analysis_models(db)
        rl_agent_service.train_all_rl_agents(db)
        prediction_service.update_predictions_for_market(db)
    finally:
        db.close()

def populate_and_train_new_asset_task(symbol: str, asset_type: models.AssetType):
    db = SessionLocal()
    try:
        data_ingestion_service.populate_and_train_new_asset(db, symbol, asset_type)
    finally:
        db.close()

@router.get("/market-status")
def get_market_status():
    now = datetime.now()
    is_weekend = now.weekday() >= 5
    is_time = 9 <= now.hour < 16
    if is_weekend:
        return {"status": "CLOSED", "message": "Market Closed (Weekend)"}
    elif is_time:
        return {"status": "LIVE", "message": "Market is Open"}
    else:
        return {"status": "CLOSED", "message": "Market Closed (After Hours)"}

@router.get("/search/stocks")
def search_stocks(query: str, db: Session = Depends(get_db)):
    if not query or len(query) < 2: return []
    stocks = db.query(models.StockMaster).filter(
        or_(
            models.StockMaster.symbol.ilike(f"{query.upper()}%"), 
            models.StockMaster.company_name.ilike(f"%{query}%")
        )
    ).limit(10).all()
    return [{"symbol": s.symbol, "name": s.company_name} for s in stocks]

@router.get("/details/{asset_type}/{symbol:path}")
def get_asset_details(asset_type: models.AssetType, symbol: str, db: Session = Depends(get_db)):
    symbol = symbol.strip().upper()
    df_hist = data_storage_service.get_historical_data(symbol, asset_type)
    
    if df_hist.empty:
        data_ingestion_service.populate_historical_data(db, symbol, asset_type)
        df_hist = data_storage_service.get_historical_data(symbol, asset_type)

    if df_hist.empty:
        raise HTTPException(status_code=404, detail=f"Data not found for {symbol}")

    current_price = float(df_hist.iloc[-1]['close'])
    prev_close = float(df_hist.iloc[-2]['close']) if len(df_hist) >= 2 else current_price
    change = current_price - prev_close
    p_change = (change / prev_close * 100) if prev_close != 0 else 0.0

    technicals = technical_analysis_service.get_technical_indicators(db, symbol)
    confidence = analysis_service.get_prediction_confidence(db, symbol)
    prediction_rec = db.query(models.Prediction).filter_by(symbol=symbol).order_by(models.Prediction.prediction_date.desc()).first()
    
    forecast_data = prediction_rec.multi_day_prediction if prediction_rec else []
    next_day_forecast = {}
    if prediction_rec:
        next_day_forecast = {
            "predicted_open": prediction_rec.predicted_open,
            "predicted_high": prediction_rec.predicted_high,
            "predicted_low": prediction_rec.predicted_low,
            "predicted_close": prediction_rec.predicted_close
        }

    temp_hist_df = df_hist.tail(30).reset_index()
    temp_details = {
        "historical_data": [{'ds': row['date'], 'y': row['close']} for _, row in temp_hist_df.iterrows()],
        "forecast_data": forecast_data
    }
    
    signals = signal_service.generate_signals(db, symbol, asset_type, temp_details, technicals, confidence)
    
    return {
        "symbol": symbol,
        "current_price": current_price,
        "prev_close": prev_close,
        "change": change,
        "p_change": p_change,
        "next_day_forecast": next_day_forecast,
        "signals": signals,
        "technicals": technicals,
        "todays_performance": analysis_service.get_todays_prediction_vs_actual(db, symbol, asset_type)
    }

@router.get("/predictions/{asset_type}/{symbol:path}")
def get_prediction_chart_data(asset_type: models.AssetType, symbol: str, db: Session = Depends(get_db)):
    symbol = symbol.strip().upper()
    data = prediction_service.get_chart_data_for_symbol(db, symbol, asset_type)
    if not data: 
        df = data_storage_service.get_historical_data(symbol, asset_type)
        if not df.empty:
            return {
                "historical_data": df.reset_index().to_dict(orient="records"),
                "forecast_data": [],
                "asset_type": asset_type.value
            }
        raise HTTPException(status_code=404, detail="No data")
    data["historical_data"] = data["historical_data"].reset_index().to_dict(orient="records")
    data["asset_type"] = asset_type.value
    return data

@router.get("/indices")
def get_market_indices():
    indices = {}
    for symbol in ["^NSEI", "^BSESN"]:
        try:
            ticker = yf.Ticker(symbol)
            hist = ticker.history(period="2d")
            if not hist.empty:
                curr = hist['Close'].iloc[-1]
                prev = hist['Close'].iloc[-2] if len(hist) > 1 else curr
                change = curr - prev
                indices[symbol] = {
                    "name": "NIFTY 50" if symbol == "^NSEI" else "SENSEX",
                    "value": curr, "change": change, "change_pct": (change/prev*100) if prev != 0 else 0
                }
        except: pass
    return indices

@router.get("/watchlist/")
def get_watchlist(db: Session = Depends(get_db)):
    items = db.query(models.WatchlistItem).all()
    results = []
    for item in items:
        df = data_storage_service.get_historical_data(item.symbol, item.asset_type)
        price = float(df.iloc[-1]['close']) if not df.empty else 0.0
        results.append({"symbol": item.symbol, "current_price": price})
    return results

@router.post("/watchlist/")
def add_to_track(symbol: str, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    symbol = symbol.upper().strip()
    if not symbol.endswith('.NS') and not symbol.startswith('^'):
        master = db.query(models.StockMaster).filter(models.StockMaster.symbol.ilike(f"{symbol}.NS")).first()
        if master:
            symbol = master.symbol
        else:
            symbol = f"{symbol}.NS"
        
    existing = db.query(models.WatchlistItem).filter_by(symbol=symbol).first()
    if existing: return {"message": "Already tracking"}
    
    item = models.WatchlistItem(symbol=symbol, asset_type=models.AssetType.STOCK)
    db.add(item)
    db.commit()
    background_tasks.add_task(populate_and_train_new_asset_task, item.symbol, item.asset_type)
    return {"message": f"Started tracking {symbol}"}

@router.delete("/watchlist/{symbol:path}")
def remove_from_track(symbol: str, db: Session = Depends(get_db)):
    symbol = symbol.upper().strip()
    if not symbol.endswith('.NS') and not symbol.startswith('^'):
        alt_symbol = f"{symbol}.NS"
    else:
        alt_symbol = symbol

    db.query(models.WatchlistItem).filter(
        or_(models.WatchlistItem.symbol == symbol, models.WatchlistItem.symbol == alt_symbol)
    ).delete(synchronize_session=False)
    db.commit()
    return {"message": "Removed from tracking"}

@router.post("/data/update-daily")
def trigger_update(background_tasks: BackgroundTasks):
    background_tasks.add_task(run_full_eod_process_task)
    return {"message": "Background analytics update started."}

@router.post("/data/update-master")
def trigger_master_update(background_tasks: BackgroundTasks):
    db = SessionLocal()
    try:
        data_ingestion_service.update_stock_master_list(db)
    finally:
        db.close()
    return {"message": "Master list updated."}

@router.get("/performance/prediction-errors/{symbol:path}")
def get_errors(symbol: str, db: Session = Depends(get_db)):
    symbol = symbol.strip().upper()
    errs = db.query(models.PredictionError).filter_by(symbol=symbol).all()
    return [{"date": e.date, "error_pct": e.error} for e in errs]

@router.get("/predictions/all")
def get_all_preds(db: Session = Depends(get_db)):
    return analysis_service.get_all_predictions(db)