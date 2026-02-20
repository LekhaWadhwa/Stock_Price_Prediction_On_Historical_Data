import os
import pandas as pd
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError
from ..db import models

DATA_DIR = "historical_data"
os.makedirs(DATA_DIR, exist_ok=True)

def get_asset_data_path(symbol: str, asset_type: models.AssetType) -> str:
    sub_dir = os.path.join(DATA_DIR, asset_type.value.lower())
    os.makedirs(sub_dir, exist_ok=True)
    return os.path.join(sub_dir, f"{symbol.replace('/', '_')}.parquet")

def save_historical_data(df: pd.DataFrame, symbol: str, asset_type: models.AssetType):
    if df.empty:
        return
    
    file_path = get_asset_data_path(symbol, asset_type)
    
    if 'date' in df.columns:
        df['date'] = pd.to_datetime(df['date'])
        df = df.set_index('date')
    elif df.index.name != 'date':
        df.index = pd.to_datetime(df.index)
        df.index.name = 'date'
        
    df.index = df.index.normalize()
    df = df.sort_index()
    
    if os.path.exists(file_path):
        try:
            existing_df = pd.read_parquet(file_path)
            existing_df.index = existing_df.index.normalize()
            combined_df = pd.concat([existing_df, df])
            combined_df = combined_df.sort_index()
            combined_df = combined_df[~combined_df.index.duplicated(keep='last')]
            combined_df.to_parquet(file_path, engine='pyarrow')
        except Exception:
            df.to_parquet(file_path, engine='pyarrow')
    else:
        df.to_parquet(file_path, engine='pyarrow')

def get_historical_data(symbol: str, asset_type: models.AssetType, start_date=None, end_date=None) -> pd.DataFrame:
    file_path = get_asset_data_path(symbol, asset_type)
    if not os.path.exists(file_path):
        return pd.DataFrame()
    try:
        df = pd.read_parquet(file_path)
        df.index = pd.to_datetime(df.index).normalize()
        if start_date:
            df = df[df.index >= pd.to_datetime(start_date)]
        if end_date:
            df = df[df.index <= pd.to_datetime(end_date)]
        return df.sort_index()
    except Exception:
        return pd.DataFrame()

def update_current_price(db: Session, symbol: str, asset_type: models.AssetType, last_price_record: dict):
    if not last_price_record or not isinstance(last_price_record, dict) or 'price' not in last_price_record:
        return
    try:
        current_price = db.query(models.AssetCurrentPrice).filter(
            models.AssetCurrentPrice.symbol == symbol,
            models.AssetCurrentPrice.asset_type == asset_type
        ).first()
        if current_price:
            current_price.date = last_price_record.get('date')
            current_price.price = last_price_record.get('price')
        else:
            db_price = models.AssetCurrentPrice(
                symbol=symbol,
                asset_type=asset_type,
                date=last_price_record.get('date'),
                price=last_price_record.get('price')
            )
            db.add(db_price)
        db.commit()
    except Exception as e:
        db.rollback()
        try:
            db.merge(models.AssetCurrentPrice(symbol=symbol, asset_type=asset_type, date=last_price_record.get('date'), price=last_price_record.get('price')))
            db.commit()
        except Exception:
            db.rollback()