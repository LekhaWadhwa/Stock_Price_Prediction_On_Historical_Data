from sqlalchemy import Column, Integer, String, Float, DateTime, Enum as SQLAlchemyEnum, Date, Boolean, JSON
from sqlalchemy.sql import func
import enum
from .database import Base

class AssetType(str, enum.Enum):
    STOCK = "STOCK"
    MUTUAL_FUND = "MUTUAL_FUND"

class ProcessingStatus(str, enum.Enum):
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"

class WatchlistItem(Base):
    __tablename__ = "watchlist"
    id = Column(Integer, primary_key=True, index=True)
    symbol = Column(String, unique=True, index=True, nullable=False)
    asset_type = Column(SQLAlchemyEnum(AssetType), nullable=False, default=AssetType.STOCK)
    status = Column(SQLAlchemyEnum(ProcessingStatus), nullable=False, default=ProcessingStatus.PENDING)
    status_message = Column(String, nullable=True)

class AssetCurrentPrice(Base):
    __tablename__ = "asset_current_prices"
    id = Column(Integer, primary_key=True)
    symbol = Column(String, unique=True, index=True, nullable=False)
    asset_type = Column(SQLAlchemyEnum(AssetType), nullable=False)
    date = Column(Date, nullable=False)
    price = Column(Float, nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

class StockMaster(Base):
    __tablename__ = "stocks_master"
    id = Column(Integer, primary_key=True)
    symbol = Column(String, unique=True, index=True, nullable=False)
    company_name = Column(String)
    sector = Column(String)
    industry = Column(String)
    is_active = Column(Boolean, default=True)

class Prediction(Base):
    __tablename__ = "predictions"
    id = Column(Integer, primary_key=True)
    symbol = Column(String, index=True, nullable=False)
    asset_type = Column(SQLAlchemyEnum(AssetType), nullable=False)
    prediction_date = Column(Date, nullable=False)
    predicted_value = Column(Float)
    confidence_lower = Column(Float)
    confidence_upper = Column(Float)
    multi_day_prediction = Column(JSON)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    predicted_open = Column(Float, nullable=True)
    predicted_high = Column(Float, nullable=True)
    predicted_low = Column(Float, nullable=True)
    predicted_close = Column(Float, nullable=True)

class PredictionError(Base):
    __tablename__ = "prediction_errors"
    id = Column(Integer, primary_key=True, index=True)
    symbol = Column(String, index=True, nullable=False)
    asset_type = Column(SQLAlchemyEnum(AssetType), nullable=False)
    date = Column(Date, nullable=False)
    predicted_open = Column(Float, nullable=True)
    predicted_high = Column(Float, nullable=True)
    predicted_low = Column(Float, nullable=True)
    predicted_close = Column(Float, nullable=True)
    actual_open = Column(Float, nullable=True)
    actual_high = Column(Float, nullable=True)
    actual_low = Column(Float, nullable=True)
    actual_close = Column(Float, nullable=True)
    error = Column(Float, nullable=True)