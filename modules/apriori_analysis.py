"""Backward-compatible imports for the PySpark FP-Growth analysis engine."""

from .spark_analysis_service import (
    ANALYSIS_FIX_VERSION,
    SparkSetupError,
    create_analysis_indexes,
    get_active_branches,
    get_analysis_dashboard,
    get_fp_growth_analysis,
    get_apriori_rules,
    get_sales_overview,
    stop_spark_session,
)

__all__ = [
    "ANALYSIS_FIX_VERSION",
    "SparkSetupError",
    "create_analysis_indexes",
    "get_active_branches",
    "get_analysis_dashboard",
    "get_fp_growth_analysis",
    "get_apriori_rules",
    "get_sales_overview",
    "stop_spark_session",
]
