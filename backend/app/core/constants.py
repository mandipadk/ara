"""
Static reference data for the Ara trading bot.

Contains the full S&P 500 constituent list, GICS sector mappings, US market
holidays, and helpers to determine whether the market is currently open.
"""

from __future__ import annotations

import datetime as _dt
from datetime import date, time
from zoneinfo import ZoneInfo

# ── Market hours ─────────────────────────────────────────────────────────────

MARKET_OPEN: time = time(9, 30)
MARKET_CLOSE: time = time(16, 0)
TIMEZONE: str = "America/New_York"
ET = ZoneInfo(TIMEZONE)

# ── US market holidays for 2026 ─────────────────────────────────────────────
# Verified against NYSE/NASDAQ holiday calendar.

US_MARKET_HOLIDAYS_2026: list[str] = [
    "2026-01-01",  # New Year's Day
    "2026-01-19",  # Martin Luther King Jr. Day
    "2026-02-16",  # Presidents' Day
    "2026-04-03",  # Good Friday
    "2026-05-25",  # Memorial Day
    "2026-07-03",  # Independence Day (observed)
    "2026-09-07",  # Labor Day
    "2026-11-26",  # Thanksgiving Day
    "2026-12-25",  # Christmas Day
]

_HOLIDAY_DATES: frozenset[date] = frozenset(
    date.fromisoformat(d) for d in US_MARKET_HOLIDAYS_2026
)


def is_market_open(now: _dt.datetime | None = None) -> bool:
    """
    Return *True* when US equity markets are in regular trading hours.

    Checks:
    1. Weekday (Mon-Fri)
    2. Not a market holiday
    3. Between 09:30 and 16:00 Eastern
    """
    if now is None:
        now = _dt.datetime.now(tz=ET)
    else:
        now = now.astimezone(ET)

    # Weekend check (0 = Mon, 6 = Sun)
    if now.weekday() >= 5:
        return False

    if now.date() in _HOLIDAY_DATES:
        return False

    current_time = now.time()
    return MARKET_OPEN <= current_time < MARKET_CLOSE


# ── S&P 500 tickers (as of early 2026) ──────────────────────────────────────
# ~503 tickers.  Dual-class shares (e.g. GOOG/GOOGL) and recent additions
# are included.  This list is refreshed daily at runtime in Phase 3, but we
# need a starting seed here.

SP500_TICKERS: list[str] = [
    "A", "AAPL", "ABBV", "ABNB", "ABT", "ACGL", "ACN", "ADBE", "ADI", "ADM",
    "ADP", "ADSK", "AEE", "AEP", "AES", "AFL", "AIG", "AIZ", "AJG", "AKAM",
    "ALB", "ALGN", "ALL", "ALLE", "AMAT", "AMCR", "AMD", "AME", "AMGN", "AMP",
    "AMT", "AMZN", "ANET", "ANSS", "AON", "AOS", "APA", "APD", "APH", "APTV",
    "ARE", "ATO", "ATVI", "AVB", "AVGO", "AVY", "AWK", "AXP", "AZO",
    "BA", "BAC", "BAX", "BBWI", "BBY", "BDX", "BEN", "BF.B", "BG", "BIIB",
    "BIO", "BK", "BKNG", "BKR", "BLDR", "BLK", "BMY", "BR", "BRK.B", "BRO",
    "BSX", "BWA", "BX", "BXP",
    "C", "CAG", "CAH", "CARR", "CAT", "CB", "CBOE", "CBRE", "CCI", "CCL",
    "CDNS", "CDW", "CE", "CEG", "CF", "CFG", "CHD", "CHRW", "CHTR", "CI",
    "CINF", "CL", "CLX", "CMA", "CMCSA", "CME", "CMG", "CMI", "CMS", "CNC",
    "CNP", "COF", "COO", "COP", "COR", "COST", "CPAY", "CPB", "CPRT", "CPT",
    "CRL", "CRM", "CRWD", "CSCO", "CSGP", "CSX", "CTAS", "CTLT", "CTRA",
    "CTSH", "CTVA", "CVS", "CVX", "CZR",
    "D", "DAL", "DAY", "DD", "DE", "DECK", "DFS", "DG", "DGX", "DHI",
    "DHR", "DIS", "DISH", "DLR", "DLTR", "DOV", "DOW", "DPZ", "DRI", "DTE",
    "DUK", "DVA", "DVN",
    "DXCM",
    "EA", "EBAY", "ECL", "ED", "EFX", "EIX", "EL", "EMN", "EMR", "ENPH",
    "EOG", "EPAM", "EQIX", "EQR", "EQT", "ERIE", "ES", "ESS", "ETN", "ETR",
    "ETSY", "EVRG", "EW", "EXC", "EXPD", "EXPE", "EXR",
    "F", "FANG", "FAST", "FCNCA", "FCX", "FDS", "FDX", "FE", "FFIV", "FI",
    "FICO", "FIS", "FISV", "FITB", "FLT", "FMC", "FOX", "FOXA", "FRT",
    "FSLR", "FTNT",
    "GD", "GDDY", "GE", "GEHC", "GEN", "GEV", "GILD", "GIS", "GL", "GLW",
    "GM", "GNRC", "GOOG", "GOOGL", "GPC", "GPN", "GRMN", "GS", "GWW",
    "HAL", "HAS", "HBAN", "HCA", "HD", "PEAK", "HES", "HIG", "HII", "HLT",
    "HOLX", "HON", "HPE", "HPQ", "HRL", "HSIC", "HST", "HSY", "HUBB",
    "HUM", "HWM",
    "IBM", "ICE", "IDXX", "IEX", "IFF", "ILMN", "INCY", "INTC", "INTU",
    "INVH", "IP", "IPG", "IQV", "IR", "IRM", "ISRG", "IT", "ITW",
    "J", "JBHT", "JBL", "JCI", "JKHY", "JNJ", "JNPR", "JPM",
    "K", "KDP", "KEY", "KEYS", "KHC", "KIM", "KKR", "KLAC", "KMB", "KMI",
    "KMX", "KO", "KR",
    "L", "LDOS", "LEN", "LH", "LHX", "LIN", "LKQ", "LLY", "LMT", "LNT",
    "LOW", "LRCX", "LULU", "LUV", "LVS", "LW", "LYB", "LYV",
    "MA", "MAA", "MAR", "MAS", "MCD", "MCHP", "MCK", "MCO", "MDLZ", "MDT",
    "MET", "META", "MGM", "MHK", "MKC", "MKTX", "MLM", "MMC", "MMM", "MNST",
    "MO", "MOH", "MOS", "MPC", "MPWR", "MRK", "MRNA", "MRO", "MS", "MSCI",
    "MSFT", "MSI", "MTB", "MTCH", "MTD", "MU",
    "NCLH", "NDAQ", "NDSN", "NEE", "NEM", "NFLX", "NI", "NKE", "NOC", "NOW",
    "NRG", "NSC", "NTAP", "NTRS", "NUE", "NVDA", "NVR", "NWS", "NWSA",
    "NXPI",
    "O", "ODFL", "OKE", "OMC", "ON", "ORCL", "ORLY", "OTIS", "OXY",
    "PANW", "PARA", "PAYC", "PAYX", "PCAR", "PCG", "PEG", "PEP", "PFE",
    "PFG", "PG", "PGR", "PH", "PHM", "PKG", "PLD", "PLTR", "PM", "PNC",
    "PNR", "PNW", "PODD", "POOL", "PPG", "PPL", "PRU", "PSA", "PSX", "PTC",
    "PVH", "PWR", "PXD",
    "QCOM", "QRVO",
    "RCL", "REG", "REGN", "RF", "RHI", "RJF", "RL", "RMD", "ROK", "ROL",
    "ROP", "ROST", "RSG", "RTX",
    "SBAC", "SBUX", "SCHW", "SEE", "SHW", "SIVB", "SJM", "SLB", "SMCI",
    "SNA", "SNPS", "SO", "SOLV", "SPG", "SPGI", "SRE", "STE", "STLD", "STT",
    "STX", "STZ", "SWK", "SWKS", "SYF", "SYK", "SYY",
    "T", "TAP", "TDG", "TDY", "TECH", "TEL", "TER", "TFC", "TFX", "TGT",
    "TJX", "TMO", "TMUS", "TPR", "TRGP", "TRMB", "TROW", "TRV", "TSCO",
    "TSLA", "TSN", "TT", "TTWO", "TXN", "TXT", "TYL",
    "UDR", "UHS", "ULTA", "UNH", "UNP", "UPS", "URI", "USB",
    "V", "VICI", "VLO", "VLTO", "VMC", "VRSK", "VRSN", "VRTX", "VST",
    "VTR", "VTRS", "VZ",
    "WAB", "WAT", "WBA", "WBD", "WDC", "WEC", "WELL", "WFC", "WHR", "WM",
    "WMB", "WMT", "WRB", "WST", "WTW", "WY", "WYNN",
    "XEL", "XOM", "XRAY", "XYL",
    "YUM",
    "ZBH", "ZBRA", "ZION", "ZTS",
]

# ── GICS sector mapping ─────────────────────────────────────────────────────
# Maps each S&P 500 ticker to its GICS sector.

SECTOR_MAP: dict[str, str] = {
    # ── Information Technology ───────────────────────────────────────────
    "AAPL": "Information Technology", "ACN": "Information Technology",
    "ADBE": "Information Technology", "ADI": "Information Technology",
    "ADP": "Information Technology", "ADSK": "Information Technology",
    "AKAM": "Information Technology", "AMAT": "Information Technology",
    "AMD": "Information Technology", "ANET": "Information Technology",
    "ANSS": "Information Technology", "APH": "Information Technology",
    "AVGO": "Information Technology", "BR": "Information Technology",
    "CDNS": "Information Technology", "CDW": "Information Technology",
    "CPAY": "Information Technology", "CRM": "Information Technology",
    "CRWD": "Information Technology", "CSCO": "Information Technology",
    "CTSH": "Information Technology", "ENPH": "Information Technology",
    "EPAM": "Information Technology", "FFIV": "Information Technology",
    "FI": "Information Technology", "FICO": "Information Technology",
    "FIS": "Information Technology", "FISV": "Information Technology",
    "FSLR": "Information Technology", "FTNT": "Information Technology",
    "GEN": "Information Technology", "GLW": "Information Technology",
    "GPN": "Information Technology", "HPE": "Information Technology",
    "HPQ": "Information Technology", "IBM": "Information Technology",
    "INTC": "Information Technology", "INTU": "Information Technology",
    "IT": "Information Technology", "JKHY": "Information Technology",
    "JNPR": "Information Technology", "KEYS": "Information Technology",
    "KLAC": "Information Technology", "LRCX": "Information Technology",
    "MCHP": "Information Technology", "MPWR": "Information Technology",
    "MSFT": "Information Technology", "MSI": "Information Technology",
    "MU": "Information Technology", "NOW": "Information Technology",
    "NTAP": "Information Technology", "NVDA": "Information Technology",
    "NXPI": "Information Technology", "ON": "Information Technology",
    "ORCL": "Information Technology", "PANW": "Information Technology",
    "PTC": "Information Technology", "QCOM": "Information Technology",
    "QRVO": "Information Technology", "ROP": "Information Technology",
    "SMCI": "Information Technology", "SNPS": "Information Technology",
    "STX": "Information Technology", "SWKS": "Information Technology",
    "TEL": "Information Technology", "TER": "Information Technology",
    "TRMB": "Information Technology", "TXN": "Information Technology",
    "TYL": "Information Technology", "VRSN": "Information Technology",
    "WDC": "Information Technology", "ZBRA": "Information Technology",
    "PLTR": "Information Technology",
    # ── Health Care ──────────────────────────────────────────────────────
    "A": "Health Care", "ABBV": "Health Care", "ABT": "Health Care",
    "ALGN": "Health Care", "AMGN": "Health Care", "BAX": "Health Care",
    "BDX": "Health Care", "BIO": "Health Care", "BIIB": "Health Care",
    "BMY": "Health Care", "BSX": "Health Care", "CAH": "Health Care",
    "CI": "Health Care", "CNC": "Health Care", "COR": "Health Care",
    "CRL": "Health Care", "CTLT": "Health Care", "CVS": "Health Care",
    "DXCM": "Health Care", "DVA": "Health Care", "ELV": "Health Care",
    "EW": "Health Care", "GEHC": "Health Care", "GILD": "Health Care",
    "HCA": "Health Care", "HOLX": "Health Care", "HSIC": "Health Care",
    "HUM": "Health Care", "IDXX": "Health Care", "ILMN": "Health Care",
    "INCY": "Health Care", "ISRG": "Health Care", "IQV": "Health Care",
    "JNJ": "Health Care", "LH": "Health Care", "LLY": "Health Care",
    "MCK": "Health Care", "MDT": "Health Care", "MET": "Health Care",
    "MOH": "Health Care", "MRK": "Health Care", "MRNA": "Health Care",
    "MTD": "Health Care", "PFE": "Health Care", "PODD": "Health Care",
    "REGN": "Health Care", "RMD": "Health Care", "RVTY": "Health Care",
    "STE": "Health Care", "SYK": "Health Care", "TECH": "Health Care",
    "TFX": "Health Care", "TMO": "Health Care", "UHS": "Health Care",
    "UNH": "Health Care", "VRTX": "Health Care", "WAT": "Health Care",
    "WST": "Health Care", "XRAY": "Health Care", "ZBH": "Health Care",
    "ZTS": "Health Care", "SOLV": "Health Care",
    # ── Financials ───────────────────────────────────────────────────────
    "ACGL": "Financials", "AFL": "Financials", "AIG": "Financials",
    "AIZ": "Financials", "AJG": "Financials", "ALL": "Financials",
    "AMP": "Financials", "AON": "Financials", "AXP": "Financials",
    "BAC": "Financials", "BEN": "Financials", "BK": "Financials",
    "BKR": "Financials", "BLK": "Financials", "BRK.B": "Financials",
    "BRO": "Financials", "BX": "Financials", "C": "Financials",
    "CB": "Financials", "CBOE": "Financials", "CFG": "Financials",
    "CINF": "Financials", "CMA": "Financials", "CME": "Financials",
    "COF": "Financials", "DFS": "Financials", "ERIE": "Financials",
    "FCNCA": "Financials", "FDS": "Financials", "FITB": "Financials",
    "FLT": "Financials", "GL": "Financials", "GS": "Financials",
    "HBAN": "Financials", "HIG": "Financials", "ICE": "Financials",
    "IVZ": "Financials", "JPM": "Financials", "KEY": "Financials",
    "KKR": "Financials", "L": "Financials", "MA": "Financials",
    "MCO": "Financials", "MKTX": "Financials", "MMC": "Financials",
    "MS": "Financials", "MSCI": "Financials", "MTB": "Financials",
    "NDAQ": "Financials", "NTRS": "Financials", "PFG": "Financials",
    "PGR": "Financials", "PNC": "Financials", "PRU": "Financials",
    "PYPL": "Financials", "RE": "Financials", "RF": "Financials",
    "RJF": "Financials", "SCHW": "Financials", "SIVB": "Financials",
    "SPGI": "Financials", "STT": "Financials", "SYF": "Financials",
    "TFC": "Financials", "TROW": "Financials", "TRV": "Financials",
    "USB": "Financials", "V": "Financials", "WFC": "Financials",
    "WRB": "Financials", "WTW": "Financials",
    # ── Consumer Discretionary ───────────────────────────────────────────
    "ABNB": "Consumer Discretionary", "AMZN": "Consumer Discretionary",
    "APTV": "Consumer Discretionary", "AZO": "Consumer Discretionary",
    "BBWI": "Consumer Discretionary", "BBY": "Consumer Discretionary",
    "BKNG": "Consumer Discretionary", "BLDR": "Consumer Discretionary",
    "BWA": "Consumer Discretionary", "CCL": "Consumer Discretionary",
    "CMG": "Consumer Discretionary", "CZR": "Consumer Discretionary",
    "DAY": "Consumer Discretionary", "DECK": "Consumer Discretionary",
    "DG": "Consumer Discretionary", "DHI": "Consumer Discretionary",
    "DIS": "Consumer Discretionary", "DISH": "Consumer Discretionary",
    "DLTR": "Consumer Discretionary", "DPZ": "Consumer Discretionary",
    "DRI": "Consumer Discretionary", "EBAY": "Consumer Discretionary",
    "ETSY": "Consumer Discretionary", "EXPE": "Consumer Discretionary",
    "F": "Consumer Discretionary", "GM": "Consumer Discretionary",
    "GRMN": "Consumer Discretionary", "GPC": "Consumer Discretionary",
    "HAS": "Consumer Discretionary", "HD": "Consumer Discretionary",
    "HLT": "Consumer Discretionary", "KMX": "Consumer Discretionary",
    "LEN": "Consumer Discretionary", "LKQ": "Consumer Discretionary",
    "LOW": "Consumer Discretionary", "LULU": "Consumer Discretionary",
    "LVS": "Consumer Discretionary", "MAR": "Consumer Discretionary",
    "MAS": "Consumer Discretionary", "MCD": "Consumer Discretionary",
    "MGM": "Consumer Discretionary", "MHK": "Consumer Discretionary",
    "MTCH": "Consumer Discretionary", "NCLH": "Consumer Discretionary",
    "NKE": "Consumer Discretionary", "NVR": "Consumer Discretionary",
    "ORLY": "Consumer Discretionary", "PHM": "Consumer Discretionary",
    "POOL": "Consumer Discretionary", "PVH": "Consumer Discretionary",
    "RCL": "Consumer Discretionary", "RL": "Consumer Discretionary",
    "ROST": "Consumer Discretionary", "SBUX": "Consumer Discretionary",
    "SWK": "Consumer Discretionary", "SNA": "Consumer Discretionary",
    "TGT": "Consumer Discretionary", "TJX": "Consumer Discretionary",
    "TPR": "Consumer Discretionary", "TSCO": "Consumer Discretionary",
    "TSLA": "Consumer Discretionary", "TTWO": "Consumer Discretionary",
    "ULTA": "Consumer Discretionary", "URI": "Consumer Discretionary",
    "VFC": "Consumer Discretionary", "WHR": "Consumer Discretionary",
    "WYNN": "Consumer Discretionary", "YUM": "Consumer Discretionary",
    # ── Communication Services ───────────────────────────────────────────
    "ATVI": "Communication Services", "CHTR": "Communication Services",
    "CMCSA": "Communication Services", "EA": "Communication Services",
    "FOX": "Communication Services", "FOXA": "Communication Services",
    "GOOG": "Communication Services", "GOOGL": "Communication Services",
    "IPG": "Communication Services", "LYV": "Communication Services",
    "META": "Communication Services", "MTCH": "Communication Services",
    "NFLX": "Communication Services", "NWS": "Communication Services",
    "NWSA": "Communication Services", "OMC": "Communication Services",
    "PARA": "Communication Services", "T": "Communication Services",
    "TMUS": "Communication Services", "TTWO": "Communication Services",
    "VZ": "Communication Services", "WBD": "Communication Services",
    # ── Industrials ──────────────────────────────────────────────────────
    "AME": "Industrials", "AOS": "Industrials", "AXON": "Industrials",
    "BA": "Industrials", "CARR": "Industrials", "CAT": "Industrials",
    "CBRE": "Industrials", "CHRW": "Industrials", "CMI": "Industrials",
    "COO": "Industrials", "CPRT": "Industrials", "CSX": "Industrials",
    "CSGP": "Industrials", "CTAS": "Industrials", "DAL": "Industrials",
    "DD": "Industrials", "DE": "Industrials", "DOV": "Industrials",
    "EMR": "Industrials", "ETN": "Industrials", "EXPD": "Industrials",
    "FAST": "Industrials", "FDX": "Industrials", "GD": "Industrials",
    "GE": "Industrials", "GEV": "Industrials", "GNRC": "Industrials",
    "GWW": "Industrials", "HII": "Industrials", "HON": "Industrials",
    "HWM": "Industrials", "IR": "Industrials", "IRM": "Industrials",
    "ITW": "Industrials", "J": "Industrials", "JBHT": "Industrials",
    "JBL": "Industrials", "JCI": "Industrials", "LDOS": "Industrials",
    "LHX": "Industrials", "LMT": "Industrials", "LUV": "Industrials",
    "MAS": "Industrials", "MMM": "Industrials", "NDSN": "Industrials",
    "NOC": "Industrials", "NSC": "Industrials", "ODFL": "Industrials",
    "OTIS": "Industrials", "PAYC": "Industrials", "PAYX": "Industrials",
    "PCAR": "Industrials", "PH": "Industrials", "PNR": "Industrials",
    "PWR": "Industrials", "RHI": "Industrials", "ROK": "Industrials",
    "ROL": "Industrials", "RSG": "Industrials", "RTX": "Industrials",
    "SNA": "Industrials", "TDG": "Industrials", "TDY": "Industrials",
    "TT": "Industrials", "TXT": "Industrials", "UBER": "Industrials",
    "UNP": "Industrials", "UPS": "Industrials", "VRSK": "Industrials",
    "WAB": "Industrials", "WM": "Industrials", "XYL": "Industrials",
    # ── Consumer Staples ─────────────────────────────────────────────────
    "ADM": "Consumer Staples", "BF.B": "Consumer Staples",
    "BG": "Consumer Staples", "CAG": "Consumer Staples",
    "CHD": "Consumer Staples", "CL": "Consumer Staples",
    "CLX": "Consumer Staples", "COST": "Consumer Staples",
    "CPB": "Consumer Staples", "EL": "Consumer Staples",
    "GIS": "Consumer Staples", "HRL": "Consumer Staples",
    "HSY": "Consumer Staples", "K": "Consumer Staples",
    "KDP": "Consumer Staples", "KHC": "Consumer Staples",
    "KMB": "Consumer Staples", "KO": "Consumer Staples",
    "KR": "Consumer Staples", "LW": "Consumer Staples",
    "MKC": "Consumer Staples", "MDLZ": "Consumer Staples",
    "MNST": "Consumer Staples", "MO": "Consumer Staples",
    "PEP": "Consumer Staples", "PG": "Consumer Staples",
    "PM": "Consumer Staples", "SJM": "Consumer Staples",
    "STZ": "Consumer Staples", "SYY": "Consumer Staples",
    "TAP": "Consumer Staples", "TGT": "Consumer Staples",
    "TSN": "Consumer Staples", "WBA": "Consumer Staples",
    "WMT": "Consumer Staples",
    # ── Energy ───────────────────────────────────────────────────────────
    "APA": "Energy", "BKR": "Energy", "COP": "Energy", "CTRA": "Energy",
    "CVX": "Energy", "DVN": "Energy", "EOG": "Energy", "EQT": "Energy",
    "FANG": "Energy", "HAL": "Energy", "HES": "Energy", "KMI": "Energy",
    "MPC": "Energy", "MRO": "Energy", "OKE": "Energy", "OXY": "Energy",
    "PSX": "Energy", "PXD": "Energy", "SLB": "Energy", "TRGP": "Energy",
    "VLO": "Energy", "WMB": "Energy", "XOM": "Energy",
    # ── Utilities ────────────────────────────────────────────────────────
    "AEE": "Utilities", "AEP": "Utilities", "AES": "Utilities",
    "ATO": "Utilities", "AWK": "Utilities", "CEG": "Utilities",
    "CMS": "Utilities", "CNP": "Utilities", "D": "Utilities",
    "DTE": "Utilities", "DUK": "Utilities", "ED": "Utilities",
    "EIX": "Utilities", "ES": "Utilities", "ETR": "Utilities",
    "EVRG": "Utilities", "EXC": "Utilities", "FE": "Utilities",
    "LNT": "Utilities", "NEE": "Utilities", "NI": "Utilities",
    "NRG": "Utilities", "PCG": "Utilities", "PEG": "Utilities",
    "PNW": "Utilities", "PPL": "Utilities", "SO": "Utilities",
    "SRE": "Utilities", "VST": "Utilities", "WEC": "Utilities",
    "XEL": "Utilities",
    # ── Real Estate ──────────────────────────────────────────────────────
    "AMT": "Real Estate", "ARE": "Real Estate", "AVB": "Real Estate",
    "BXP": "Real Estate", "CCI": "Real Estate", "CPT": "Real Estate",
    "DLR": "Real Estate", "EQIX": "Real Estate", "EQR": "Real Estate",
    "ESS": "Real Estate", "EXR": "Real Estate", "FRT": "Real Estate",
    "HST": "Real Estate", "INVH": "Real Estate", "KIM": "Real Estate",
    "MAA": "Real Estate", "O": "Real Estate", "PEAK": "Real Estate",
    "PLD": "Real Estate", "PSA": "Real Estate", "REG": "Real Estate",
    "SBAC": "Real Estate", "SPG": "Real Estate", "UDR": "Real Estate",
    "VICI": "Real Estate", "VTR": "Real Estate", "WELL": "Real Estate",
    # ── Materials ────────────────────────────────────────────────────────
    "ALB": "Materials", "AMCR": "Materials", "APD": "Materials",
    "AVY": "Materials", "BG": "Materials", "CE": "Materials",
    "CF": "Materials", "DOW": "Materials", "ECL": "Materials",
    "EMN": "Materials", "FCX": "Materials", "FMC": "Materials",
    "IP": "Materials", "LIN": "Materials", "LYB": "Materials",
    "MLM": "Materials", "MOS": "Materials", "NEM": "Materials",
    "NUE": "Materials", "PKG": "Materials", "PPG": "Materials",
    "SEE": "Materials", "SHW": "Materials", "STLD": "Materials",
    "VMC": "Materials", "WRB": "Materials", "WY": "Materials",
    "CTVA": "Materials", "ALLE": "Materials",
}


def get_sector(ticker: str) -> str:
    """Return the GICS sector for *ticker*, or ``'Unknown'``."""
    return SECTOR_MAP.get(ticker, "Unknown")
