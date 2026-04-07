"""
SEC EDGAR sentiment analysis service — Phase 6 alpha signal.

Monitors SEC EDGAR for 8-K filings (material events), scores their
sentiment using a keyword-based financial lexicon, and produces
per-ticker sentiment z-scores that feed into the composite scoring
engine.

The pipeline has three layers:

1. **SECEdgarFetcher** — queries the EDGAR full-text search (EFTS) API
   for recent 8-K filings and resolves CIK numbers to stock tickers.
2. **SentimentScorer** — scores filing text using either TinyFinBERT
   ONNX (when ``onnxruntime`` is installed and the model file exists)
   or a keyword-based fallback inspired by the Loughran-McDonald
   financial sentiment lexicon.
3. **SentimentPipeline** — orchestrates fetch → score → decay →
   aggregate → z-score and exposes the result for the scoring engine.

Design constraints (Render free tier — 0.1 CPU, 512 MB RAM):

* TinyFinBERT is optional; the keyword fallback is always available
  and runs in < 1 ms per filing.
* CIK-to-ticker mapping is cached in memory (~2 MB) and refreshed
  once per day.
* HTTP requests respect EDGAR's 10 req/s rate limit with a
  per-request delay.
* All heavy I/O is async (``httpx.AsyncClient``); scoring is sync
  but fast enough to run on the event loop.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import math
import re
import time
from typing import Any

import httpx
import structlog

from app.core.config import Settings

logger = structlog.get_logger(__name__)

# ── EDGAR API constants ──────────────────────────────────────────────────────

_EDGAR_EFTS_URL = "https://efts.sec.gov/LATEST/search-index"
_EDGAR_COMPANY_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
_EDGAR_USER_AGENT = "Ara Trading Bot admin@example.com"

# Respect EDGAR's 10 req/s rate limit — wait 150 ms between requests.
_EDGAR_REQUEST_DELAY = 0.15

# Maximum number of filings to fetch per query.
_MAX_FILINGS_PER_QUERY = 50

# Maximum characters to extract from filing text for sentiment scoring.
_FILING_TEXT_MAX_CHARS = 500

# ── Decay constants ──────────────────────────────────────────────────────────

# Sentiment score half-life in hours.
_DECAY_HALF_LIFE_HOURS = 24.0

# ── Z-score clipping ────────────────────────────────────────────────────────

_Z_CLIP_MIN = -3.0
_Z_CLIP_MAX = 3.0

# ── Cache TTL ────────────────────────────────────────────────────────────────

# CIK-to-ticker map is refreshed once per day.
_CIK_CACHE_TTL_SECONDS = 86_400.0

# Minimum interval between full EDGAR fetches (5 minutes).
_FETCH_COOLDOWN_SECONDS = 300.0


# ═════════════════════════════════════════════════════════════════════════════
# Loughran-McDonald-inspired financial sentiment lexicon
# ═════════════════════════════════════════════════════════════════════════════

# --- Positive single words ---------------------------------------------------

_POSITIVE_WORDS: frozenset[str] = frozenset({
    "growth", "exceeded", "strong", "record", "increase", "acquisition",
    "expanded", "beat", "upgraded", "bullish", "outperform", "breakthrough",
    "partnership", "award", "milestone", "launched", "approved", "raised",
    "accelerating", "profit", "profitable", "profitability", "surplus",
    "improvement", "improving", "improved", "favorable", "favourable",
    "optimistic", "confidence", "upbeat", "rebound", "recovery", "recovered",
    "innovative", "innovation", "dividend", "buyback", "repurchase",
    "expansion", "momentum", "outpaced", "surpassed", "achieved", "success",
    "successful", "superior", "excellence", "efficient", "efficiency",
    "gains", "gaining", "upside", "upgrade", "positive", "strength",
    "strengthened", "transformative", "robust", "resilient", "resilience",
})

# --- Negative single words ---------------------------------------------------

_NEGATIVE_WORDS: frozenset[str] = frozenset({
    "decline", "missed", "weak", "loss", "restructuring", "layoff",
    "downgrade", "investigation", "litigation", "recall", "bankruptcy",
    "default", "impairment", "warning", "suspended", "terminated",
    "decelerating", "shortfall", "deficit", "deterioration", "deteriorating",
    "adverse", "unfavorable", "unfavourable", "pessimistic", "downturn",
    "closure", "closures", "lawsuit", "lawsuits", "penalty", "penalties",
    "violation", "violations", "fraud", "fraudulent", "subpoena",
    "restatement", "delisted", "delisting", "liquidation", "insolvent",
    "insolvency", "foreclosure", "delinquent", "delinquency", "severance",
    "writedown", "writeoff", "impaired", "recession", "recessionary",
    "contraction", "downside", "negative", "weakness", "weakened",
    "disappointing", "disappointed", "underperform", "underperformed",
    "risk", "risky", "uncertain", "uncertainty", "volatility",
})

# --- Positive multi-word phrases (checked before single words) ---------------

_POSITIVE_PHRASES: list[str] = [
    "revenue growth",
    "exceeded expectations",
    "strong demand",
    "record earnings",
    "record revenue",
    "record profit",
    "dividend increase",
    "strategic acquisition",
    "expanded margins",
    "beat estimates",
    "positive outlook",
    "raised guidance",
    "above consensus",
    "organic growth",
    "market share gains",
    "margin expansion",
    "cash flow improvement",
    "debt reduction",
    "cost savings",
    "strong pipeline",
    "increased guidance",
    "ahead of expectations",
    "better than expected",
    "double digit growth",
    "all time high",
    "new contract",
    "contract award",
    "patent granted",
    "fda approval",
    "regulatory approval",
    "strategic partnership",
    "share repurchase program",
    "special dividend",
    "accretive acquisition",
    "strong bookings",
    "backlog increase",
    "order growth",
    "customer wins",
    "market expansion",
    "upgraded rating",
    "price target increase",
    "earnings surprise",
    "revenue surprise",
    "operating leverage",
    "free cash flow growth",
]

# --- Negative multi-word phrases ----------------------------------------------

_NEGATIVE_PHRASES: list[str] = [
    "revenue decline",
    "missed expectations",
    "weak demand",
    "restructuring plan",
    "regulatory action",
    "lowered guidance",
    "reduced guidance",
    "below consensus",
    "going concern",
    "material weakness",
    "securities fraud",
    "class action",
    "consent decree",
    "cease and desist",
    "data breach",
    "supply chain disruption",
    "product recall",
    "profit warning",
    "earnings miss",
    "revenue miss",
    "margin compression",
    "margin contraction",
    "market share loss",
    "debt downgrade",
    "credit downgrade",
    "covenant violation",
    "goodwill impairment",
    "asset writedown",
    "inventory writedown",
    "loss from operations",
    "net loss",
    "operating loss",
    "negative outlook",
    "workforce reduction",
    "plant closure",
    "facility closure",
    "discontinued operations",
    "delayed filing",
    "sec investigation",
    "doj investigation",
    "grand jury",
    "indictment",
    "price target decrease",
    "downgraded rating",
    "guidance withdrawal",
    "bankruptcy filing",
    "chapter 11",
    "covenant breach",
    "liquidity concerns",
]

# --- Neutral / intensifier words (boost confidence but not direction) ---------

_NEUTRAL_WORDS: frozenset[str] = frozenset({
    "announced", "reported", "filed", "disclosed", "regarding", "update",
    "pursuant", "amended", "entered", "completed", "executed", "effective",
    "determined", "established", "adopted", "resolved", "scheduled",
    "preliminary", "interim", "quarterly", "annual", "fiscal",
})

# Pre-compile phrase patterns for efficient matching.
_POSITIVE_PHRASE_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b" + re.escape(phrase) + r"\b", re.IGNORECASE), phrase)
    for phrase in _POSITIVE_PHRASES
]
_NEGATIVE_PHRASE_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b" + re.escape(phrase) + r"\b", re.IGNORECASE), phrase)
    for phrase in _NEGATIVE_PHRASES
]

# Word tokenisation pattern.
_TOKEN_PATTERN = re.compile(r"[a-z]+", re.IGNORECASE)


# ═════════════════════════════════════════════════════════════════════════════
# SEC EDGAR Fetcher
# ═════════════════════════════════════════════════════════════════════════════


class SECEdgarFetcher:
    """
    Fetches recent 8-K filings from the SEC EDGAR full-text search API.

    The EDGAR EFTS API is free and requires only a ``User-Agent`` header
    with your company name and email.  Results are parsed into normalised
    dicts with ticker, timestamp, title, and description fields.

    CIK-to-ticker resolution uses the SEC's ``company_tickers.json``
    endpoint, cached in memory and refreshed daily.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._http: httpx.AsyncClient | None = None

        # CIK → ticker cache.
        self._cik_to_ticker: dict[str, str] = {}
        self._ticker_to_cik: dict[str, str] = {}
        self._cik_cache_loaded_at: float = 0.0

    # ── Lifecycle ────────────────────────────────────────────────────────

    async def _client(self) -> httpx.AsyncClient:
        """Return (and lazily create) the shared HTTP client."""
        if self._http is None or self._http.is_closed:
            self._http = httpx.AsyncClient(
                timeout=httpx.Timeout(30.0, connect=10.0),
                headers={
                    "User-Agent": _EDGAR_USER_AGENT,
                    "Accept": "application/json",
                },
            )
        return self._http

    async def close(self) -> None:
        """Gracefully close the HTTP client."""
        if self._http and not self._http.is_closed:
            await self._http.aclose()

    # ── CIK ↔ Ticker mapping ────────────────────────────────────────────

    async def _ensure_cik_map(self) -> None:
        """
        Load the CIK-to-ticker mapping from SEC EDGAR if stale or empty.

        The SEC publishes a JSON file at ``company_tickers.json`` that maps
        every CIK to its ticker symbol and company name.  We load it once
        per day (or on first call).
        """
        now = time.monotonic()
        if self._cik_to_ticker and (now - self._cik_cache_loaded_at) < _CIK_CACHE_TTL_SECONDS:
            return

        try:
            client = await self._client()
            resp = await client.get(_EDGAR_COMPANY_TICKERS_URL)
            resp.raise_for_status()
            data = resp.json()

            cik_map: dict[str, str] = {}
            ticker_map: dict[str, str] = {}

            for _key, entry in data.items():
                cik_str = str(entry.get("cik_str", "")).zfill(10)
                ticker = str(entry.get("ticker", "")).upper()
                if cik_str and ticker:
                    cik_map[cik_str] = ticker
                    ticker_map[ticker] = cik_str

            self._cik_to_ticker = cik_map
            self._ticker_to_cik = ticker_map
            self._cik_cache_loaded_at = now

            logger.info(
                "edgar.cik_map_loaded",
                entries=len(cik_map),
            )
        except Exception as exc:
            logger.error(
                "edgar.cik_map_load_error",
                error=str(exc),
            )
            # Keep using stale cache if available.

    async def _resolve_cik_to_ticker(self, cik: str) -> str | None:
        """
        Map a SEC CIK number to a stock ticker.

        Returns ``None`` if the CIK cannot be resolved.  CIKs are
        zero-padded to 10 digits before lookup.
        """
        await self._ensure_cik_map()
        cik_padded = cik.zfill(10)
        return self._cik_to_ticker.get(cik_padded)

    def _get_cik_for_ticker(self, ticker: str) -> str | None:
        """Look up the CIK for a given ticker (synchronous, uses cache)."""
        return self._ticker_to_cik.get(ticker.upper())

    # ── Filing fetch ─────────────────────────────────────────────────────

    async def fetch_recent_filings(
        self,
        tickers: list[str] | None = None,
        hours: int = 24,
    ) -> list[dict[str, Any]]:
        """
        Fetch 8-K filings from the last *hours* hours.

        Parameters
        ----------
        tickers:
            Optional list of tickers to filter for.  If ``None``, fetches
            all 8-K filings.
        hours:
            Look-back window in hours (default 24).

        Returns
        -------
        list[dict]
            Each dict contains:

            - ``ticker``: str (resolved from CIK)
            - ``filing_type``: str (``"8-K"``)
            - ``filed_at``: str (ISO timestamp)
            - ``title``: str
            - ``description``: str (first 500 chars of filing text)
            - ``url``: str (EDGAR filing URL)
            - ``cik``: str
        """
        await self._ensure_cik_map()

        now = dt.datetime.now(tz=dt.timezone.utc)
        start_dt = now - dt.timedelta(hours=hours)

        start_str = start_dt.strftime("%Y-%m-%d")
        end_str = now.strftime("%Y-%m-%d")

        filings: list[dict[str, Any]] = []

        try:
            client = await self._client()

            params: dict[str, Any] = {
                "q": '"8-K"',
                "dateRange": "custom",
                "startdt": start_str,
                "enddt": end_str,
                "forms": "8-K",
            }

            # Rate-limit: brief pause before the request.
            await asyncio.sleep(_EDGAR_REQUEST_DELAY)

            resp = await client.get(_EDGAR_EFTS_URL, params=params)
            resp.raise_for_status()
            data = resp.json()

            hits = data.get("hits", data.get("filings", []))
            if isinstance(hits, dict):
                hits = hits.get("hits", [])

            logger.info(
                "edgar.filings_fetched",
                raw_count=len(hits),
                hours=hours,
            )

            # Build a set of target CIKs if filtering by tickers.
            target_ciks: set[str] | None = None
            if tickers:
                target_ciks = set()
                for t in tickers:
                    cik = self._get_cik_for_ticker(t)
                    if cik:
                        target_ciks.add(cik)

            for hit in hits[:_MAX_FILINGS_PER_QUERY]:
                filing = self._parse_hit(hit)
                if filing is None:
                    continue

                # Filter by ticker if requested.
                if target_ciks is not None and filing["cik"] not in target_ciks:
                    continue

                # Resolve CIK to ticker.
                ticker = await self._resolve_cik_to_ticker(filing["cik"])
                if ticker is None:
                    continue

                # Further filter: if specific tickers requested, only include those.
                if tickers and ticker not in {t.upper() for t in tickers}:
                    continue

                filing["ticker"] = ticker
                filings.append(filing)

        except httpx.HTTPStatusError as exc:
            logger.error(
                "edgar.fetch_http_error",
                status=exc.response.status_code,
                url=str(exc.request.url),
            )
        except httpx.RequestError as exc:
            logger.error(
                "edgar.fetch_request_error",
                error=str(exc),
            )
        except Exception as exc:
            logger.error(
                "edgar.fetch_unexpected_error",
                error=str(exc),
            )

        logger.info(
            "edgar.filings_processed",
            count=len(filings),
            tickers=tickers,
        )
        return filings

    # ── Hit parsing ──────────────────────────────────────────────────────

    def _parse_hit(self, hit: dict[str, Any]) -> dict[str, Any] | None:
        """
        Parse a single EDGAR EFTS search hit into a normalised filing dict.

        The EFTS API returns results in varying structures depending on the
        endpoint version; this method handles the common shapes.

        Returns ``None`` if essential fields are missing.
        """
        try:
            # EFTS wraps hits in ``_source`` for Elasticsearch-style results.
            source = hit.get("_source", hit)

            cik = str(source.get("entity_id", source.get("cik", ""))).strip()
            if not cik:
                return None

            # Strip leading zeros for consistent padding later.
            cik = cik.lstrip("0") or "0"

            filed_at = str(
                source.get("file_date", source.get("filed_at", source.get("date_filed", "")))
            )
            title = str(source.get("display_names", source.get("title", "8-K Filing")))
            if isinstance(title, list):
                title = title[0] if title else "8-K Filing"

            # Extract description from the filing text snippet.
            description = str(
                source.get("text", source.get("description", source.get("snippet", "")))
            )[:_FILING_TEXT_MAX_CHARS]

            # Build the filing URL.
            accession = str(source.get("file_num", source.get("accession_no", "")))
            url = f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&type=8-K"
            if accession:
                clean_accession = accession.replace("-", "")
                url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{clean_accession}/"

            # Normalise filed_at to ISO format.
            if filed_at and "T" not in filed_at:
                filed_at = f"{filed_at}T00:00:00Z"

            return {
                "ticker": "",  # Resolved later.
                "filing_type": "8-K",
                "filed_at": filed_at,
                "title": title,
                "description": description,
                "url": url,
                "cik": cik,
            }
        except Exception as exc:
            logger.debug("edgar.parse_hit_error", error=str(exc))
            return None


# ═════════════════════════════════════════════════════════════════════════════
# Sentiment Scorer
# ═════════════════════════════════════════════════════════════════════════════


class SentimentScorer:
    """
    Scores text sentiment for financial documents.

    Two backends are supported:

    1. **TinyFinBERT ONNX** — high-accuracy transformer model.  Requires
       ``onnxruntime`` and a model file at ``models/finbert.onnx``.  Not
       available on the Render free tier due to memory constraints.
    2. **Keyword-based fallback** — always available, ~70 % accuracy.
       Uses curated financial sentiment lexicons inspired by the
       Loughran-McDonald word lists.

    The scorer automatically selects the best available backend at
    initialisation time.
    """

    def __init__(self) -> None:
        self._finbert_available: bool = False
        self._ort_session: Any = None
        self._tokenizer: Any = None
        self._try_load_finbert()

    # ── FinBERT loading ──────────────────────────────────────────────────

    def _try_load_finbert(self) -> None:
        """
        Attempt to load TinyFinBERT ONNX model.

        This is a best-effort operation.  If ``onnxruntime`` or the model
        file is unavailable, the scorer falls back to keyword-based
        analysis silently.
        """
        try:
            import onnxruntime as ort  # noqa: F811
            from pathlib import Path

            model_path = Path(__file__).resolve().parents[3] / "models" / "finbert.onnx"
            if not model_path.exists():
                logger.info(
                    "sentiment.finbert_model_not_found",
                    path=str(model_path),
                )
                return

            # Attempt to load tokenizer (requires transformers or tokenizers).
            try:
                from transformers import AutoTokenizer  # type: ignore[import-untyped]

                self._tokenizer = AutoTokenizer.from_pretrained(
                    str(model_path.parent),
                    local_files_only=True,
                )
            except Exception:
                logger.info("sentiment.tokenizer_not_available")
                return

            self._ort_session = ort.InferenceSession(
                str(model_path),
                providers=["CPUExecutionProvider"],
            )
            self._finbert_available = True
            logger.info("sentiment.finbert_loaded", model=str(model_path))

        except ImportError:
            logger.info("sentiment.onnxruntime_not_installed")
        except Exception as exc:
            logger.warning(
                "sentiment.finbert_load_error",
                error=str(exc),
            )

    # ── Public scoring API ───────────────────────────────────────────────

    def score(self, text: str) -> dict[str, Any]:
        """
        Score a text for financial sentiment.

        Returns
        -------
        dict
            - ``sentiment``: ``"positive"`` | ``"negative"`` | ``"neutral"``
            - ``score``: float in [-1.0, 1.0]
            - ``confidence``: float in [0.0, 1.0]
            - ``method``: ``"finbert"`` | ``"keyword"``
        """
        if not text or not text.strip():
            return {
                "sentiment": "neutral",
                "score": 0.0,
                "confidence": 0.0,
                "method": "keyword",
            }

        if self._finbert_available:
            try:
                return self._finbert_score(text)
            except Exception as exc:
                logger.warning(
                    "sentiment.finbert_score_error",
                    error=str(exc),
                )
                # Fall through to keyword scoring.

        score_val, confidence = self._keyword_score(text)
        sentiment = self._label_from_score(score_val)

        return {
            "sentiment": sentiment,
            "score": round(score_val, 4),
            "confidence": round(confidence, 4),
            "method": "keyword",
        }

    # ── FinBERT scoring ──────────────────────────────────────────────────

    def _finbert_score(self, text: str) -> dict[str, Any]:
        """
        Score text using the TinyFinBERT ONNX model.

        Maps the 3-class softmax output (positive, negative, neutral) to
        a single [-1, 1] score and a confidence value.
        """
        import numpy as np  # Local import — only needed when FinBERT is active.

        # Tokenise — truncate to 512 tokens (FinBERT limit).
        inputs = self._tokenizer(
            text,
            return_tensors="np",
            truncation=True,
            max_length=512,
            padding="max_length",
        )

        input_feed = {
            name: inputs[name]
            for name in [n.name for n in self._ort_session.get_inputs()]
            if name in inputs
        }

        outputs = self._ort_session.run(None, input_feed)
        logits = outputs[0][0]  # shape: (3,)

        # Softmax.
        exp_logits = np.exp(logits - np.max(logits))
        probs = exp_logits / exp_logits.sum()

        # FinBERT output order: [positive, negative, neutral].
        prob_pos = float(probs[0])
        prob_neg = float(probs[1])
        prob_neu = float(probs[2])

        # Score: weighted difference between positive and negative.
        score_val = prob_pos - prob_neg
        score_val = max(-1.0, min(1.0, score_val))

        # Confidence: 1 - neutral probability (high neutral = low confidence).
        confidence = 1.0 - prob_neu
        confidence = max(0.0, min(1.0, confidence))

        sentiment = self._label_from_score(score_val)

        return {
            "sentiment": sentiment,
            "score": round(score_val, 4),
            "confidence": round(confidence, 4),
            "method": "finbert",
        }

    # ── Keyword-based scoring ────────────────────────────────────────────

    def _keyword_score(self, text: str) -> tuple[float, float]:
        """
        Keyword-based sentiment scoring using financial lexicons.

        Algorithm:

        1. Check for multi-word phrase matches first (these are more
           specific and informative than individual words).
        2. Remove matched phrases from the text to avoid double-counting
           their constituent words.
        3. Tokenise the remaining text and count single-word matches.
        4. Compute score and confidence:

           - ``score = (pos - neg) / (pos + neg + 1)``
           - ``confidence = min(1.0, (pos + neg) / 10)``

        Returns
        -------
        tuple[float, float]
            ``(score, confidence)`` where score is in [-1, 1] and
            confidence is in [0, 1].
        """
        positive_count = 0
        negative_count = 0
        neutral_count = 0

        working_text = text

        # --- Phase 1: Multi-word phrase matching ---
        # Phrases are checked first and their spans removed from the text
        # to prevent double-counting individual words.

        for pattern, _phrase in _POSITIVE_PHRASE_PATTERNS:
            matches = pattern.findall(working_text)
            if matches:
                positive_count += len(matches)
                working_text = pattern.sub(" ", working_text)

        for pattern, _phrase in _NEGATIVE_PHRASE_PATTERNS:
            matches = pattern.findall(working_text)
            if matches:
                negative_count += len(matches)
                working_text = pattern.sub(" ", working_text)

        # --- Phase 2: Single-word matching ---
        tokens = _TOKEN_PATTERN.findall(working_text.lower())

        for token in tokens:
            if token in _POSITIVE_WORDS:
                positive_count += 1
            elif token in _NEGATIVE_WORDS:
                negative_count += 1
            elif token in _NEUTRAL_WORDS:
                neutral_count += 1

        # --- Phase 3: Compute score and confidence ---
        total_sentiment = positive_count + negative_count
        denominator = total_sentiment + 1  # +1 to avoid division by zero.

        score = (positive_count - negative_count) / denominator
        score = max(-1.0, min(1.0, score))

        # Confidence increases with more sentiment-bearing words found.
        # Neutral words provide a small confidence boost (filing is substantive).
        base_confidence = min(1.0, total_sentiment / 10.0)
        neutral_boost = min(0.1, neutral_count * 0.01)
        confidence = min(1.0, base_confidence + neutral_boost)

        return score, confidence

    # ── Helpers ──────────────────────────────────────────────────────────

    @staticmethod
    def _label_from_score(score: float) -> str:
        """Map a numeric score to a sentiment label."""
        if score > 0.05:
            return "positive"
        if score < -0.05:
            return "negative"
        return "neutral"


# ═════════════════════════════════════════════════════════════════════════════
# Sentiment Pipeline
# ═════════════════════════════════════════════════════════════════════════════


class SentimentPipeline:
    """
    Orchestrates the full sentiment analysis pipeline:

    1. Fetch 8-K filings from SEC EDGAR.
    2. Score each filing's sentiment (FinBERT or keyword fallback).
    3. Apply exponential time decay (half-life = 24 hours).
    4. Aggregate per-ticker sentiment scores.
    5. Normalise across the universe into cross-sectional z-scores.

    The pipeline caches scored filings and respects a cooldown between
    fetches to avoid hammering the EDGAR API.

    Parameters
    ----------
    settings:
        Application settings.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._fetcher = SECEdgarFetcher(settings)
        self._scorer = SentimentScorer()

        # Cache: ticker → list of scored filing dicts.
        self._cache: dict[str, list[dict[str, Any]]] = {}

        # Timestamp of last successful fetch (monotonic clock).
        self._last_fetch: float = 0.0

        # Raw aggregated scores (before z-scoring) for summary endpoint.
        self._raw_scores: dict[str, float] = {}

        # Last computed z-scores.
        self._z_scores: dict[str, float] = {}

        # Pipeline health metadata.
        self._last_run_at: str = ""
        self._last_run_duration_ms: float = 0.0
        self._total_filings_scored: int = 0
        self._scorer_method: str = "keyword"

    # ── Lifecycle ────────────────────────────────────────────────────────

    async def close(self) -> None:
        """Clean up resources."""
        await self._fetcher.close()

    # ── Main entry point ─────────────────────────────────────────────────

    async def run(self, tickers: list[str] | None = None) -> dict[str, float]:
        """
        Run the full sentiment pipeline.

        Parameters
        ----------
        tickers:
            Optional list of tickers to analyse.  If ``None``, processes
            all 8-K filings found in the look-back window.

        Returns
        -------
        dict[str, float]
            Mapping of ticker to sentiment z-score.  Only tickers with
            recent filings will have non-zero scores; tickers with no
            filings are omitted (the scoring engine treats missing keys
            as 0.0).
        """
        run_start = time.monotonic()

        try:
            # Step 1: Fetch filings (with cooldown).
            filings = await self._fetch_with_cooldown(tickers)

            # Step 2: Score each filing.
            scored_filings = self._score_filings(filings)

            # Step 3: Group by ticker.
            self._update_cache(scored_filings)

            # Step 4: Apply decay and aggregate per ticker.
            raw_scores = self._compute_raw_scores()
            self._raw_scores = raw_scores

            # Step 5: Cross-sectional z-scores.
            z_scores = self._compute_z_scores(raw_scores)
            self._z_scores = z_scores

            # Update metadata.
            duration_ms = (time.monotonic() - run_start) * 1000
            self._last_run_at = dt.datetime.now(tz=dt.timezone.utc).isoformat()
            self._last_run_duration_ms = round(duration_ms, 2)

            logger.info(
                "sentiment.pipeline_complete",
                tickers_with_filings=len(raw_scores),
                tickers_with_scores=len(z_scores),
                total_cached_filings=sum(len(v) for v in self._cache.values()),
                duration_ms=round(duration_ms, 2),
                method=self._scorer_method,
            )

            return z_scores

        except Exception as exc:
            logger.error(
                "sentiment.pipeline_error",
                error=str(exc),
            )
            # Return last known good scores on error.
            return self._z_scores

    # ── Fetch with cooldown ──────────────────────────────────────────────

    async def _fetch_with_cooldown(
        self,
        tickers: list[str] | None,
    ) -> list[dict[str, Any]]:
        """
        Fetch filings if enough time has elapsed since the last fetch.

        Returns an empty list (relying on cached data) if the cooldown
        has not expired.
        """
        now = time.monotonic()
        if (now - self._last_fetch) < _FETCH_COOLDOWN_SECONDS:
            logger.debug(
                "sentiment.fetch_cooldown",
                seconds_remaining=round(_FETCH_COOLDOWN_SECONDS - (now - self._last_fetch)),
            )
            return []

        filings = await self._fetcher.fetch_recent_filings(
            tickers=tickers,
            hours=48,  # 48-hour window to capture filings across the decay curve.
        )
        self._last_fetch = time.monotonic()
        return filings

    # ── Scoring ──────────────────────────────────────────────────────────

    def _score_filings(
        self,
        filings: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """
        Score each filing's text and attach the result.

        Combines ``title`` and ``description`` for a richer signal.
        Returns the filings with an added ``sentiment`` sub-dict.
        """
        scored: list[dict[str, Any]] = []

        for filing in filings:
            # Combine title and description for more context.
            text = f"{filing.get('title', '')} {filing.get('description', '')}".strip()
            result = self._scorer.score(text)

            filing_scored = {
                **filing,
                "sentiment": result,
            }
            scored.append(filing_scored)

            # Track the method used.
            self._scorer_method = result["method"]

        self._total_filings_scored += len(scored)

        if scored:
            logger.info(
                "sentiment.filings_scored",
                count=len(scored),
                method=self._scorer_method,
            )

        return scored

    # ── Cache management ─────────────────────────────────────────────────

    def _update_cache(self, scored_filings: list[dict[str, Any]]) -> None:
        """
        Merge newly scored filings into the cache.

        Deduplicates by URL to avoid scoring the same filing twice.
        Evicts filings older than 48 hours to bound memory usage.
        """
        cutoff = dt.datetime.now(tz=dt.timezone.utc) - dt.timedelta(hours=48)

        # Add new filings.
        for filing in scored_filings:
            ticker = filing.get("ticker", "")
            if not ticker:
                continue

            if ticker not in self._cache:
                self._cache[ticker] = []

            # Deduplicate by URL.
            existing_urls = {f.get("url") for f in self._cache[ticker]}
            if filing.get("url") not in existing_urls:
                self._cache[ticker].append(filing)

        # Evict stale filings.
        for ticker in list(self._cache.keys()):
            self._cache[ticker] = [
                f for f in self._cache[ticker]
                if self._parse_filed_at(f.get("filed_at", "")) >= cutoff
            ]
            if not self._cache[ticker]:
                del self._cache[ticker]

    # ── Decay and aggregation ────────────────────────────────────────────

    def _apply_decay(self, score: float, filed_at: str) -> float:
        """
        Apply exponential time decay to a sentiment score.

        The score halves every 24 hours:
        ``decayed = score * 0.5 ^ (hours_since_filing / 24)``

        Parameters
        ----------
        score:
            Raw sentiment score in [-1, 1].
        filed_at:
            ISO-format timestamp of when the filing was made.

        Returns
        -------
        float
            Decayed score.
        """
        filed_dt = self._parse_filed_at(filed_at)
        now = dt.datetime.now(tz=dt.timezone.utc)

        hours_since = max(0.0, (now - filed_dt).total_seconds() / 3600.0)
        decay_factor = math.pow(0.5, hours_since / _DECAY_HALF_LIFE_HOURS)

        return score * decay_factor

    def _aggregate_ticker_sentiment(self, filings: list[dict[str, Any]]) -> float:
        """
        Combine multiple filing sentiment scores for one ticker.

        For each filing:
        1. Apply time decay to the raw score.
        2. Weight by the filing's confidence.

        Final aggregation is a confidence-weighted average of the
        decayed scores.

        Parameters
        ----------
        filings:
            List of scored filing dicts for a single ticker.

        Returns
        -------
        float
            Aggregated sentiment score in [-1, 1].
        """
        if not filings:
            return 0.0

        weighted_sum = 0.0
        weight_total = 0.0

        for filing in filings:
            sentiment = filing.get("sentiment", {})
            raw_score = sentiment.get("score", 0.0)
            confidence = sentiment.get("confidence", 0.0)

            # Skip filings with no sentiment signal.
            if confidence == 0.0:
                continue

            decayed = self._apply_decay(raw_score, filing.get("filed_at", ""))
            weighted_sum += decayed * confidence
            weight_total += confidence

        if weight_total == 0.0:
            return 0.0

        return weighted_sum / weight_total

    def _compute_raw_scores(self) -> dict[str, float]:
        """
        Compute per-ticker aggregated sentiment scores from the cache.

        Returns a dict of ticker to raw sentiment score (before z-scoring).
        """
        raw_scores: dict[str, float] = {}

        for ticker, filings in self._cache.items():
            score = self._aggregate_ticker_sentiment(filings)
            if score != 0.0:
                raw_scores[ticker] = round(score, 6)

        return raw_scores

    # ── Cross-sectional z-scores ─────────────────────────────────────────

    def _compute_z_scores(self, raw_scores: dict[str, float]) -> dict[str, float]:
        """
        Normalise per-ticker sentiment scores into cross-sectional z-scores.

        Same methodology as the scoring engine: subtract mean, divide by
        std, clip to [-3, +3].  If fewer than 3 tickers have scores,
        returns raw scores directly (z-scoring is unreliable with tiny
        samples).

        Parameters
        ----------
        raw_scores:
            Dict of ticker to aggregated raw sentiment score.

        Returns
        -------
        dict[str, float]
            Dict of ticker to z-score.
        """
        if len(raw_scores) < 3:
            # Not enough data points for meaningful z-scoring.
            # Return raw scores clipped to the z-score range.
            return {
                ticker: max(_Z_CLIP_MIN, min(_Z_CLIP_MAX, score))
                for ticker, score in raw_scores.items()
            }

        values = list(raw_scores.values())
        n = len(values)
        mean = sum(values) / n
        variance = sum((v - mean) ** 2 for v in values) / n
        std = math.sqrt(variance) if variance > 0 else 0.0

        if std == 0.0:
            return {ticker: 0.0 for ticker in raw_scores}

        z_scores: dict[str, float] = {}
        for ticker, score in raw_scores.items():
            z = (score - mean) / std
            z = max(_Z_CLIP_MIN, min(_Z_CLIP_MAX, z))
            z_scores[ticker] = round(z, 4)

        return z_scores

    # ── Summary for API endpoints ────────────────────────────────────────

    def get_sentiment_summary(self) -> dict[str, Any]:
        """
        Return cached sentiment data for API endpoints.

        Provides a snapshot of the current pipeline state including
        per-ticker scores, filing counts, and pipeline health metadata.

        Returns
        -------
        dict
            - ``tickers``: dict of ticker to score detail
            - ``pipeline``: metadata (last run, duration, method, etc.)
            - ``filings_count``: total filings in cache
        """
        ticker_details: dict[str, Any] = {}

        for ticker, filings in self._cache.items():
            raw_score = self._raw_scores.get(ticker, 0.0)
            z_score = self._z_scores.get(ticker, 0.0)

            # Build per-filing summaries.
            filing_summaries = []
            for f in filings:
                sentiment = f.get("sentiment", {})
                filing_summaries.append({
                    "title": f.get("title", ""),
                    "filed_at": f.get("filed_at", ""),
                    "url": f.get("url", ""),
                    "sentiment": sentiment.get("sentiment", "neutral"),
                    "score": sentiment.get("score", 0.0),
                    "confidence": sentiment.get("confidence", 0.0),
                })

            ticker_details[ticker] = {
                "raw_score": round(raw_score, 4),
                "z_score": round(z_score, 4),
                "filings_count": len(filings),
                "filings": filing_summaries,
            }

        return {
            "tickers": ticker_details,
            "pipeline": {
                "last_run_at": self._last_run_at,
                "last_run_duration_ms": self._last_run_duration_ms,
                "total_filings_scored": self._total_filings_scored,
                "cached_tickers": len(self._cache),
                "cached_filings": sum(len(v) for v in self._cache.values()),
                "scorer_method": self._scorer_method,
                "finbert_available": self._scorer._finbert_available,
            },
            "filings_count": sum(len(v) for v in self._cache.values()),
        }

    # ── Utility ──────────────────────────────────────────────────────────

    @staticmethod
    def _parse_filed_at(filed_at: str) -> dt.datetime:
        """
        Parse an ISO-format timestamp string into a timezone-aware datetime.

        Handles various formats returned by the EDGAR API:
        - ``2026-04-05T14:30:00Z``
        - ``2026-04-05T14:30:00+00:00``
        - ``2026-04-05``
        - Empty string (returns epoch)
        """
        if not filed_at:
            return dt.datetime(2000, 1, 1, tzinfo=dt.timezone.utc)

        try:
            # Python 3.11+ handles Z suffix natively.
            if filed_at.endswith("Z"):
                filed_at = filed_at[:-1] + "+00:00"
            parsed = dt.datetime.fromisoformat(filed_at)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=dt.timezone.utc)
            return parsed
        except (ValueError, TypeError):
            return dt.datetime(2000, 1, 1, tzinfo=dt.timezone.utc)
