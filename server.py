"""
DART & KRX MCP Server
=====================
An MCP server that provides on-demand access to Korean stock market data:
- DART (OpenDART): Corporate filings, financial statements, company info
- KRX (via pykrx): Stock prices, market data
"""

import os
from datetime import datetime, timedelta

import pandas as pd
from dotenv import load_dotenv
from fastmcp import FastMCP

load_dotenv()

DART_API_KEY = os.getenv("DART_API_KEY", "")

mcp = FastMCP("DART Korean Stock Data")

# Lazy-loaded clients
_dart = None
_corp_codes = None


def _get_dart():
    """Lazy-initialize the OpenDartReader client."""
    global _dart
    if _dart is None:
        import OpenDartReader
        if not DART_API_KEY:
            raise ValueError("DART_API_KEY not set. Add it to your .env file.")
        _dart = OpenDartReader(DART_API_KEY)
    return _dart


def _get_corp_codes() -> pd.DataFrame:
    """Lazy-load and cache the corporate code list."""
    global _corp_codes
    if _corp_codes is None:
        dart = _get_dart()
        _corp_codes = dart.corp_codes
    return _corp_codes


def _resolve_company(query: str) -> dict:
    """Resolve a company name or stock code to corp_code + stock_code + name."""
    codes = _get_corp_codes()
    query = query.strip()

    # Try exact stock_code match first
    match = codes[codes["stock_code"] == query]
    if not match.empty:
        row = match.iloc[0]
        return {"corp_code": row["corp_code"], "corp_name": row["corp_name"], "stock_code": row["stock_code"]}

    # Try exact corp_code match
    match = codes[codes["corp_code"] == query]
    if not match.empty:
        row = match.iloc[0]
        return {"corp_code": row["corp_code"], "corp_name": row["corp_name"], "stock_code": row.get("stock_code", "")}

    # Try name substring match
    match = codes[codes["corp_name"].str.contains(query, case=False, na=False)]
    if not match.empty:
        row = match.iloc[0]
        return {"corp_code": row["corp_code"], "corp_name": row["corp_name"], "stock_code": row.get("stock_code", "")}

    raise ValueError(f"Company not found: '{query}'. Try a stock code (e.g. '005930') or Korean name (e.g. '삼성전자').")


def _df_to_text(df: pd.DataFrame, max_rows: int = 50) -> str:
    """Convert a DataFrame to a readable text table."""
    if df is None or df.empty:
        return "No data found."
    if len(df) > max_rows:
        return f"Showing first {max_rows} of {len(df)} rows:\n\n{df.head(max_rows).to_string(index=False)}"
    return df.to_string(index=False)


# ============================================================
# DART Tools - Company Information
# ============================================================

@mcp.tool
def search_companies(query: str) -> str:
    """Search for Korean listed companies by name or stock code.
    Returns matching companies with their stock codes and corp codes.

    Args:
        query: Company name (Korean or English) or stock code to search for.
    """
    codes = _get_corp_codes()
    listed = codes[codes["stock_code"].notna() & (codes["stock_code"] != "")]

    matches = listed[listed["corp_name"].str.contains(query, case=False, na=False)]
    if matches.empty:
        matches = listed[listed["stock_code"].str.contains(query, na=False)]

    if matches.empty:
        return f"No companies found matching '{query}'."

    result = matches[["corp_name", "stock_code", "corp_code"]].head(20)
    return _df_to_text(result)


@mcp.tool
def get_company_info(company: str) -> str:
    """Get detailed company information from DART.

    Args:
        company: Company name (e.g. '삼성전자') or stock code (e.g. '005930').
    """
    dart = _get_dart()
    resolved = _resolve_company(company)
    info = dart.company(resolved["corp_code"])
    if info is None:
        return f"No company info found for {company}."
    if isinstance(info, pd.DataFrame):
        return _df_to_text(info)
    return str(info)


@mcp.tool
def list_all_listed_companies(market: str = "all") -> str:
    """List all companies listed on Korean exchanges.

    Args:
        market: Filter by market. Use 'KOSPI', 'KOSDAQ', or 'all' (default).
    """
    from pykrx import stock

    today = datetime.now().strftime("%Y%m%d")
    codes = _get_corp_codes()
    listed = codes[codes["stock_code"].notna() & (codes["stock_code"] != "")].copy()

    if market.upper() in ("KOSPI", "KOSDAQ"):
        tickers = set(stock.get_market_ticker_list(today, market=market.upper()))
        listed = listed[listed["stock_code"].isin(tickers)]

    result = listed[["corp_name", "stock_code"]].sort_values("stock_code").reset_index(drop=True)
    return f"Total: {len(result)} companies\n\n{_df_to_text(result, max_rows=100)}"


# ============================================================
# DART Tools - Financial Statements
# ============================================================

@mcp.tool
def get_financial_statements(
    company: str,
    year: int,
    report_type: str = "annual",
) -> str:
    """Get financial statements (balance sheet, income statement, cash flow) from DART.

    Args:
        company: Company name or stock code (e.g. '005930' or '삼성전자').
        year: Fiscal year (e.g. 2024).
        report_type: One of 'annual', 'semi_annual', 'q1', 'q3'. Defaults to 'annual'.
    """
    report_code_map = {
        "annual": "11011",
        "semi_annual": "11012",
        "q1": "11013",
        "q3": "11014",
    }
    reprt_code = report_code_map.get(report_type)
    if not reprt_code:
        return f"Invalid report_type '{report_type}'. Use: annual, semi_annual, q1, q3."

    dart = _get_dart()
    resolved = _resolve_company(company)
    corp_code = resolved["corp_code"]

    df = dart.finstate(corp_code, year, reprt_code=reprt_code)
    if df is None or (isinstance(df, pd.DataFrame) and df.empty):
        return f"No financial statements found for {resolved['corp_name']} ({year}, {report_type})."

    return f"Financial Statements: {resolved['corp_name']} ({year} {report_type})\n\n{_df_to_text(df)}"


@mcp.tool
def get_financial_statements_all(
    company: str,
    year: int,
    report_type: str = "annual",
    financial_statement_type: str = "CFS",
) -> str:
    """Get the full financial statements with all line items from DART.

    Args:
        company: Company name or stock code.
        year: Fiscal year.
        report_type: 'annual', 'semi_annual', 'q1', or 'q3'.
        financial_statement_type: 'CFS' for consolidated, 'OFS' for separate. Defaults to 'CFS'.
    """
    report_code_map = {
        "annual": "11011",
        "semi_annual": "11012",
        "q1": "11013",
        "q3": "11014",
    }
    reprt_code = report_code_map.get(report_type)
    if not reprt_code:
        return f"Invalid report_type. Use: annual, semi_annual, q1, q3."

    dart = _get_dart()
    resolved = _resolve_company(company)

    df = dart.finstate_all(resolved["corp_code"], year, reprt_code=reprt_code, fs_div=financial_statement_type)
    if df is None or (isinstance(df, pd.DataFrame) and df.empty):
        return f"No detailed financial statements found for {resolved['corp_name']} ({year}, {report_type})."

    return f"Full Financial Statements: {resolved['corp_name']} ({year} {report_type}, {financial_statement_type})\n\n{_df_to_text(df, max_rows=80)}"


# ============================================================
# DART Tools - Disclosures & Filings
# ============================================================

@mcp.tool
def search_filings(
    company: str,
    start_date: str = "",
    end_date: str = "",
    max_results: int = 20,
) -> str:
    """Search DART disclosure filings for a company.

    Args:
        company: Company name or stock code.
        start_date: Start date in YYYY-MM-DD format. Defaults to 30 days ago.
        end_date: End date in YYYY-MM-DD format. Defaults to today.
        max_results: Maximum number of results to return (default 20).
    """
    dart = _get_dart()
    resolved = _resolve_company(company)

    if not start_date:
        start_date = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")
    if not end_date:
        end_date = datetime.now().strftime("%Y-%m-%d")

    df = dart.list(resolved["corp_code"], start=start_date, end=end_date)
    if df is None or (isinstance(df, pd.DataFrame) and df.empty):
        return f"No filings found for {resolved['corp_name']} between {start_date} and {end_date}."

    result = df.head(max_results)
    return f"Filings for {resolved['corp_name']} ({start_date} to {end_date}):\n\n{_df_to_text(result)}"


# ============================================================
# DART Tools - Shareholding & Governance
# ============================================================

@mcp.tool
def get_major_shareholders(company: str) -> str:
    """Get major shareholder information for a company from the latest annual report.

    Args:
        company: Company name or stock code.
    """
    dart = _get_dart()
    resolved = _resolve_company(company)

    df = dart.major_holders(resolved["corp_code"])
    if df is None or (isinstance(df, pd.DataFrame) and df.empty):
        return f"No major shareholder data found for {resolved['corp_name']}."

    return f"Major Shareholders: {resolved['corp_name']}\n\n{_df_to_text(df)}"


@mcp.tool
def get_executive_compensation(company: str) -> str:
    """Get executive/director compensation information.

    Args:
        company: Company name or stock code.
    """
    dart = _get_dart()
    resolved = _resolve_company(company)

    df = dart.report(resolved["corp_code"], "개인별 보수지급 금액", "11011")
    if df is None or (isinstance(df, pd.DataFrame) and df.empty):
        return f"No executive compensation data found for {resolved['corp_name']}."

    return f"Executive Compensation: {resolved['corp_name']}\n\n{_df_to_text(df)}"


# ============================================================
# KRX Tools - Stock Prices
# ============================================================

@mcp.tool
def get_stock_price(
    ticker: str,
    start_date: str = "",
    end_date: str = "",
) -> str:
    """Get daily OHLCV stock price data from KRX.

    Args:
        ticker: Stock code (e.g. '005930' for Samsung Electronics).
        start_date: Start date YYYYMMDD format. Defaults to 3 months ago.
        end_date: End date YYYYMMDD format. Defaults to today.
    """
    from pykrx import stock

    if not end_date:
        end_date = datetime.now().strftime("%Y%m%d")
    if not start_date:
        start_date = (datetime.now() - timedelta(days=90)).strftime("%Y%m%d")

    df = stock.get_market_ohlcv_by_date(start_date, end_date, ticker)
    if df is None or df.empty:
        return f"No price data found for ticker {ticker} ({start_date} to {end_date})."

    df = df.reset_index()
    # pykrx returns Korean column names: 날짜, 시가, 고가, 저가, 종가, 거래량, 등락률
    col_map = {"날짜": "Date", "시가": "Open", "고가": "High", "저가": "Low",
               "종가": "Close", "거래량": "Volume", "거래대금": "Trading Value", "등락률": "Change %"}
    df = df.rename(columns=col_map)

    name = ""
    try:
        name = stock.get_market_ticker_name(ticker)
    except Exception:
        pass

    header = f"Stock Prices: {name} ({ticker})" if name else f"Stock Prices: {ticker}"
    return f"{header}\n{start_date} to {end_date}\n\n{_df_to_text(df)}"


@mcp.tool
def get_market_snapshot(market: str = "KOSPI", date: str = "") -> str:
    """Get a snapshot of all stock prices on a given date for a market.

    Args:
        market: 'KOSPI' or 'KOSDAQ'. Defaults to 'KOSPI'.
        date: Date in YYYYMMDD format. Defaults to today.
    """
    from pykrx import stock

    if not date:
        date = datetime.now().strftime("%Y%m%d")

    df = stock.get_market_ohlcv_by_ticker(date, market=market)
    if df is None or df.empty:
        return f"No market data for {market} on {date}. The market may have been closed."

    df = df.reset_index()
    col_map = {"티커": "Ticker", "시가": "Open", "고가": "High", "저가": "Low",
               "종가": "Close", "거래량": "Volume", "거래대금": "Trading Value", "등락률": "Change %"}
    df = df.rename(columns=col_map)
    # Rename the index column if it's unnamed
    if df.columns[0] not in col_map.values():
        df = df.rename(columns={df.columns[0]: "Ticker"})

    # Add company names
    names = []
    for t in df["Ticker"]:
        try:
            names.append(stock.get_market_ticker_name(t))
        except Exception:
            names.append("")
    df.insert(1, "Name", names)

    return f"Market Snapshot: {market} ({date})\nTotal: {len(df)} stocks\n\n{_df_to_text(df, max_rows=50)}"


@mcp.tool
def get_market_index(
    ticker: str = "1001",
    start_date: str = "",
    end_date: str = "",
) -> str:
    """Get market index data (e.g. KOSPI index).

    Args:
        ticker: Index ticker. '1001' for KOSPI, '2001' for KOSDAQ. Defaults to KOSPI.
        start_date: YYYYMMDD. Defaults to 3 months ago.
        end_date: YYYYMMDD. Defaults to today.
    """
    from pykrx import stock

    if not end_date:
        end_date = datetime.now().strftime("%Y%m%d")
    if not start_date:
        start_date = (datetime.now() - timedelta(days=90)).strftime("%Y%m%d")

    df = stock.get_index_ohlcv_by_date(start_date, end_date, ticker)
    if df is None or df.empty:
        return f"No index data found for {ticker}."

    df = df.reset_index()
    index_name = "KOSPI" if ticker == "1001" else "KOSDAQ" if ticker == "2001" else ticker
    return f"Market Index: {index_name}\n{start_date} to {end_date}\n\n{_df_to_text(df)}"


@mcp.tool
def get_stock_fundamental(
    ticker: str,
    start_date: str = "",
    end_date: str = "",
) -> str:
    """Get fundamental valuation data (PER, PBR, EPS, BPS, DIV) for a stock.

    Args:
        ticker: Stock code (e.g. '005930').
        start_date: YYYYMMDD. Defaults to 1 year ago.
        end_date: YYYYMMDD. Defaults to today.
    """
    from pykrx import stock

    if not end_date:
        end_date = datetime.now().strftime("%Y%m%d")
    if not start_date:
        start_date = (datetime.now() - timedelta(days=365)).strftime("%Y%m%d")

    df = stock.get_market_fundamental_by_date(start_date, end_date, ticker)
    if df is None or df.empty:
        return f"No fundamental data found for {ticker}."

    df = df.reset_index()

    name = ""
    try:
        name = stock.get_market_ticker_name(ticker)
    except Exception:
        pass

    header = f"Fundamentals: {name} ({ticker})" if name else f"Fundamentals: {ticker}"
    return f"{header}\n{start_date} to {end_date}\n\n{_df_to_text(df)}"


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8000"))
    mcp.run(transport="streamable-http", host="0.0.0.0", port=port)
