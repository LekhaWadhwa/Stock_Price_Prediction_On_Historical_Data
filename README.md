# TRADE BUDD ANALYTICS: AI-Powered Stock Price Forecasting Engine

This project is a complete **Financial Data Analytics and Stock Prediction System** designed to forecast near-term stock price movements and generate trading signals using a hybrid ensemble of Machine Learning and Reinforcement Learning models.

The system architecture is built around **Robust Data Handling** (SQLite + Parquet) and an **Intelligent AI Decision Framework**.

---

## 🧠 AI Core Components

The system utilizes a four-pronged intelligence structure to ensure predictions are safe, anchored to reality, and context-aware:

| Model/Algorithm | File Location | Primary Role in System | Key Output |
| :--- | :--- | :--- | :--- |
| **XGBoost Regressor** | `analysis_service.py` | **The Forecaster:** Predicts next-day percentage return based on technical features (ATR, ADX, RSI, Nifty Volatility). | Anchored Price Targets (High/Low/Close) |
| **Prophet** | `prediction_service.py` | **The Trend Setter:** Models historical time-series patterns (seasonality) to visualize the 10-day outlook. | Time-Series Chart Forecast |
| **Isolation Forest** | `analysis_service.py` | **The Safety Bouncer:** Detects extreme, non-standard daily price/volume changes (Anomalies). | Binary Anomaly Flag |
| **Q-Learning Agent** | `rl_agent_service.py` | **The Decision Maker:** Learns optimal trading actions (BUY/HOLD/SELL) based on a complex state space derived from all technical indicators. | Final Trading Signal |

---

## 🚀 Key Architectural Features

This system incorporates several advanced concepts to enhance robustness and prediction quality:

### 1. **Anchored & Clamped Forecasting (Phase 1)**
To prevent unrealistic price jumps (like predicting ₹650 when the price is ₹380), the XGBoost model predicts **percentage return** rather than an absolute price. This return is then **anchored** to the current closing price. Furthermore, this move is **clamped** by the stock's recent **ATR** (Volatility) and the **Nifty's ATR** to ensure predictions stay within realistic boundaries.

### 2. **Context-Aware Feature Engineering**
The models utilize advanced features provided by `technical_analysis_service.py`:
*   **ADX (Trend Strength):** Allows the agent to distinguish between a strong, reliable trend and weak, noisy movement.
*   **ATR (Volatility):** Used for safety clamping in the forecasting model.
*   **Nifty ATR:** Provides market-wide context (fear index) to the individual stock models.

### **3. Robust Data Pipeline**
*   **SQLite:** Used for simple, portable data storage (Master Lists, Prediction Results, Errors).
*   **Parquet Files:** Used for storing large historical price data, enabling **fast I/O** for training the models.
*   **Resilient Fetching:** Implemented retry logic for network-dependent components (Yahoo Finance and Master List scraping) to handle temporary failures gracefully.

---

## 💻 How to Run This Project

*(Instructions assume you have Python 3.10+ and have followed initial setup)*

1.  **Install Dependencies:**
    ```bash
    pip install -r requirements.txt
    ```
2.  **Initial Setup (One-Time Only):**
    *   Delete the entire `trained_models/` folder to ensure all new models are built correctly.
    *   Run the cleanup script to fix any old data issues: `python clean_data.py` (ensure you are in the root directory).
    *   Start the server: `uvicorn app.main:app --reload`
3.  **Populate Master List:** In the UI, click **"Update Master List"**.
4.  **Train Models (First Run):** Click **"Refresh Analytics"**. This will be slow as it trains all 500+ models from scratch.
5.  **Analyze:** Use the search bar to input any stock symbol and click "Analyze" to view the detailed AI output in the modal.
