"""
ML inference engine for the Ara trading bot.

Manages ONNX model lifecycle: downloading model manifests from Cloudflare R2,
lazy-loading ONNX models, running inference, and version tracking with
rollback support.

**Critical design constraint**: The Render free tier (0.1 CPU, 512 MB RAM)
cannot accommodate ``onnxruntime``, ``scikit-learn``, or ``xgboost``.  Models
are trained on Google Colab (H100) and exported as ONNX files to Cloudflare
R2.  This module provides the full inference *framework* but gracefully
degrades when:

- ``onnxruntime`` is not installed (import fails)
- No ONNX model files are available locally or in R2
- Model download or loading fails at runtime

In all degradation scenarios, predictions default to ``0.0`` for every ticker,
which makes the ``ml_z`` factor contribute nothing to the composite score.
"""

from __future__ import annotations

import datetime as dt
import json
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import structlog

from app.core.config import Settings

logger = structlog.get_logger(__name__)

# ── Feature configuration ──────────────────────────────────────────────────
# Columns extracted from the indicator DataFrame and transformed into model
# input features.  Order matters — the model was trained with this layout.

_RAW_FEATURE_COLUMNS: list[str] = [
    "rsi",
    "macd",
    "macd_signal",
    "macd_hist",
    "ema_9",
    "ema_21",
    "ema_50",
    "ema_200",
    "adx",
    "obv",
    "mfi",
    "bb_width",
    "atr",
    "close_price",
]

# EMA columns that are converted to price-relative ratios before z-scoring.
_EMA_COLUMNS: list[str] = ["ema_9", "ema_21", "ema_50", "ema_200"]

# Columns that are z-scored independently (OBV has a huge magnitude range).
_ZSCORE_ALL: bool = True

# Z-score clipping bounds (consistent with scoring.py).
_Z_CLIP: float = 3.0

# Local cache directory for downloaded ONNX models.
_DEFAULT_CACHE_DIR: Path = Path(tempfile.gettempdir()) / "ara_models"

# Manifest filename expected in the R2 bucket root.
_MANIFEST_FILENAME: str = "manifest.json"

# Maximum number of model versions to keep locally for rollback.
_MAX_CACHED_VERSIONS: int = 3


# ── Model Registry ─────────────────────────────────────────────────────────


class ModelRegistry:
    """
    Manages ONNX model lifecycle: download from R2, load/unload,
    version tracking, and rollback.

    Uses boto3 with S3-compatible endpoints to communicate with
    Cloudflare R2.  The registry maintains a local cache of model files
    and a manifest that tracks which versions are available.
    """

    def __init__(self, settings: Settings, cache_dir: Path | None = None) -> None:
        self._settings = settings
        self._cache_dir = cache_dir or _DEFAULT_CACHE_DIR
        self._cache_dir.mkdir(parents=True, exist_ok=True)

        # Manifest state — populated by check_for_updates().
        self._manifest: dict[str, Any] = {}
        self._local_versions: dict[str, list[str]] = {}  # model_name -> [versions]
        self._active_versions: dict[str, str] = {}  # model_name -> active version

        # S3/R2 client — created lazily to avoid import errors when boto3
        # is unavailable (unlikely but defensive).
        self._s3_client: Any | None = None

        logger.info(
            "model_registry.init",
            cache_dir=str(self._cache_dir),
            bucket=self._settings.CF_R2_BUCKET,
        )

    # ── S3/R2 client ───────────────────────────────────────────────────────

    def _get_s3_client(self) -> Any:
        """
        Lazily create an S3-compatible boto3 client for Cloudflare R2.

        Returns None if boto3 is not installed or credentials are missing.
        """
        if self._s3_client is not None:
            return self._s3_client

        try:
            import boto3
        except ImportError:
            logger.warning("model_registry.boto3_not_installed")
            return None

        endpoint = self._settings.CF_R2_ENDPOINT
        access_key = self._settings.CF_R2_ACCESS_KEY_ID.get_secret_value()
        secret_key = self._settings.CF_R2_SECRET_ACCESS_KEY.get_secret_value()

        if not endpoint or not access_key or not secret_key:
            logger.warning(
                "model_registry.r2_credentials_missing",
                has_endpoint=bool(endpoint),
                has_access_key=bool(access_key),
                has_secret_key=bool(secret_key),
            )
            return None

        try:
            self._s3_client = boto3.client(
                "s3",
                endpoint_url=endpoint,
                aws_access_key_id=access_key,
                aws_secret_access_key=secret_key,
                region_name="auto",
            )
            logger.info("model_registry.s3_client_created", endpoint=endpoint)
            return self._s3_client
        except Exception as exc:
            logger.error("model_registry.s3_client_error", error=str(exc))
            return None

    # ── Manifest management ────────────────────────────────────────────────

    async def check_for_updates(self) -> bool:
        """
        Check the R2 manifest.json for new model versions.

        The manifest is a JSON file at the bucket root with structure::

            {
                "models": {
                    "stock_predictor": {
                        "latest_version": "v3",
                        "versions": {
                            "v3": {"key": "models/stock_predictor/v3/model.onnx", "sha256": "..."},
                            "v2": {"key": "models/stock_predictor/v2/model.onnx", "sha256": "..."}
                        }
                    }
                },
                "updated_at": "2026-04-06T12:00:00Z"
            }

        Returns True if new versions are available that haven't been
        downloaded yet.
        """
        client = self._get_s3_client()
        if client is None:
            logger.debug("model_registry.no_s3_client_skipping_update_check")
            return False

        try:
            response = client.get_object(
                Bucket=self._settings.CF_R2_BUCKET,
                Key=_MANIFEST_FILENAME,
            )
            body = response["Body"].read().decode("utf-8")
            manifest = json.loads(body)
        except client.exceptions.NoSuchKey:
            logger.info("model_registry.no_manifest_in_r2")
            return False
        except Exception as exc:
            logger.error("model_registry.manifest_fetch_error", error=str(exc))
            return False

        self._manifest = manifest
        has_updates = False

        models = manifest.get("models", {})
        for model_name, model_info in models.items():
            latest_version = model_info.get("latest_version", "")
            current_version = self._active_versions.get(model_name, "")

            if latest_version and latest_version != current_version:
                has_updates = True
                logger.info(
                    "model_registry.new_version_available",
                    model=model_name,
                    current=current_version or "(none)",
                    latest=latest_version,
                )

        logger.info(
            "model_registry.update_check_complete",
            has_updates=has_updates,
            models_tracked=len(models),
        )
        return has_updates

    # ── Model download ─────────────────────────────────────────────────────

    async def download_model(self, model_name: str, version: str) -> Path | None:
        """
        Download an ONNX model from R2 to the local cache.

        Parameters
        ----------
        model_name:
            Logical model name (e.g. ``"stock_predictor"``).
        version:
            Version tag (e.g. ``"v3"``).

        Returns
        -------
        Path | None
            Path to the downloaded file, or None on failure.
        """
        client = self._get_s3_client()
        if client is None:
            return None

        # Resolve the R2 object key from the manifest.
        models = self._manifest.get("models", {})
        model_info = models.get(model_name, {})
        versions = model_info.get("versions", {})
        version_info = versions.get(version, {})
        r2_key = version_info.get("key", "")

        if not r2_key:
            # Fall back to a conventional path.
            r2_key = f"models/{model_name}/{version}/model.onnx"
            logger.debug(
                "model_registry.using_conventional_key",
                model=model_name,
                version=version,
                key=r2_key,
            )

        # Local destination.
        local_dir = self._cache_dir / model_name / version
        local_dir.mkdir(parents=True, exist_ok=True)
        local_path = local_dir / "model.onnx"

        if local_path.exists():
            logger.debug(
                "model_registry.already_cached",
                model=model_name,
                version=version,
                path=str(local_path),
            )
            self._track_version(model_name, version)
            return local_path

        try:
            client.download_file(
                Bucket=self._settings.CF_R2_BUCKET,
                Key=r2_key,
                Filename=str(local_path),
            )
            logger.info(
                "model_registry.download_complete",
                model=model_name,
                version=version,
                path=str(local_path),
                size_bytes=local_path.stat().st_size,
            )
            self._track_version(model_name, version)
            self._prune_old_versions(model_name)
            return local_path
        except Exception as exc:
            logger.error(
                "model_registry.download_error",
                model=model_name,
                version=version,
                key=r2_key,
                error=str(exc),
            )
            # Clean up partial download.
            if local_path.exists():
                local_path.unlink()
            return None

    # ── Version tracking ───────────────────────────────────────────────────

    def _track_version(self, model_name: str, version: str) -> None:
        """Record a successfully downloaded/loaded version."""
        versions = self._local_versions.setdefault(model_name, [])
        if version not in versions:
            versions.append(version)
        self._active_versions[model_name] = version

    def _prune_old_versions(self, model_name: str) -> None:
        """Remove cached versions beyond the retention limit."""
        versions = self._local_versions.get(model_name, [])
        if len(versions) <= _MAX_CACHED_VERSIONS:
            return

        to_remove = versions[: len(versions) - _MAX_CACHED_VERSIONS]
        for old_version in to_remove:
            old_dir = self._cache_dir / model_name / old_version
            if old_dir.exists():
                import shutil

                shutil.rmtree(old_dir, ignore_errors=True)
                logger.info(
                    "model_registry.pruned_version",
                    model=model_name,
                    version=old_version,
                )

        self._local_versions[model_name] = versions[
            len(versions) - _MAX_CACHED_VERSIONS :
        ]

    # ── Rollback ───────────────────────────────────────────────────────────

    async def rollback(self, model_name: str) -> bool:
        """
        Roll back to the previous model version.

        Returns True if a prior version was found and activated.
        """
        versions = self._local_versions.get(model_name, [])
        current = self._active_versions.get(model_name, "")

        if len(versions) < 2:
            logger.warning(
                "model_registry.rollback_no_prior_version",
                model=model_name,
                available=versions,
            )
            return False

        # Find the version before the current one.
        try:
            idx = versions.index(current)
        except ValueError:
            idx = len(versions)

        if idx <= 0:
            logger.warning(
                "model_registry.rollback_already_at_oldest",
                model=model_name,
            )
            return False

        prior_version = versions[idx - 1]
        prior_path = self._cache_dir / model_name / prior_version / "model.onnx"

        if not prior_path.exists():
            logger.error(
                "model_registry.rollback_file_missing",
                model=model_name,
                version=prior_version,
            )
            return False

        self._active_versions[model_name] = prior_version
        logger.info(
            "model_registry.rollback_complete",
            model=model_name,
            from_version=current,
            to_version=prior_version,
        )
        return True

    # ── Info ───────────────────────────────────────────────────────────────

    def get_model_info(self) -> dict[str, Any]:
        """
        Return current model versions and status for API endpoints.

        Returns a dict suitable for JSON serialisation.
        """
        models: dict[str, Any] = {}
        for model_name, active_version in self._active_versions.items():
            local_versions = self._local_versions.get(model_name, [])
            model_path = (
                self._cache_dir / model_name / active_version / "model.onnx"
            )
            models[model_name] = {
                "active_version": active_version,
                "local_versions": local_versions,
                "file_exists": model_path.exists(),
                "file_size_bytes": (
                    model_path.stat().st_size if model_path.exists() else 0
                ),
            }

        manifest_updated = self._manifest.get("updated_at", "")
        return {
            "models": models,
            "manifest_updated_at": manifest_updated,
            "cache_dir": str(self._cache_dir),
        }

    def get_active_model_path(self, model_name: str) -> Path | None:
        """
        Return the local file path for the currently active version of a
        model, or None if no version is active.
        """
        version = self._active_versions.get(model_name)
        if not version:
            return None
        path = self._cache_dir / model_name / version / "model.onnx"
        return path if path.exists() else None


# ── ML Inference Engine ────────────────────────────────────────────────────


class MLInferenceEngine:
    """
    Runs ONNX model inference for stock prediction.

    Gracefully degrades: if no models are loaded, ``onnxruntime`` is not
    installed, or any runtime error occurs, returns neutral predictions
    (``0.0`` for all tickers).  This allows the rest of the pipeline to
    function without ML.

    Parameters
    ----------
    registry:
        The ``ModelRegistry`` instance that manages model files.
    model_name:
        Logical name of the prediction model in the registry.
        Defaults to ``"stock_predictor"``.
    """

    def __init__(
        self,
        registry: ModelRegistry,
        model_name: str = "stock_predictor",
    ) -> None:
        self._registry = registry
        self._model_name = model_name

        # Lazy-loaded ONNX runtime session.
        self._ort_session: Any | None = None
        self._available: bool = False
        self._ort_available: bool = False

        # Check whether onnxruntime can be imported at all.
        self._check_ort_import()

        logger.info(
            "ml_inference.init",
            model_name=model_name,
            ort_available=self._ort_available,
        )

    # ── ORT availability check ─────────────────────────────────────────────

    def _check_ort_import(self) -> None:
        """
        Test whether ``onnxruntime`` is importable.

        Sets ``_ort_available`` to True only if the import succeeds.
        This is the primary graceful-degradation mechanism: on Render
        free tier, onnxruntime will not be installed.
        """
        try:
            import onnxruntime  # noqa: F401

            self._ort_available = True
        except ImportError:
            self._ort_available = False
            logger.warning(
                "ml_inference.onnxruntime_not_installed",
                detail=(
                    "onnxruntime is not available in this environment. "
                    "ML inference will be disabled; all predictions default "
                    "to 0.0 (neutral)."
                ),
            )

    # ── Initialisation ─────────────────────────────────────────────────────

    async def initialize(self) -> None:
        """
        Try to load the ONNX model.

        If ``onnxruntime`` is not installed or models are not available,
        sets ``_available = False`` and logs a warning.  The rest of the
        pipeline continues to function with neutral (0.0) predictions.
        """
        if not self._ort_available:
            self._available = False
            logger.info("ml_inference.init_skipped_no_ort")
            return

        # Check for model updates from R2.
        try:
            has_updates = await self._registry.check_for_updates()
            if has_updates:
                manifest = self._registry._manifest
                models = manifest.get("models", {})
                model_info = models.get(self._model_name, {})
                latest = model_info.get("latest_version", "")
                if latest:
                    await self._registry.download_model(self._model_name, latest)
        except Exception as exc:
            logger.error("ml_inference.update_check_error", error=str(exc))

        # Try to load the model.
        model_path = self._registry.get_active_model_path(self._model_name)
        if model_path is None:
            self._available = False
            logger.info(
                "ml_inference.no_model_available",
                model_name=self._model_name,
                detail="No ONNX model file found. Predictions will default to 0.0.",
            )
            return

        try:
            self._load_session(model_path)
            self._available = True
            logger.info(
                "ml_inference.model_loaded",
                model_name=self._model_name,
                path=str(model_path),
            )
        except Exception as exc:
            self._available = False
            self._ort_session = None
            logger.error(
                "ml_inference.model_load_error",
                model_name=self._model_name,
                path=str(model_path),
                error=str(exc),
            )

    def _load_session(self, model_path: Path) -> None:
        """
        Create an ONNX Runtime inference session from the model file.

        Configures the session for minimal resource usage (single thread,
        CPU-only) to respect Render free tier constraints.
        """
        import onnxruntime as ort

        session_options = ort.SessionOptions()
        session_options.intra_op_num_threads = 1
        session_options.inter_op_num_threads = 1
        session_options.graph_optimization_level = (
            ort.GraphOptimizationLevel.ORT_ENABLE_BASIC
        )
        # Disable memory pattern optimisation to save RAM.
        session_options.enable_mem_pattern = False

        self._ort_session = ort.InferenceSession(
            str(model_path),
            sess_options=session_options,
            providers=["CPUExecutionProvider"],
        )

    # ── Inference ──────────────────────────────────────────────────────────

    def predict(self, features_df: pd.DataFrame) -> dict[str, float]:
        """
        Run inference on a feature DataFrame.

        Parameters
        ----------
        features_df:
            DataFrame with one row per ticker.  Expected to contain the
            columns defined in ``_RAW_FEATURE_COLUMNS`` plus a ``ticker``
            column.

        Returns
        -------
        dict[str, float]
            Mapping of ticker to prediction score.  If models are not
            available, returns ``{ticker: 0.0}`` for all tickers.
        """
        if features_df.empty:
            return {}

        tickers = features_df["ticker"].tolist() if "ticker" in features_df.columns else []

        # Graceful degradation: return neutral predictions.
        if not self._available or self._ort_session is None:
            return {ticker: 0.0 for ticker in tickers}

        try:
            input_array = self._prepare_features(features_df)
            predictions = self._run_inference(input_array)
            return dict(zip(tickers, predictions))
        except Exception as exc:
            logger.error(
                "ml_inference.predict_error",
                error=str(exc),
                n_tickers=len(tickers),
            )
            return {ticker: 0.0 for ticker in tickers}

    def _run_inference(self, input_array: np.ndarray) -> list[float]:
        """
        Execute the ONNX model on the prepared input array.

        Parameters
        ----------
        input_array:
            NumPy array of shape ``(n_tickers, n_features)`` with dtype
            ``float32``.

        Returns
        -------
        list[float]
            One prediction score per ticker.
        """
        if self._ort_session is None:
            return [0.0] * input_array.shape[0]

        input_name = self._ort_session.get_inputs()[0].name

        # Run inference.
        outputs = self._ort_session.run(
            None,
            {input_name: input_array.astype(np.float32)},
        )

        # The model output shape depends on the architecture:
        # - Regression: (n_tickers, 1) or (n_tickers,)
        # - Classification with probability: (n_tickers, n_classes)
        raw_output = outputs[0]

        if raw_output.ndim == 2 and raw_output.shape[1] == 1:
            # Single regression output.
            predictions = raw_output.flatten().tolist()
        elif raw_output.ndim == 2 and raw_output.shape[1] > 1:
            # Classification: take the probability of the positive class
            # (assuming class 1 = bullish).
            predictions = raw_output[:, 1].tolist()
        else:
            # 1-D output.
            predictions = raw_output.tolist()

        return [float(p) for p in predictions]

    # ── Feature preparation ────────────────────────────────────────────────

    def _prepare_features(self, df: pd.DataFrame) -> np.ndarray:
        """
        Transform the indicator DataFrame into model input features.

        Steps:
        1. Extract the raw feature columns.
        2. Convert EMA columns to price-relative ratios (ema / close).
        3. Convert ATR to price-relative (atr / close).
        4. Z-score each feature column cross-sectionally.
        5. Fill NaN with 0.0 (neutral).
        6. Clip to [-3, +3].

        Returns an array of shape ``(n_tickers, n_features)`` with dtype
        ``float32``.
        """
        # Start with a copy of only the columns we need.
        feature_cols = [c for c in _RAW_FEATURE_COLUMNS if c in df.columns]
        features = df[feature_cols].copy().astype(float)

        close = df["close_price"].astype(float) if "close_price" in df.columns else None

        # Convert EMAs to price-relative ratios.
        if close is not None:
            close_safe = close.replace(0.0, np.nan)
            for ema_col in _EMA_COLUMNS:
                if ema_col in features.columns:
                    features[ema_col] = features[ema_col] / close_safe

            # Convert ATR to price-relative.
            if "atr" in features.columns:
                features["atr"] = features["atr"] / close_safe

        # Z-score each feature column cross-sectionally.
        for col in features.columns:
            series = features[col]
            mean = series.mean()
            std = series.std()

            if std is None or std == 0 or np.isnan(std):
                features[col] = 0.0
            else:
                features[col] = (series - mean) / std

        # Fill NaN with 0.0 (neutral) and clip.
        features = features.fillna(0.0)
        features = features.clip(lower=-_Z_CLIP, upper=_Z_CLIP)

        return features.values.astype(np.float32)

    # ── Properties ─────────────────────────────────────────────────────────

    @property
    def available(self) -> bool:
        """Whether ML inference is currently operational."""
        return self._available

    @property
    def model_name(self) -> str:
        """The logical name of the model being served."""
        return self._model_name

    def get_inference_info(self) -> dict[str, Any]:
        """
        Return inference engine status for API endpoints.

        Includes model availability, runtime status, and registry info.
        """
        return {
            "available": self._available,
            "ort_installed": self._ort_available,
            "model_name": self._model_name,
            "session_loaded": self._ort_session is not None,
            "registry": self._registry.get_model_info(),
        }
