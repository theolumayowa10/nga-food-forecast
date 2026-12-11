"""Shared data loading for the Nigeria RTFP forecasting project."""
import zipfile
import pandas as pd

RAW = "data/raw/NGA_RTFP_mkt_2007_2026-11-17.zip"
# Target commodities -> source column (approved in Step 1)
TARGETS = {"rice": "rice", "maize": "maize_fao", "beans": "beans", "garri": "gari_fao", "yam": "yam"}
SOURCE = {"rice": "WFP", "beans": "WFP", "yam": "WFP", "maize": "FAO", "garri": "FAO"}
UNIT_KG = {"rice": 2.8, "beans": 2.5, "yam": 2.5, "maize": 1.0, "garri": 1.0}  # from `components`
AGGREGATES = {"Market Average", "Abuja", "North Central", "North West",
              "South East", "South South", "South West"}


def load_raw(path=RAW):
    with zipfile.ZipFile(path) as z:
        name = [n for n in z.namelist() if n.endswith(".csv")][0]
        with z.open(name) as f:
            df = pd.read_csv(f)
    df["price_date"] = pd.to_datetime(df["price_date"])
    return df


def observed_panel(df=None):
    """Long panel of OBSERVED prices only (bare columns). No estimated values."""
    df = load_raw() if df is None else df
    parts = []
    for com, col in TARGETS.items():
        d = df.loc[df[col].notna(), ["mkt_name", "adm1_name", "price_date", col]].rename(columns={col: "price"})
        d["commodity"] = com
        parts.append(d)
    p = pd.concat(parts, ignore_index=True)
    p["level"] = p.mkt_name.map(lambda m: "aggregate" if m in AGGREGATES else "market")
    p["price_per_kg"] = p.price / p.commodity.map(UNIT_KG)
    return p.sort_values(["commodity", "mkt_name", "price_date"]).reset_index(drop=True)
