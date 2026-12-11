"""Step 1 data audit for World Bank RTFP Nigeria (catalogue 4503).
Usage: python -I src/audit.py <path-to-zip-or-csv> [out_json]
"""
import json, sys, zipfile
import numpy as np, pandas as pd

PRODUCTS = ["rice", "rice_fao", "maize_fao", "maize_flour", "beans", "gari_fao", "yam"]
AGGREGATES = {"Market Average", "Abuja", "North Central", "North West",
              "South East", "South South", "South West"}

def load(path):
    if path.endswith(".zip"):
        with zipfile.ZipFile(path) as z:
            name = [n for n in z.namelist() if n.endswith(".csv")][0]
            with z.open(name) as f:
                df = pd.read_csv(f)
    else:
        df = pd.read_csv(path)
    df["price_date"] = pd.to_datetime(df["price_date"])
    return df.sort_values(["mkt_name", "price_date"]).reset_index(drop=True)

def audit(df):
    out = {"rows": len(df), "markets": df.mkt_name.nunique(),
           "dates": [str(df.price_date.min().date()), str(df.price_date.max().date()), df.price_date.nunique()],
           "duplicates": int(df.duplicated(["mkt_name", "price_date"]).sum()),
           "spatially_interpolated": df.spatially_interpolated.value_counts().to_dict(),
           "currency": df.currency.unique().tolist(), "products": {}}
    for c in PRODUCTS:
        obs = df[df[c].notna()]
        both = obs[obs["c_" + c].notna()]
        eq = (both[c] - both["c_" + c]).abs() < 0.01
        per_m = obs.groupby("mkt_name").size()
        recent = obs[obs.price_date >= "2023-12-01"].groupby("mkt_name").size()
        elig = [m for m in per_m.index if per_m[m] >= 60 and recent.get(m, 0) >= 24]
        # outliers & gap test
        outl, locf, lin = 0, [], []
        for m, g in df.groupby("mkt_name"):
            g = g.reset_index(drop=True)
            idx = g.index[g[c].notna()].to_numpy()
            if len(idx) == 0:
                continue
            lp = np.log(g.loc[idx, c].to_numpy())
            for k in range(len(idx)):
                win = np.concatenate([lp[max(0, k - 3):k], lp[k + 1:k + 4]])
                if len(win) >= 4 and abs(lp[k] - np.sort(win)[len(win) // 2]) > 0.5:
                    outl += 1
            for k in range(1, len(idx)):
                gap = idx[k] - idx[k - 1]
                if 1 < gap <= 13:
                    for j in range(idx[k - 1] + 1, idx[k]):
                        w = (j - idx[k - 1]) / gap
                        e = np.log(g.loc[j, "c_" + c])
                        locf.append(abs(e - lp[k - 1]))
                        lin.append(abs(e - (lp[k - 1] * (1 - w) + lp[k] * w)))
        locf, lin = np.array(locf), np.array(lin)
        out["products"][c] = {
            "observed": int(len(obs)), "obs_pct": round(100 * len(obs) / len(df), 1),
            "markets_with_obs": int(obs.mkt_name.nunique()),
            "first_obs": str(obs.price_date.min().date()), "last_obs": str(obs.price_date.max().date()),
            "obs_equals_close": int(eq.sum()),
            "outliers": outl,
            "gap_months": int(len(locf)),
            "share_closer_to_interp": round(float((lin < locf).mean()), 2) if len(locf) else None,
            "eligible_markets": sorted(m for m in elig if m not in AGGREGATES),
            "eligible_aggregates": sorted(m for m in elig if m in AGGREGATES),
        }
    return out

if __name__ == "__main__":
    res = audit(load(sys.argv[1]))
    s = json.dumps(res, indent=1, default=str)
    if len(sys.argv) > 2:
        open(sys.argv[2], "w").write(s)
    print(s)
