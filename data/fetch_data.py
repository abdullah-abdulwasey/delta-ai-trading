import yfinance as yf
import os

def download_historical_data(ticker, period="2y", interval="1d"):
    """
    Fetches OHLCV data and saves it locally.
    Valid periods: 1mo, 3mo, 6mo, 1y, 2y, 5y, 10y, max
    Valid intervals: 1m, 1h, 1d, 1wk, 1mo
    """
    print(f"Requesting {period} of {interval} data for {ticker}...")
    
    # Download data via yfinance
    df = yf.download(ticker, period=period, interval=interval)
    
    if df.empty:
        print(f"Error: No data found for {ticker}.")
        return

    # Clean the data: drop any rows with missing values (e.g., market holidays)
    df = df.dropna()

    # Define storage path
    file_path = os.path.join("data", f"{ticker}_{interval}_{period}.csv")
    
    # Save to CSV
    df.to_csv(file_path)
    print(f"Successfully saved {len(df)} rows to {file_path}")
    print(df.tail())

if __name__ == "__main__":
    # Test the pipeline with a highly liquid ETF
    download_historical_data("SPY", period="2y", interval="1d")