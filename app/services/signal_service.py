import os
import joblib
import pandas as pd
import numpy as np
from sqlalchemy.orm import Session
from ..db import models
from ..services import analysis_service, rl_agent_service

MODEL_SAVE_DIR = "trained_models"
os.makedirs(MODEL_SAVE_DIR, exist_ok=True)

def generate_signals(db: Session, symbol: str, asset_type: str, prediction: dict, technicals: dict, confidence: dict):
    if not prediction or not prediction.get('historical_data'):
        return {
            "signal": "HOLD",
            "commentary": "Insufficient historical data available for analytics.",
            "optimal_buy_price": 0, "potential_sell_price": 0, "confidence_score": 0.0
        }

    confidence_score = confidence.get('score') or 50.0
    anomaly_detected = analysis_service.check_for_anomaly(db, symbol, asset_type)
    
    price_vs_ema = prediction['historical_data'][-1]['y'] / technicals.get('ema_50', prediction['historical_data'][-1]['y'])
    rsi = technicals.get('rsi', 50)
    
    action_idx, signal = rl_agent_service.get_rl_action(symbol, confidence_score, price_vs_ema, rsi)
    
    if signal == "HOLD" and action_idx is None:
        signal, commentary = _generate_signals_rule_based(prediction, technicals)
        commentary = f"Rule-based Analysis: {commentary}"
    else:
        commentary = f"AI Agent Strategy: The model recommends a '{signal}' action based on learned historical patterns (Conf: {confidence_score:.1f}%, RSI: {rsi:.1f})."
    
    buy_target, sell_target = analysis_service.predict_price_targets(db, symbol)
    
    if buy_target is None and prediction.get('forecast_data'):
        buy_target = min(p.get('low_confidence', p.get('value', 0)) for p in prediction['forecast_data'][:5])
        sell_target = max(p.get('high_confidence', p.get('value', 0)) for p in prediction['forecast_data'])
    elif buy_target is None:
        buy_target, sell_target = 0, 0

    if anomaly_detected and signal != 'HOLD':
        signal = "HOLD"
        commentary = "Safety Override: Statistical anomaly detected in recent price/volume. Signal downgraded to HOLD for risk management."
    
    if confidence_score < 45 and signal != "HOLD":
        signal = "HOLD"
        commentary = f"Confidence Override: Model confidence is too low ({confidence_score:.1f}%) to execute a trade."

    return {
        "signal": signal, 
        "commentary": commentary, 
        "optimal_buy_price": buy_target, 
        "potential_sell_price": sell_target, 
        "confidence_score": confidence_score 
    }

def _generate_signals_rule_based(prediction: dict, technicals: dict):
    if not prediction.get('forecast_data') or not prediction.get('historical_data'): 
        return "HOLD", "Awaiting more data points."
        
    first_forecast = prediction['forecast_data'][0]
    predicted_val = first_forecast.get('value', 0)
    current_price = prediction['historical_data'][-1]['y']
    
    if current_price == 0: return "HOLD", "Data error."
    
    predicted_change = (predicted_val / current_price - 1) * 100
    rsi = technicals.get('rsi', 50)

    if predicted_change > 1.5 and rsi < 65:
        return "BUY", f"Strong positive forecast of {predicted_change:.2f}% detected."
    elif predicted_change < -1.5 or rsi > 75:
        return "SELL", f"Negative forecast or overbought RSI ({rsi:.1f}) detected."
    
    return "HOLD", "Market indicators show stable sideways movement."