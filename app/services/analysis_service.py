import pandas as pd
import numpy as np
import joblib
import os
import time
import xgboost as xgb
from sqlalchemy.orm import Session
from sqlalchemy import func, desc
from sklearn.ensemble import IsolationForest
from datetime import date
import pandas_ta as ta
from ..db import models
from ..services import data_storage_service, technical_analysis_service

MODEL_SAVE_DIR = "trained_models"
os.makedirs(MODEL_SAVE_DIR, exist_ok=True)

def _calculate_error_pct(predicted, actual):
    if actual is None or predicted is None or actual == 0:
        return None
    return ((predicted - actual) / actual) * 100

def get_todays_prediction_vs_actual(db: Session, symbol: str, asset_type: models.AssetType):
    error_record = db.query(models.PredictionError).filter(
        models.PredictionError.symbol == symbol,
        models.PredictionError.asset_type == asset_type
    ).order_by(models.PredictionError.date.desc()).first()
    if not error_record or not error_record.actual_close:
        return None
    errors = {
        "open": _calculate_error_pct(error_record.predicted_open, error_record.actual_open),
        "high": _calculate_error_pct(error_record.predicted_high, error_record.actual_high),
        "low": _calculate_error_pct(error_record.predicted_low, error_record.actual_low),
        "close": _calculate_error_pct(error_record.predicted_close, error_record.actual_close)
    }
    valid_errors = [abs(e) for e in errors.values() if e is not None]
    overall_error_pct = sum(valid_errors) / len(valid_errors) if valid_errors else 0
    return {
        "predicted_open": error_record.predicted_open, "predicted_high": error_record.predicted_high,
        "predicted_low": error_record.predicted_low, "predicted_close": error_record.predicted_close,
        "actual_open": error_record.actual_open, "actual_high": error_record.actual_high,
        "actual_low": error_record.actual_low, "actual_close": error_record.actual_close,
        "errors_pct": errors, "overall_error_pct": overall_error_pct
    }

def get_prediction_confidence(db: Session, symbol: str, alpha=0.1):
    errors_q = db.query(models.PredictionError).filter(
        models.PredictionError.symbol == symbol,
        models.PredictionError.actual_close.isnot(None)
    ).order_by(models.PredictionError.date.asc()).all()
    if len(errors_q) < 5: return {"score": 50.0}
    percentage_errors = [abs((e.predicted_close - e.actual_close) / e.actual_close) * 100 for e in errors_q if e.actual_close != 0]
    error_series = pd.Series(percentage_errors)
    ema_error = error_series.ewm(alpha=alpha, adjust=False).mean().iloc[-1]
    return {"score": max(0, 100 - ema_error * 2.5)}

def _create_price_target_features(db: Session, df: pd.DataFrame):
    if hasattr(ta, 'Strategy'):
        MyStrategy = ta.Strategy(
            name="Analytics Strategy",
            ta=[
                {"kind": "rsi"}, {"kind": "macd"}, {"kind": "ema", "length": 20},
                {"kind": "ema", "length": 50}, {"kind": "adx"}, {"kind": "atr"},
                {"kind": "stdev", "length": 14, "col_names": ("volatility")}
            ]
        )
        df.ta.strategy(MyStrategy)
    else:
        df.ta.rsi(append=True); df.ta.macd(append=True); df.ta.ema(length=20, append=True)
        df.ta.ema(length=50, append=True); df.ta.adx(append=True); df.ta.atr(append=True)
        df['volatility'] = df['close'].rolling(14).std()
    df['ema_diff'] = (df['EMA_20'] - df['EMA_50']) / df['close']
    df['macd_norm'] = df['MACD_12_26_9'] / df['close']
    nifty_vol = technical_analysis_service._get_nifty_volatility(db)
    df['nifty_atr_pct'] = nifty_vol if nifty_vol is not None else 2.0
    if 'ATRr_14' in df.columns:
        df.rename(columns={'ATRr_14': 'atr_pct'}, inplace=True)
    else:
        df['atr_pct'] = (df['ATR_14'] / df['close']) * 100
    df.rename(columns={'RSI_14': 'rsi', 'ADX_14': 'adx'}, inplace=True)
    features_list = ['rsi', 'volatility', 'ema_diff', 'macd_norm', 'atr_pct', 'adx', 'nifty_atr_pct']
    df.dropna(inplace=True)
    return df, features_list

def _save_model_safely(model, path):
    tmp_path = path + ".tmp"
    retries = 3
    while retries > 0:
        try:
            if os.path.exists(tmp_path):
                try: os.remove(tmp_path)
                except OSError: pass
            joblib.dump(model, tmp_path)
            if os.path.exists(path):
                try: os.remove(path)
                except OSError:
                    time.sleep(1); retries -= 1; continue
            os.rename(tmp_path, path)
            return True
        except (OSError, PermissionError):
            time.sleep(1.5); retries -= 1
    return False

def train_save_anomaly_model(db: Session, symbol: str, asset_type: str):
    model_path = os.path.join(MODEL_SAVE_DIR, f"iso_forest_{symbol}.joblib")
    try:
        df = data_storage_service.get_historical_data(symbol, asset_type)
        if len(df) < 50: return False
        features = df[['close', 'volume']].pct_change().dropna() * 100
        pct_change_df = pd.DataFrame(features, columns=['close', 'volume'])
        model = IsolationForest(contamination=0.01, random_state=42).fit(pct_change_df)
        return _save_model_safely(model, model_path)
    except Exception: return False

def check_for_anomaly(db: Session, symbol: str, asset_type: str):
    model_path = os.path.join(MODEL_SAVE_DIR, f"iso_forest_{symbol}.joblib")
    if not os.path.exists(model_path): return False
    try:
        df = data_storage_service.get_historical_data(symbol, asset_type)
        if len(df) < 2: return False
        latest_two = df.iloc[-2:]
        close_change = abs((latest_two['close'].iloc[1] - latest_two['close'].iloc[0]) / latest_two['close'].iloc[0] * 100)
        volume_change = abs((latest_two['volume'].iloc[1] - latest_two['volume'].iloc[0]) / latest_two['volume'].iloc[0] * 100) if latest_two['volume'].iloc[0] else 0
        pct_change_df = pd.DataFrame([[close_change, volume_change]], columns=['close', 'volume'])
        for _ in range(3):
            try:
                model = joblib.load(model_path)
                return model.predict(pct_change_df)[0] == -1
            except (OSError, PermissionError): time.sleep(0.5)
        return False
    except Exception: return False

def train_save_price_target_model(db: Session, symbol: str):
    model_path_return = os.path.join(MODEL_SAVE_DIR, f"xgb_return_{symbol}.joblib")
    try:
        df = data_storage_service.get_historical_data(symbol, models.AssetType.STOCK)
        if len(df) < 100: return False
        full_df, features_list = _create_price_target_features(db, df.copy())
        full_df['target_return'] = full_df['close'].pct_change().shift(-1)
        full_df.dropna(subset=['target_return'], inplace=True)
        if full_df.empty or len(full_df) < 50: return False
        model_return = xgb.XGBRegressor(objective='reg:squarederror', n_estimators=100, random_state=42).fit(full_df[features_list], full_df['target_return'])
        return _save_model_safely(model_return, model_path_return)
    except Exception: return False

def _apply_volatility_clamp(predicted_return: float, stock_atr_pct: float, nifty_atr_pct: float) -> float:
    if stock_atr_pct is None: stock_atr_pct = 5.0
    if nifty_atr_pct is None: nifty_atr_pct = 2.0
    clamp_limit = (stock_atr_pct * 1.5) + (nifty_atr_pct * 0.5)
    if abs(predicted_return * 100) > clamp_limit:
        return np.sign(predicted_return) * clamp_limit / 100.0
    return predicted_return

def predict_price_targets(db: Session, symbol: str):
    model_path_return = os.path.join(MODEL_SAVE_DIR, f"xgb_return_{symbol}.joblib")
    if not os.path.exists(model_path_return): return None, None
    try:
        df = data_storage_service.get_historical_data(symbol, models.AssetType.STOCK)
        if len(df) < 50: return None, None
        latest_indicators = technical_analysis_service.get_technical_indicators(db, symbol)
        if not latest_indicators: return None, None
        latest_indicators['volatility'] = df['close'].pct_change().rolling(14).std().iloc[-1]
        ema_20 = df['close'].ewm(span=20, adjust=False).mean().iloc[-1]
        ema_50 = df['close'].ewm(span=50, adjust=False).mean().iloc[-1]
        latest_indicators['ema_diff'] = (ema_20 - ema_50) / df['close'].iloc[-1]
        macd_line = df['close'].ewm(span=12, adjust=False).mean().iloc[-1] - df['close'].ewm(span=26, adjust=False).mean().iloc[-1]
        latest_indicators['macd_norm'] = macd_line / df['close'].iloc[-1]
        features_list = ['rsi', 'volatility', 'ema_diff', 'macd_norm', 'atr_pct', 'adx', 'nifty_atr_pct']
        if not all(k in latest_indicators for k in features_list): return None, None
        latest_features_df = pd.DataFrame([latest_indicators])[features_list]
        model_return = joblib.load(model_path_return)
        predicted_return = float(model_return.predict(latest_features_df)[0])
        clamped_return = _apply_volatility_clamp(predicted_return, latest_indicators.get('atr_pct'), latest_indicators.get('nifty_atr_pct'))
        current_close = df.iloc[-1]['close']
        predicted_close = current_close * (1 + clamped_return)
        price_move_estimate = current_close * (latest_indicators.get('atr_pct', 2.0) / 100.0) / 2
        return predicted_close - price_move_estimate, predicted_close + price_move_estimate
    except Exception: return None, None

def train_all_analysis_models(db: Session):
    stocks = db.query(models.StockMaster.symbol).filter(models.StockMaster.is_active == True).all()
    for i, s in enumerate(stocks):
        symbol = s[0]
        try:
            train_save_anomaly_model(db, symbol, models.AssetType.STOCK)
            train_save_price_target_model(db, symbol)
        except Exception: pass

def get_all_predictions(db: Session):
    all_assets_q = db.query(models.Prediction.symbol, models.Prediction.asset_type).distinct().all()
    predictions_list = []
    for symbol, asset_type in all_assets_q:
        prediction = db.query(models.Prediction).filter_by(symbol=symbol, asset_type=asset_type).order_by(models.Prediction.prediction_date.desc()).first()
        if prediction and prediction.predicted_close:
            df = data_storage_service.get_historical_data(symbol, asset_type)
            latest_price = float(df.iloc[-1]['close']) if not df.empty else 0.0
            if latest_price > 0:
                change_pct = ((prediction.predicted_close - latest_price) / latest_price) * 100
                predictions_list.append({
                    "symbol": symbol, "asset_type": asset_type.value, "current_price": latest_price,
                    "predicted_value": prediction.predicted_close, "predicted_change_pct": change_pct
                })
    return sorted(predictions_list, key=lambda x: x['predicted_change_pct'], reverse=True)