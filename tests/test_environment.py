from importlib.metadata import version
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_approved_runtime_and_direct_package_versions():
    import pandas
    import plotly
    import pytest
    import streamlit
    import sys

    assert sys.version_info[:3] == (3, 14, 11)
    assert pandas.__version__ == "3.1.2"
    assert plotly.__version__ == "7.2.0"
    assert streamlit.__version__ == "1.68.0"
    assert pytest.__version__ == "9.2.0"
    assert {
        package: version(package)
        for package in ("pandas", "streamlit", "plotly", "pytest")
    } == {
        "pandas": "3.1.2",
        "streamlit": "1.68.0",
        "plotly": "7.2.0",
        "pytest": "9.2.0",
    }


def test_streamlit_is_local_and_telemetry_is_disabled():
    config = (ROOT / ".streamlit" / "config.toml").read_text()
    assert 'address = "127.0.0.1"' in config
    assert "gatherUsageStats = false" in config
