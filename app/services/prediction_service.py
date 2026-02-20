import pandas as pd
from sqlalchemy.orm import Session
from sqlalchemy import desc
from prophet import Prophet
from ..db import models
from . import analysis_service, data_storage_service
from datetime import date, timedelta
import numpy as np

def _to_py_float(val):
    if val is None:
        return None
    if isinstance(val, (int, float, np.number)):
        if np.isnan(val):
            return None
        return float(val)
    return None

def get_chart_data_for_symbol(db: Session, symbol: str, asset_type: models.AssetType):
    df_hist = data_storage_service.get_historical_data(symbol, asset_type)
    if df_hist.empty:
        return None

    historical_data = df_hist[df_hist.index >= pd.Timestamp.now() - pd.Timedelta(days=30)]

    forecast_data = []
    prediction = db.query(models.Prediction).filter(models.Prediction.symbol == symbol).order_by(models.Prediction.prediction_date.desc()).first()
    if prediction and prediction.multi_day_prediction:
        forecast_data = prediction.multi_day_prediction

    return {
        "historical_data": historical_data,
        "forecast_data": forecast_data
    }

def get_daily_prediction(db: Session, symbol: str, asset_type: models.AssetType, days_to_predict: int = 10):
    try:
        df_hist = data_storage_service.get_historical_data(symbol, asset_type)
        if len(df_hist) < 30: return None
        
        df = df_hist.reset_index()[['date', 'close']].rename(columns={'date': 'ds', 'close': 'y'})
        df['ds'] = pd.to_datetime(df['ds']).dt.tz_localize(None)

        if df.empty or df['ds'].nunique() < 30: return None

        model = Prophet(yearly_seasonality=True, weekly_seasonality=True, daily_seasonality=False)
        model.fit(df)
        future = model.make_future_dataframe(periods=days_to_predict + 5)
        future = future[future['ds'].dt.dayofweek < 5]

        forecast = model.predict(future)
        
        future_forecast = forecast[forecast['ds'] > df['ds'].max()]
        if future_forecast.empty: return None
        future_forecast = future_forecast.head(days_to_predict)
        
        next_day_row = future_forecast.iloc[0]
        
        predicted_low, predicted_high = analysis_service.predict_price_targets(db, symbol)
        
        if predicted_low is not None and predicted_high is not None:
            predicted_close_trend = float(next_day_row['yhat'])
            predicted_close = (predicted_close_trend + (predicted_high + predicted_low) / 2) / 2
            predicted_open = (predicted_low + predicted_high) / 2
            next_day_ohlc = {
                'predicted_open': predicted_open,
                'predicted_high': predicted_high,
                'predicted_low': predicted_low,
                'predicted_close': predicted_close
            }
        else:
            next_day_ohlc = {
                'predicted_open': float(next_day_row['yhat']),
                'predicted_high': float(next_day_row['yhat_upper']),
                'predicted_low': float(next_day_row['yhat_lower']),
                'predicted_close': float(next_day_row['yhat'])
            }

        _store_prediction(db, symbol, asset_type, future_forecast, next_day_ohlc)
        return True
    except Exception as e:
        print(f"ERROR during prediction for {symbol}: {e}")
        return None

def _store_prediction(db: Session, symbol: str, asset_type: models.AssetType, forecast_df: pd.DataFrame, ohlc_data: dict):
    if forecast_df.empty: return
    
    first_day = forecast_df.iloc[0]
    prediction_date = first_day['ds'].date()
    
    existing_pred = db.query(models.Prediction).filter(
        models.Prediction.symbol == symbol, 
        models.Prediction.asset_type == asset_type
    ).order_by(models.Prediction.prediction_date.desc()).first()

    multi_day_data = forecast_df[['ds', 'yhat', 'yhat_lower', 'yhat_upper']].apply(
        lambda r: {
            'date': r.ds.strftime('%Y-%m-%d'), 
            'value': float(r.yhat), 
            'low_confidence': float(r.yhat_lower), 
            'high_confidence': float(r.yhat_upper)
        }, axis=1).tolist()
    
    pred_data = {
        "symbol": symbol, "asset_type": asset_type, "prediction_date": prediction_date,
        "predicted_value": float(first_day['yhat']), "confidence_lower": float(first_day['yhat_lower']),
        "confidence_upper": float(first_day['yhat_upper']), "multi_day_prediction": multi_day_data,
        "predicted_open": _to_py_float(ohlc_data.get('predicted_open')), 
        "predicted_high": _to_py_float(ohlc_data.get('predicted_high')),
        "predicted_low": _to_py_float(ohlc_data.get('predicted_low')), 
        "predicted_close": _to_py_float(ohlc_data.get('predicted_close'))
    }

    if existing_pred and existing_pred.prediction_date == prediction_date:
        for key, value in pred_data.items():
            setattr(existing_pred, key, value)
    else:
        pred = models.Prediction(**pred_data)
        db.add(pred)
    db.commit()

def update_predictions_for_market(db: Session):
    stock_symbols = [s[0] for s in db.query(models.StockMaster.symbol).filter(models.StockMaster.is_active == True).all() if s[0]]
    total = len(stock_symbols)
    print(f"--- Generating market-wide forecasts for {total} stocks ---")
    for i, symbol in enumerate(stock_symbols):
        print(f"  -> ({i+1}/{total}) Forecasting STOCK: {symbol}")
        get_daily_prediction(db, symbol, models.AssetType.STOCK)