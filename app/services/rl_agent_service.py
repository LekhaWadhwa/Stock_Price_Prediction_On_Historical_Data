import os
import joblib
import pandas as pd
import numpy as np
from sqlalchemy.orm import Session
from ..db import models
from ..services import data_storage_service, analysis_service

MODEL_SAVE_DIR = "trained_models"
os.makedirs(MODEL_SAVE_DIR, exist_ok=True)

def get_state(confidence, price_vs_ema, rsi):
    conf_state = int(min(np.floor(confidence / 20), 4))
    if price_vs_ema > 1.05: price_state = 2
    elif price_vs_ema > 1.00: price_state = 1
    elif price_vs_ema < 0.95: price_state = 4
    elif price_vs_ema < 1.00: price_state = 3
    else: price_state = 0
    rsi_state = int(min(np.floor(rsi / 20), 4))
    return f"c{conf_state}_p{price_state}_r{rsi_state}"

actions = [0, 1, 2]

def train_rl_agent_for_stock(db: Session, symbol: str):
    q_table_path = os.path.join(MODEL_SAVE_DIR, f"q_table_{symbol}.joblib")
    df = data_storage_service.get_historical_data(symbol, models.AssetType.STOCK)
    if len(df) < 100: return False
    df.index = pd.to_datetime(df.index)
    df['ema_50'] = df['close'].ewm(span=50, adjust=False).mean()
    delta = df['close'].diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
    rs = gain / (loss + 1e-10)
    df['rsi'] = (100 - (100 / (1 + rs))).fillna(50)
    df['price_change_pct'] = df['close'].pct_change().abs()
    df['confidence'] = 100 - (df['price_change_pct'].rolling(10).mean() * 500)
    df['confidence'] = df['confidence'].clip(20, 100).fillna(50)
    df.dropna(inplace=True)
    if df.empty: return False
    q_table = {}
    learning_rate, discount_factor, epsilon = 0.1, 0.95, 0.1
    for i in range(len(df) - 5):
        price_vs_ema = df['close'].iloc[i] / df['ema_50'].iloc[i]
        state = get_state(df['confidence'].iloc[i], price_vs_ema, df['rsi'].iloc[i])
        if state not in q_table: q_table[state] = np.zeros(len(actions))
        if np.random.uniform(0, 1) < epsilon: action = np.random.choice(actions)
        else: action = np.argmax(q_table[state])
        future_price, current_price = df['close'].iloc[i+5], df['close'].iloc[i]
        price_trend = (future_price - current_price) / current_price
        reward = 0
        if action == 0: reward = price_trend * 0.1
        elif action == 1: reward = price_trend
        elif action == 2: reward = -price_trend
        old_value = q_table[state][action]
        next_state_sim_price = df['close'].iloc[i+1] / df['ema_50'].iloc[i+1]
        next_state_sim = get_state(df['confidence'].iloc[i+1], next_state_sim_price, df['rsi'].iloc[i+1])
        next_max = np.max(q_table.get(next_state_sim, np.zeros(len(actions))))
        q_table[state][action] = (1 - learning_rate) * old_value + learning_rate * (reward + discount_factor * next_max)
    analysis_service._save_model_safely(q_table, q_table_path)
    return True

def get_rl_action(symbol: str, confidence, price_vs_ema, rsi):
    q_table_path = os.path.join(MODEL_SAVE_DIR, f"q_table_{symbol}.joblib")
    if not os.path.exists(q_table_path): return None, "HOLD"
    try:
        q_table = joblib.load(q_table_path)
        state = get_state(confidence, price_vs_ema, rsi)
        if state not in q_table: return 0, "HOLD"
        action_idx = np.argmax(q_table[state])
        return action_idx, {0: "HOLD", 1: "BUY", 2: "SELL"}.get(action_idx, "HOLD")
    except Exception: return 0, "HOLD"

def train_all_rl_agents(db: Session):
    stocks = db.query(models.StockMaster.symbol).filter(models.StockMaster.is_active == True).all()
    for s in stocks:
        if s[0] and not s[0].startswith('^'):
            train_rl_agent_for_stock(db, s[0])