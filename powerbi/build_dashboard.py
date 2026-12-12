"""Generate the Power BI dashboard (one page, plus the same page in the Paper Quiet greys) as a Power BI Project (PBIP: TMDL model + PBIR report).

    python -I powerbi/build_dashboard.py            # writes powerbi/dashboard/
    python -I powerbi/build_dashboard.py --preview  # also writes dashboard/preview.html (Deneb specs + sample data, for review in a browser)

Open powerbi/dashboard/NGA Food Price Outlook.pbip in Power BI Desktop and click Refresh.
The model reads this folder's CSVs from the public GitHub repo, so there is no path to set.
To read a fork or a local web server instead, change the CsvBaseUrl parameter.

Charts are Deneb (Vega-Lite 5) visuals. Card shapes, the side rail and the hero photo are one
background image per page rendered from HTML by headless Chrome (render_background()).
Food photos: see design/photos/CREDITS.md. Rail icons: Phosphor Icons, MIT licence.
"""
import base64
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAME = "NGA Food Price Outlook"
OUT = HERE / "dashboard"
DESIGN = HERE / "design"
BASE_URL = "https://raw.githubusercontent.com/theolumayowa10/nga-food-forecast/main/powerbi/"
REPO_URL = "https://github.com/theolumayowa10/nga-food-forecast"

# Palette (v3 design direction)
INDIGO, ORANGE, CORAL, TEAL, TEAL_D, INK, MUTED, LAV, CANVAS = (
    "#2B2768", "#F7931E", "#F25C5C", "#4CC3D9", "#1C9AB3", "#24234A", "#8B8AA6", "#ECEAF7", "#F4F3FA")
FONT = "Segoe UI"
# Real photos (credits and licences: design/photos/CREDITS.md). Third item: CSS object-position for the crops.
FOODS = [("rice", "Rice", "50% 50%"), ("maize", "Maize", "50% 38%"), ("beans", "Beans", "50% 50%"),
         ("garri", "Garri", "45% 55%"), ("yam", "Yam", "50% 45%")]
HERO_PHOTO = (430, 314)  # market photo strip baked into the hero card: x offset and width (px); fades into the orange
HERO_GRADIENT = "linear-gradient(120deg,#FFA62B 0%,#F7931E 55%,#F27A1A 100%)"

# Page geometry (px on a 1280 x 720 page)
G = {
    "logo": (22, 26, 46, 46), "rail": (0, 104, 90, 616),
    "title": (100, 14, 480, 62), "horizon": (552, 22, 300, 44),
    "hero_card": (108, 82, 744, 128), "hero_vis": (108, 62, 748, 148),
    "chips": (108, 224, 744, 96),
    "fan": (108, 334, 404, 372), "cov": (528, 334, 324, 178), "alert": (528, 528, 324, 178),
    "panel": (868, 14, 398, 692), "markets": (880, 26, 374, 448), "trust": (884, 486, 366, 208),
}
# Corner radii (px): tight, consistent, nested radii shrink inward
RAD = {"card": 14, "panel": 16, "inner": 12, "control": 10, "pill": 8, "rail": 32}

# Two looks of the same page. "color" is the main page; "paper" is the Paper Quiet grayscale page.
PAPER = ["#EFEDE7", "#D8D7D1", "#C4C4BE", "#AAAAA4", "#8D8D86", "#6E6E67", "#494940", "#1E1E17"]
# Readability tuning (Mayowa, 2026-12-12): deeper ink, brighter paper, darker secondary text; never pure black or white
PAPER[0], PAPER[7] = "#F8F7F3", "#121210"
PAPER_TEXT2 = "#4F4F48"  # secondary text: about 7:1 on the cards
THEMES = {
    "color": dict(canvas=CANVAS, card="#FFFFFF", panel=LAV, rail=INDIGO, rail_off="#6F6AAE", rail_on="#FFFFFF",
                  logo_bg="#FFFFFF", logo_ink=INDIGO, hero_bg=HERO_GRADIENT, hero_glow="0 16px 36px rgba(247,147,30,.28)",
                  hero_tint="linear-gradient(90deg,rgba(247,147,30,.35),rgba(242,122,26,0) 70%)", photo_filter="saturate(1.05) contrast(1.03)",
                  alert_card=INDIGO, shadow="0 8px 24px rgba(43,39,104,.06)", ink=INK, muted=MUTED,
                  horizon_sel=INDIGO, horizon_sel_font="#FFFFFF", chip_rest="#F8F7FC", chip_sel="#FFFFFF", chip_outline="#CFC9EF",
                  chip_font=MUTED, chip_image="Chip image"),
    "paper": dict(canvas=PAPER[1], card=PAPER[0], panel=PAPER[2], rail=PAPER[7], rail_off=PAPER[4], rail_on=PAPER[0],
                  logo_bg=PAPER[0], logo_ink=PAPER[7], hero_bg=PAPER[7], hero_glow="0 16px 36px rgba(30,30,23,.22)",
                  hero_tint="linear-gradient(90deg,rgba(18,18,16,.55),rgba(18,18,16,0) 70%)", photo_filter="saturate(1.05) contrast(1.03)",
                  alert_card="#1E1E17", shadow="0 8px 24px rgba(18,18,16,.08)", ink=PAPER[7], muted=PAPER_TEXT2,
                  horizon_sel=PAPER[7], horizon_sel_font=PAPER[0], chip_rest=PAPER[0], chip_sel=PAPER[0], chip_outline=PAPER[6],
                  chip_font=PAPER_TEXT2, chip_image="Chip image"),
}
# Paper Quiet: every chart colour maps to one of the eight greys. Risk keeps its dark fill plus the ▲ mark, so no meaning rides on hue.
PAPER_MAP = {INDIGO: PAPER[7], ORANGE: PAPER[7], CORAL: PAPER[7], TEAL: PAPER[4], TEAL_D: PAPER[5], INK: PAPER[7], MUTED: PAPER_TEXT2,
             "#ECEBF5": PAPER[1], "#E9E7F4": PAPER[1], "#EEEDF6": PAPER[1], "#F1F0F7": PAPER[1], "#FFFFFF": PAPER[0],
             "#4A4690": PAPER[6], "#D9D7F3": PAPER[2], "#B9B6E3": PAPER[3], "rgba(43,39,104": "rgba(18,18,16",
             "rgba(255,255,255": "rgba(239,237,231", '"white"': '"%s"' % PAPER[0]}


def paperize(obj):
    """Recolour a Vega-Lite spec to the Paper Quiet greys in one pass (keys and values never overlap)."""
    txt = json.dumps(obj, ensure_ascii=False)
    pat = re.compile("|".join(re.escape(k) for k in sorted(PAPER_MAP, key=len, reverse=True)), re.I)
    up = {k.upper(): v for k, v in PAPER_MAP.items()}
    return json.loads(pat.sub(lambda m: up[m.group(0).upper()], txt))

# ======================================================================================
# Semantic model (TMDL)
# ======================================================================================
T = "\t"


def q(name):
    return name if name.replace("_", "").isalnum() else "'" + name.replace("'", "''") + "'"


def csv_source(file, keep, types, extra=()):
    type_list = ", ".join('{"%s", %s}' % (c, t) for c, t in types)
    keep_list = ", ".join('"%s"' % c for c in keep)
    lines = [
        "let",
        '    Source = Csv.Document(Web.Contents(CsvBaseUrl & "%s"), [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),' % file,
        "    Promoted = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),",
        '    Blanks = Table.TransformColumns(Promoted, {}, each if _ = "" then null else _),',
        "    Kept = Table.SelectColumns(Blanks, {%s})," % keep_list,
        '    Typed = Table.TransformColumnTypes(Kept, {%s}, "en-US")' % type_list,
    ]
    prev = "Typed"
    for i, step in enumerate(extra):
        lines[-1] += ","
        lines.append("    S%d = %s" % (i, step.replace("{prev}", prev)))
        prev = "S%d" % i
    return lines + ["in", "    " + prev]


def table_tmdl(name, columns, m_lines, sort_by=None, measures=()):
    out = ["table %s" % q(name), ""]
    for mname, expr, fmt in measures:
        lines = expr.strip("\n").split("\n")
        if len(lines) == 1:
            out.append(T + "measure %s = %s" % (q(mname), lines[0]))
        else:
            out.append(T + "measure %s =" % q(mname))
            out += [T * 3 + ln for ln in lines]
        if fmt:
            out.append(T * 2 + "formatString: " + fmt)
        out.append("")
    for col in columns:
        cname, dtype, fmt, hidden = (list(col) + [None, False])[:4]
        out += [T + "column %s" % q(cname), T * 2 + "dataType: " + dtype]
        if fmt:
            out.append(T * 2 + "formatString: " + fmt)
        if hidden:
            out.append(T * 2 + "isHidden")
        out += [T * 2 + "summarizeBy: none", T * 2 + "sourceColumn: " + cname]
        if sort_by and cname in sort_by:
            out.append(T * 2 + "sortByColumn: " + q(sort_by[cname]))
        out.append("")
    out += [T + "partition %s = m" % q(name), T * 2 + "mode: import", T * 2 + "source ="]
    out += [T * 4 + ln for ln in m_lines]
    out += ["", T + "annotation PBI_ResultType = Table"]
    return "\n".join(out) + "\n"


MODEL_LABELS = ('each if _ = "Benchmark (naive / naive + seasonal)" then "Benchmark" '
                'else if _ = "Switch (GBM if shock signal on)" then "Switch rule" '
                'else if _ = "Combination (average)" then "Combination" else _')
TO_DATE = 'Table.AddColumn({prev}, "%s", each Date.FromText([%s] & "-01"), type date)'
BOOL01 = 'each if _ = "True" then 1 else if _ = "False" then 0 else null, Int64.Type'


def build_tables():
    t = {}
    t["Commodity"] = table_tmdl(
        "Commodity", [("commodity", "string"), ("Food", "string", None), ("food_order", "int64", None, True),
                      ("source", "string"), ("unit_kg", "double")],
        csv_source("dim_commodity.csv", ["commodity", "source", "unit_kg"],
                   [("commodity", "type text"), ("source", "type text"), ("unit_kg", "type number")],
                   extra=['Table.AddColumn({prev}, "Food", each Text.Proper([commodity]), type text)',
                          'Table.AddColumn({prev}, "food_order", each List.PositionOf({"rice", "maize", "beans", "garri", "yam"}, [commodity]) + 1, Int64.Type)']),
        sort_by={"Food": "food_order"})
    t["Market"] = table_tmdl(
        "Market", [("market", "string"), ("adm1_name", "string"), ("lat", "double"), ("lon", "double"), ("is_aggregate", "boolean")],
        csv_source("dim_market.csv", ["market", "adm1_name", "lat", "lon", "is_aggregate"],
                   [("market", "type text"), ("adm1_name", "type text"), ("lat", "type number"), ("lon", "type number"),
                    ("is_aggregate", "type logical")]))
    t["Horizon"] = table_tmdl(
        "Horizon", [("horizon_months", "int64"), ("Horizon", "string"), ("Target", "string")],
        ["let",
         '    Source = #table(type table [horizon_months = Int64.Type, Horizon = text, Target = text], '
         '{{1, "1 month", "Dec 2026"}, {3, "3 months", "Feb 2027"}, {6, "6 months", "May 2027"}})',
         "in", "    Source"],
        sort_by={"Horizon": "horizon_months"})
    t["Calendar"] = table_tmdl(
        "Calendar", [("Month", "dateTime", "mmm yyyy")],
        ["let",
         "    Months = List.Generate(() => #date(2022, 1, 1), each _ <= #date(2027, 6, 1), each Date.AddMonths(_, 1)),",
         "    Source = Table.FromList(Months, Splitter.SplitByNothing(), type table [Month = date])",
         "in", "    Source"])

    f_num = ["last_observed_price_per_kg", "forecast_recommended_per_kg", "recommended_p10_per_kg", "recommended_p90_per_kg",
             "recommended_p025_per_kg", "recommended_p975_per_kg", "budget_bound_per_kg", "gbm_expected_change_pct"]
    f_txt = ["commodity", "market", "level", "origin_month", "target_month", "status", "recommended_model", "budget_bound_rule"]
    rule_key = ('Table.AddColumn({prev}, "rule_model", each if [recommended_model] = null then null '
                'else if [recommended_model] = "Benchmark" then (if [horizon_months] = 1 then "Naive" else "Naive + seasonal") '
                'else [recommended_model], type text)')
    t["Forecast"] = table_tmdl(
        "Forecast",
        [(c, "string") for c in f_txt] + [("rule_model", "string"), ("horizon_months", "int64"), ("shock_signal_on", "int64"),
                                          ("gbm_rise_alert", "int64")]
        + [(c, "double", "#,0") for c in f_num] + [("origin_date", "dateTime", "mmm yyyy"), ("target_date", "dateTime", "mmm yyyy")],
        csv_source("fact_forecast_latest.csv", f_txt + ["horizon_months", "shock_signal_on", "gbm_rise_alert"] + f_num,
                   [(c, "type text") for c in f_txt] + [("horizon_months", "Int64.Type")] + [(c, "type number") for c in f_num],
                   extra=['Table.TransformColumns({prev}, {{"shock_signal_on", %s}, {"gbm_rise_alert", %s}, {"recommended_model", %s, type text}})'
                          % (BOOL01, BOOL01, MODEL_LABELS),
                          rule_key, TO_DATE % ("origin_date", "origin_month"), TO_DATE % ("target_date", "target_month")]))
    t["Prices"] = table_tmdl(
        "Prices", [("market", "string"), ("commodity", "string"), ("month", "string"), ("observed_price_per_kg", "double", "#,0"),
                   ("month_date", "dateTime", "mmm yyyy")],
        csv_source("fact_prices_history.csv", ["market", "commodity", "month", "is_observed", "observed_price_per_kg"],
                   [("market", "type text"), ("commodity", "type text"), ("month", "type text"), ("is_observed", "type text"),
                    ("observed_price_per_kg", "type number")],
                   extra=['Table.SelectRows({prev}, each [is_observed] = "True" and [month] >= "2022-01")',
                          'Table.RemoveColumns({prev}, {"is_observed"})', TO_DATE % ("month_date", "month")]))
    b_txt = ["commodity", "market", "level", "period", "model"]
    t["Backtest"] = table_tmdl(
        "Backtest", [(c, "string") for c in b_txt] + [("horizon_months", "int64"), ("inside_80", "int64"), ("inside_95", "int64"),
                                                      ("period_order", "int64")],
        csv_source("fact_backtest.csv", b_txt + ["horizon_months", "inside_80", "inside_95"],
                   [(c, "type text") for c in b_txt] + [("horizon_months", "Int64.Type")],
                   extra=['Table.TransformColumns({prev}, {{"inside_80", %s}, {"inside_95", %s}, {"model", %s, type text}, '
                          '{"period", each if _ = "pre-shock" then "Calm" else if _ = "shock" then "Shock" else "Decline", type text}})'
                          % (BOOL01, BOOL01, MODEL_LABELS),
                          'Table.AddColumn({prev}, "period_order", each if [period] = "Calm" then 1 else if [period] = "Shock" then 2 else 3, Int64.Type)']),
        sort_by={"period": "period_order"})
    mt_num = ["n", "MAE_ngn_per_kg", "MASE", "bias_pct", "under10_share", "events", "alerts", "precision", "recall"]
    t["Metrics"] = table_tmdl(
        "Metrics", [("commodity", "string"), ("market", "string"), ("level", "string"), ("model", "string"), ("horizon_months", "int64")]
        + [(c, "double") for c in mt_num],
        csv_source("fact_metrics_by_market.csv", ["commodity", "market", "level", "model", "horizon_months"] + mt_num,
                   [("commodity", "type text"), ("market", "type text"), ("level", "type text"), ("model", "type text"),
                    ("horizon_months", "Int64.Type")] + [(c, "type number") for c in mt_num],
                   extra=['Table.TransformColumns({prev}, {{"model", %s, type text}})' % MODEL_LABELS]))
    t["_Measures"] = table_tmdl("_Measures", [("Dummy", "string", None, True)],
                               ["let", "    Source = #table(type table [Dummy = text], {})", "in", "    Source"],
                               measures=build_measures())
    return t


def photo_uri(key):
    return "data:image/jpeg;base64," + base64.b64encode((DESIGN / "photos" / ("%s.jpg" % key)).read_bytes()).decode()


def chrome_shot(html_text, path, scale=2):
    with tempfile.TemporaryDirectory() as td:
        html = Path(td) / "page.html"
        html.write_text(html_text, encoding="utf-8")
        chrome = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chrome")
        if not chrome:
            sys.exit("Chrome is needed to render the background and hero images")
        subprocess.run([chrome, "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars", "--window-size=1280,720",
                        "--force-device-scale-factor=%g" % scale, "--virtual-time-budget=3000", "--screenshot=%s" % path,
                        html.as_uri()], check=True, capture_output=True)


def chip_images(size=112, gray=False):
    """Round photo crops, one per food, as small base64 PNG data URIs for the food selector (button slicer images)."""
    from PIL import Image, ImageDraw, ImageOps
    out = {}
    for key, _, pos in FOODS:
        im = Image.open(DESIGN / "photos" / ("%s.jpg" % key)).convert("RGB")
        if gray:
            im = ImageOps.autocontrast(im.convert("L"), cutoff=1).convert("RGB")
        cx, cy = (float(v.strip("%")) / 100 for v in pos.split())
        im = ImageOps.fit(im, (size, size), Image.LANCZOS, centering=(cx, cy))
        mask = Image.new("L", (size * 4, size * 4), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
        im.putalpha(mask.resize((size, size), Image.LANCZOS))
        buf = io.BytesIO()
        im.quantize(255, method=Image.FASTOCTREE).save(buf, "PNG", optimize=True)
        out[key] = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    return out


OK = 'Forecast[status] = "ok"'
NO_CAL = "REMOVEFILTERS('Calendar'), REMOVEFILTERS(Horizon)"
MONEY, PCT = '"₦"#,0', "0%"


def build_measures():
    def avg_ok(col):
        return "CALCULATE(AVERAGE(Forecast[%s]), %s)" % (col, OK)

    def fan(col):
        # Average across the markets with a live forecast: last observed price at the forecast
        # origin, then the 1/3/6-month values, joined by straight lines (the chart marks the three real points).
        def knot(c, h):
            return "CALCULATE(AVERAGE(Forecast[%s]), %s, Forecast[horizon_months] = %d, %s)" % (c, OK, h, NO_CAL)
        return "\n".join([
            "VAR o = CALCULATE(MAX(Forecast[origin_date]), ALL(Forecast))",
            "VAR m = DATEDIFF(o, MAX('Calendar'[Month]), MONTH)",
            "VAR v0 = " + knot("last_observed_price_per_kg", 1),
            "VAR v1 = " + knot(col, 1), "VAR v3 = " + knot(col, 3), "VAR v6 = " + knot(col, 6),
            "RETURN",
            "    SWITCH(TRUE(),",
            "        ISBLANK(v1) || m < 0 || m > 6, BLANK(),",
            "        m <= 1, v0 + (v1 - v0) * m,",
            "        m <= 3, v1 + (v3 - v1) * (m - 1) / 2,",
            "        v3 + (v6 - v3) * (m - 3) / 3)"])

    def naira(e):
        return '"₦" & FORMAT(%s, "#,0")' % e

    gbm = 'Metrics[model] = "Gradient boosting"'
    imgs = chip_images()
    img_switch = "SWITCH(SELECTEDVALUE(Commodity[commodity]),\n" + ",\n".join(
        '    "%s", "%s"' % (k, v) for k, v in imgs.items()) + ')'
    return [
        # ---- core
        ("Live markets", "CALCULATE(DISTINCTCOUNT(Forecast[market]), %s)" % OK, "0"),
        ("Last observed", avg_ok("last_observed_price_per_kg"), MONEY),
        ("Forecast", avg_ok("forecast_recommended_per_kg"), MONEY),
        ("Low 80", avg_ok("recommended_p10_per_kg"), MONEY),
        ("High 80", avg_ok("recommended_p90_per_kg"), MONEY),
        ("Budget on", avg_ok("budget_bound_per_kg"), MONEY),
        ("Change vs last", "DIVIDE([Forecast], [Last observed]) - 1", "+0%;-0%;0%"),
        ("Alert flag", "CALCULATE(MAX(Forecast[gbm_rise_alert]), %s)" % OK, "0"),
        ("GBM change", "CALCULATE(AVERAGE(Forecast[gbm_expected_change_pct]), %s) / 100" % OK, "+0%;-0%;0%"),
        ("Rise alerts", "CALCULATE(SUM(Forecast[gbm_rise_alert]), %s)" % OK, "0"),
        ("Shock signal on", "CALCULATE(MAX(Forecast[shock_signal_on]), %s)" % OK, "0"),
        ("Food name", 'SELECTEDVALUE(Commodity[Food], "All foods")', None),
        ("Target month", 'SELECTEDVALUE(Horizon[Target], "")', None),
        ("Markets subtitle", 'IF(ISBLANK([Budget on]), BLANK(), "Price to plan for by " & [Target month] & ", ₦ per kg")', None),
        # ---- hero
        ("Hero title",
         'VAR f = [Food name]\nVAR a = [Rise alerts]\nVAR n = [Live markets]\nRETURN\n'
         '    SWITCH(TRUE(),\n'
         '        HASONEVALUE(Commodity[commodity]) = FALSE(), "Pick one food",\n'
         '        COALESCE(n, 0) = 0, "No live forecast for " & f,\n'
         '        a > 0, f & " may jump in " & a & " of " & n & IF(n = 1, " market", " markets"),\n'
         '        f & " looks stable")', None),
        ("Hero subtitle",
         'VAR t = [Target month]\nRETURN\n'
         '    SWITCH(TRUE(),\n'
         '        COALESCE([Live markets], 0) = 0, "Its latest price is over 3 months old, so there is no forecast.",\n'
         '        [Shock signal on] = 1, "Prices are swinging, so plan for the high end by " & t & ".",\n'
         '        "Plan for the top of the likely range by " & t & ", not the average.")', None),
        ("Pill last", 'IF(ISBLANK([Last observed]), "Now –", "Now " & %s)' % naira("[Last observed]"), None),
        ("Pill forecast", 'IF(ISBLANK([Forecast]), "Forecast –", "Forecast " & %s & " · " & FORMAT([Change vs last], "+0%%;-0%%;0%%"))'
         % naira("[Forecast]"), None),
        ("Pill budget", 'IF(ISBLANK([Budget on]), "Plan for –", "Plan for " & %s & "/kg")' % naira("[Budget on]"), None),
        ("Chip image", img_switch, None),
        # ---- fan (Calendar[Month] axis)
        ("Observed price",
         "VAR live = CALCULATETABLE(VALUES(Forecast[market]), %s, %s)\n"
         "RETURN CALCULATE(AVERAGE(Prices[observed_price_per_kg]), TREATAS(live, Prices[market]))" % (OK, NO_CAL), MONEY),
        ("Fan forecast", fan("forecast_recommended_per_kg"), MONEY),
        ("Fan low 80", fan("recommended_p10_per_kg"), MONEY),
        ("Fan high 80", fan("recommended_p90_per_kg"), MONEY),
        ("Fan low 95", fan("recommended_p025_per_kg"), MONEY),
        ("Fan high 95", fan("recommended_p975_per_kg"), MONEY),
        ("Fan budget", fan("budget_bound_per_kg"), MONEY),
        ("Fan knot", "IF(NOT ISEMPTY(CALCULATETABLE(Forecast, %s, REMOVEFILTERS(Horizon))), 1)" % OK, "0"),
        # ---- backtest evidence
        ("Range held", "AVERAGE(Backtest[inside_80])", PCT),
        ("Backtest n", "DIVIDE(COUNTROWS(Backtest), DISTINCTCOUNT(Backtest[model]))", "#,0"),
        ("Alert precision",
         "DIVIDE(CALCULATE(SUMX(Metrics, COALESCE(Metrics[precision], 0) * Metrics[alerts]), %s), CALCULATE(SUM(Metrics[alerts]), %s))" % (gbm, gbm), PCT),
        ("Alert recall",
         "DIVIDE(CALCULATE(SUMX(Metrics, Metrics[recall] * Metrics[events]), %s), CALCULATE(SUM(Metrics[events]), %s))" % (gbm, gbm), PCT),
        ("Alerts issued", "CALCULATE(SUM(Metrics[alerts]), %s)" % gbm, "#,0"),
        ("Large rises", "CALCULATE(SUM(Metrics[events]), %s)" % gbm, "#,0"),
        ("MASE", "DIVIDE(SUMX(Metrics, Metrics[MASE] * Metrics[n]), SUMX(FILTER(Metrics, NOT ISBLANK(Metrics[MASE])), Metrics[n]))", "0.00"),
        ("MASE vs benchmark",
         'VAR b = IF(SELECTEDVALUE(Horizon[horizon_months]) = 1, "Naive", "Naive + seasonal")\n'
         'RETURN DIVIDE([MASE], CALCULATE([MASE], REMOVEFILTERS(Metrics[model]), Metrics[model] = b)) - 1', "+0%;-0%;0%"),
        ("Model used flag",
         "VAR used = CALCULATETABLE(VALUES(Forecast[rule_model]), %s)\n"
         "RETURN IF(SELECTEDVALUE(Metrics[model]) IN used, 1, 0)" % OK, "0"),
    ]


RELS = [("Forecast", "commodity", "Commodity", "commodity"), ("Forecast", "market", "Market", "market"),
        ("Forecast", "horizon_months", "Horizon", "horizon_months"), ("Forecast", "target_date", "Calendar", "Month"),
        ("Prices", "commodity", "Commodity", "commodity"), ("Prices", "market", "Market", "market"),
        ("Prices", "month_date", "Calendar", "Month"),
        ("Backtest", "commodity", "Commodity", "commodity"), ("Backtest", "market", "Market", "market"),
        ("Backtest", "horizon_months", "Horizon", "horizon_months"),
        ("Metrics", "commodity", "Commodity", "commodity"), ("Metrics", "market", "Market", "market"),
        ("Metrics", "horizon_months", "Horizon", "horizon_months")]


def write_model(root):
    d = root / "definition"
    (d / "tables").mkdir(parents=True)
    tables = build_tables()
    wj(root / "definition.pbism", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/semanticModel/definitionProperties/1.0.0/schema.json",
        "version": "4.2", "settings": {}})
    (d / "database.tmdl").write_text("database\n\tcompatibilityLevel: 1600\n", encoding="utf-8")
    model = ["model Model", "\tculture: en-US", "\tdefaultPowerBIDataSourceVersion: powerBI_V3", "\tsourceQueryCulture: en-US",
             "\tdataAccessOptions", "\t\tlegacyRedirects", "\t\treturnErrorValuesAsNull", ""]
    model += ["ref table %s" % q(t) for t in tables] + [""]
    (d / "model.tmdl").write_text("\n".join(model), encoding="utf-8")
    (d / "expressions.tmdl").write_text(
        'expression CsvBaseUrl = "%s" meta [IsParameterQuery = true, Type = "Text", IsParameterQueryRequired = true]\n'
        "\n\tannotation PBI_ResultType = Text\n" % BASE_URL, encoding="utf-8")
    rels = []
    for i, (ft, fc, tt, tc) in enumerate(RELS):
        rels += ["relationship r%02d_%s_%s" % (i, ft, tt), "\tfromColumn: %s.%s" % (q(ft), q(fc)), "\ttoColumn: %s.%s" % (q(tt), q(tc)), ""]
    (d / "relationships.tmdl").write_text("\n".join(rels), encoding="utf-8")
    for t, body in tables.items():
        (d / "tables" / ("%s.tmdl" % t)).write_text(body, encoding="utf-8")


# ======================================================================================
# Deneb specs (Vega-Lite 5). Field names = projection display names.
# ======================================================================================
V = "https://vega.github.io/schema/vega-lite/v5.json"
CFG = {"font": FONT, "background": None, "view": {"stroke": None}, "padding": 0,
       "axis": {"labelColor": MUTED, "labelFontSize": 10, "domain": False, "ticks": False, "gridColor": INDIGO,
                "gridOpacity": 0.07, "labelPadding": 6, "title": None, "labelFont": FONT},
       "title": {"font": FONT, "fontSize": 14, "fontWeight": 700, "color": INK, "anchor": "start", "subtitleFont": FONT,
                 "subtitleFontSize": 11, "subtitleColor": MUTED, "offset": 10, "subtitlePadding": 3},
       "text": {"font": FONT}, "legend": {"labelFont": FONT}}
NAIRA_AXIS = "'₦' + format(datum.value, ',.0f')"


def px(v):
    return {"value": v}


def spec_hero():
    w, h = G["hero_vis"][2], G["hero_vis"][3]
    top = 20  # card starts 20 px below the visual's top edge
    x0, pw = HERO_PHOTO
    ch = G["hero_card"][3]
    pills = [("pill_last", 28, 124, "rgba(255,255,255,0.22)", "#FFFFFF"),
             ("pill_forecast", 132, 300, "rgba(255,255,255,0.22)", "#FFFFFF"),
             ("pill_budget", 308, 462, "#FFFFFF", ORANGE)]
    layers = [
        {"mark": {"type": "text", "align": "left", "baseline": "top", "fontSize": 24, "fontWeight": 800, "color": "#FFFFFF",
                  "limit": 440},
         "encoding": {"x": px(28), "y": px(top + 18), "text": {"field": "title"}}},
        {"mark": {"type": "text", "align": "left", "baseline": "top", "fontSize": 12.5, "color": "#FFFFFF", "opacity": 0.95,
                  "limit": 440},
         "encoding": {"x": px(28), "y": px(top + 52), "text": {"field": "subtitle"}}},
    ]
    for f, a, b, fill, ink in pills:
        layers.append({"mark": {"type": "rect", "cornerRadius": RAD["pill"], "fill": fill},
                       "encoding": {"x": px(a), "x2": px(b), "y": px(top + 80), "y2": px(top + 106)}})
        layers.append({"mark": {"type": "text", "align": "center", "baseline": "middle", "fontSize": 12, "fontWeight": 600, "color": ink},
                       "encoding": {"x": px((a + b) / 2), "y": px(top + 93), "text": {"field": f}}})
    return {"$schema": V, "width": w - 4, "height": h - 4, "autosize": "none", "config": CFG, "data": {"name": "dataset"},
            "layer": layers}


def spec_fan():
    series = ["Actual", "Forecast", "Plan for"]
    return {
        "$schema": V, "width": "container", "height": "container", "config": CFG, "data": {"name": "dataset"},
        "padding": {"left": 18, "right": 22, "top": 16, "bottom": 12},
        "title": {"text": "Price trend",
                  "subtitle": ["Average price per kg. The shading shows the likely range ahead."]},
        "transform": [{"calculate": "toDate(datum.month)", "as": "m"},
                      {"filter": "datum.m >= datetime(2024, 0, 1)"}],
        "encoding": {"x": {"field": "m", "type": "temporal", "axis": {"format": "%b %y", "tickCount": 6, "grid": False}}},
        "layer": [
            {"transform": [{"filter": "isValid(datum.obs)"}],
             "mark": {"type": "area", "interpolate": "monotone", "opacity": 1,
                      "color": {"gradient": "linear", "x1": 0, "y1": 1, "x2": 0, "y2": 0,
                                "stops": [{"offset": 0, "color": "rgba(43,39,104,0)"}, {"offset": 1, "color": "rgba(43,39,104,0.14)"}]}},
             "encoding": {"y": {"field": "obs", "type": "quantitative", "axis": {"labelExpr": NAIRA_AXIS, "tickCount": 4}}}},
            {"transform": [{"filter": "isValid(datum.p50)"}],
             "mark": {"type": "area", "color": TEAL, "opacity": 0.14, "interpolate": "monotone"},
             "encoding": {"y": {"field": "lo95", "type": "quantitative"}, "y2": {"field": "hi95"}}},
            {"transform": [{"filter": "isValid(datum.p50)"}],
             "mark": {"type": "area", "color": TEAL, "opacity": 0.30, "interpolate": "monotone"},
             "encoding": {"y": {"field": "lo80", "type": "quantitative"}, "y2": {"field": "hi80"}}},
            {"transform": [{"calculate": "datum.obs", "as": "Actual"}, {"calculate": "datum.p50", "as": "Forecast"},
                           {"calculate": "datum.budget", "as": "Plan for"},
                           {"fold": series, "as": ["series", "v"]}, {"filter": "isValid(datum.v)"}],
             "mark": {"type": "line", "strokeWidth": 2.5, "interpolate": "monotone"},
             "encoding": {"y": {"field": "v", "type": "quantitative"},
                          "color": {"field": "series", "type": "nominal",
                                    "scale": {"domain": series, "range": [INDIGO, TEAL_D, ORANGE]},
                                    "legend": {"orient": "top", "direction": "horizontal", "title": None, "symbolType": "stroke",
                                               "symbolStrokeWidth": 3, "labelColor": MUTED, "labelFontSize": 10.5, "offset": 4}},
                          "strokeDash": {"field": "series", "type": "nominal",
                                         "scale": {"domain": series, "range": [[1, 0], [1, 0], [6, 4]]}},
                          "tooltip": [{"field": "m", "type": "temporal", "format": "%b %Y", "title": "Month"},
                                      {"field": "series", "title": "Series"}, {"field": "v", "format": ",.0f", "title": "₦ per kg"}]}},
            {"transform": [{"filter": "datum.knot == 1 && isValid(datum.p50)"},
                           {"fold": ["p50", "budget"], "as": ["s", "v"]}],
             "mark": {"type": "circle", "size": 70, "stroke": "white", "strokeWidth": 2.5, "opacity": 1},
             "encoding": {"y": {"field": "v", "type": "quantitative"},
                          "color": {"condition": {"test": "datum.s == 'budget'", "value": ORANGE}, "value": TEAL_D},
                          "tooltip": [{"field": "m", "type": "temporal", "format": "%b %Y", "title": "Forecast for"},
                                      {"field": "p50", "format": ",.0f", "title": "Forecast ₦/kg"},
                                      {"field": "lo80", "format": ",.0f", "title": "80% low"}, {"field": "hi80", "format": ",.0f", "title": "80% high"},
                                      {"field": "budget", "format": ",.0f", "title": "Plan for ₦/kg"}]}},
            {"transform": [{"filter": "isValid(datum.p50)"}, {"joinaggregate": [{"op": "max", "field": "m", "as": "mx"}]},
                           {"filter": "datum.m == datum.mx"}, {"fold": ["p50", "budget"], "as": ["s", "v"]},
                           {"calculate": "'₦' + format(datum.v, ',.0f')", "as": "lab"}],
             "mark": {"type": "text", "align": "left", "dx": 9, "fontSize": 12, "fontWeight": 700},
             "encoding": {"y": {"field": "v", "type": "quantitative"}, "text": {"field": "lab"},
                          "color": {"condition": {"test": "datum.s == 'budget'", "value": ORANGE}, "value": TEAL_D}}},
        ]}


def ring_layers(value_field, color_expr, r, thick, cx_expr, cy, track, txt, label_field=None, label_color=MUTED, sub_field=None,
                target=None):
    base = [{"calculate": cx_expr, "as": "cx"}]
    layers = [
        {"transform": base, "mark": {"type": "arc", "innerRadius": r - thick, "outerRadius": r, "theta": 0, "theta2": 6.2832, "color": track},
         "encoding": {"x": {"field": "cx", "type": "quantitative", "scale": None}, "y": px(cy)}},
        {"transform": base + [{"calculate": "2 * PI * datum.%s" % value_field, "as": "t2"}],
         "mark": {"type": "arc", "innerRadius": r - thick, "outerRadius": r, "theta": 0, "cornerRadius": thick / 2},
         "encoding": {"x": {"field": "cx", "type": "quantitative", "scale": None}, "y": px(cy),
                      "theta2": {"field": "t2", "type": "quantitative", "scale": None},
                      "color": {"value": color_expr} if isinstance(color_expr, str) else {"condition": {"test": color_expr[0], "value": color_expr[1]}, "value": color_expr[2]}}},
        {"transform": base, "mark": {"type": "text", "fontSize": 15, "fontWeight": 700, "color": txt, "baseline": "middle"},
         "encoding": {"x": {"field": "cx", "type": "quantitative", "scale": None}, "y": px(cy), "text": {"field": value_field, "format": ".0%"}}},
    ]
    if target is not None:
        layers.insert(2, {"transform": base, "mark": {"type": "arc", "innerRadius": r - thick - 1, "outerRadius": r + 1,
                                                      "theta": 2 * 3.14159265 * target - 0.03, "theta2": 2 * 3.14159265 * target + 0.03,
                                                      "color": INK},
                          "encoding": {"x": {"field": "cx", "type": "quantitative", "scale": None}, "y": px(cy)}})
    if label_field:
        layers.append({"transform": base, "mark": {"type": "text", "fontSize": 11, "baseline": "top"},
                       "encoding": {"x": {"field": "cx", "type": "quantitative", "scale": None}, "y": px(cy + r + 8),
                                    "text": {"field": label_field}, "color": label_color if isinstance(label_color, dict) else {"value": label_color}}})
    if sub_field:
        layers.append({"transform": base, "mark": {"type": "text", "fontSize": 9.5, "baseline": "top", "opacity": 0.8},
                       "encoding": {"x": {"field": "cx", "type": "quantitative", "scale": None}, "y": px(cy + r + 23),
                                    "text": {"field": sub_field}, "color": {"value": txt if txt != INK else MUTED}}})
    return layers


def spec_coverage():
    w, h = G["cov"][2], G["cov"][3]
    lay = []
    for k, x in [(1, w * 0.2), (2, w / 2), (3, w * 0.8)]:
        part = ring_layers("held", ("datum.held < 0.7", CORAL, TEAL), 34, 8, "%g" % x, 100, "#ECEBF5", INK,
                           label_field="period", label_color={"condition": {"test": "datum.held < 0.7", "value": CORAL}, "value": MUTED},
                           target=0.8)
        for l in part:
            l["transform"] = [{"filter": "datum.order == %d" % k}] + l.get("transform", [])
            l["encoding"]["tooltip"] = [{"field": "period", "title": "Regime"}, {"field": "held", "format": ".0%", "title": "Inside 80% range"},
                                        {"field": "n", "format": ",.0f", "title": "Forecasts scored"}]
        lay += part
    head = [{"mark": {"type": "text", "align": "left", "baseline": "top", "fontSize": 13, "fontWeight": 700, "color": INK},
             "encoding": {"x": px(18), "y": px(16), "text": {"value": "Range accuracy"}}},
            {"mark": {"type": "text", "align": "left", "baseline": "top", "fontSize": 10.5, "color": MUTED},
             "encoding": {"x": px(18), "y": px(35), "text": {"value": "How often real prices fell in the 80% range"}}}]
    return {"$schema": V, "width": w - 4, "height": h - 4, "autosize": "none", "config": CFG, "data": {"name": "dataset"},
            "layer": [dict(x, data={"values": [{}]}) for x in head] + lay}


def spec_alerts(prec_c=CORAL, rec_c=TEAL, track="#4A4690"):
    w, h = G["alert"][2], G["alert"][3]
    head = [{"data": {"values": [{}]}, "mark": {"type": "text", "align": "left", "baseline": "top", "fontSize": 13, "fontWeight": 700, "color": "#FFFFFF"},
             "encoding": {"x": px(18), "y": px(16), "text": {"value": "Alert reliability"}}},
            {"data": {"values": [{}]}, "mark": {"type": "text", "align": "left", "baseline": "top", "fontSize": 10.5, "color": "#B9B6E3"},
             "encoding": {"x": px(18), "y": px(35), "text": {"value": "How often past rise alerts were right"}}}]
    prep = [{"calculate": "'right · ' + format(datum.alerts, ',.0f') + ' alerts'", "as": "lp"},
            {"calculate": "'caught · ' + format(datum.events, ',.0f') + ' rises'", "as": "lr"}]
    a = ring_layers("prec", prec_c, 34, 8, "%d * 0.28" % w, 98, track, "#FFFFFF", label_field="lp", label_color="#D9D7F3")
    b = ring_layers("rec", rec_c, 34, 8, "%d * 0.72" % w, 98, track, "#FFFFFF", label_field="lr", label_color="#D9D7F3")
    for l in a + b:
        l["transform"] = prep + l.get("transform", [])
        l["encoding"]["tooltip"] = [{"field": "prec", "format": ".0%", "title": "Alerts that came true"},
                                    {"field": "alerts", "format": ",.0f", "title": "Alerts issued"},
                                    {"field": "rec", "format": ".0%", "title": "Large rises caught"},
                                    {"field": "events", "format": ",.0f", "title": "Large rises"}]
    empty = {"transform": [{"filter": "!isValid(datum.prec)"}],
             "mark": {"type": "text", "fontSize": 11, "color": "#D9D7F3"},
             "encoding": {"x": px(w / 2), "y": px(150), "text": {"value": "No alerts were issued at this horizon"}}}
    return {"$schema": V, "width": w - 4, "height": h - 4, "autosize": "none", "config": CFG, "data": {"name": "dataset"},
            "layer": head + a + b + [empty]}


def spec_markets():
    w = G["markets"][2]
    row_h, gap, y0 = 44, 6, 62
    bx0, bw = 140, 94
    rows = [{"window": [{"op": "row_number", "as": "i"}], "sort": [{"field": "budget", "order": "descending"}]},
            {"joinaggregate": [{"op": "max", "field": "budget", "as": "bmax"}, {"op": "sum", "field": "alert", "as": "nalerts"},
                               {"op": "count", "as": "nrows"}]},
            {"calculate": "%d + (datum.i - 1) * %d" % (y0, row_h + gap), "as": "y"},
            {"calculate": "datum.y + %d" % (row_h / 2), "as": "yc"},
            {"calculate": "%d + %d * datum.lo80 / (datum.bmax * 1.04)" % (bx0, bw), "as": "xl"},
            {"calculate": "%d + %d * datum.hi80 / (datum.bmax * 1.04)" % (bx0, bw), "as": "xh"},
            {"calculate": "%d + %d * datum.fc / (datum.bmax * 1.04)" % (bx0, bw), "as": "xf"},
            {"calculate": "%d + %d * datum.last / (datum.bmax * 1.04)" % (bx0, bw), "as": "xlast"},
            {"calculate": "%d + %d * datum.budget / (datum.bmax * 1.04)" % (bx0, bw), "as": "xb"},
            {"calculate": "datum.alert == 1 ? '▲ ' + format(datum.gbm, '+.0%') : 'no alert'", "as": "badge"},
            {"calculate": "'₦' + format(datum.budget, ',.0f')", "as": "btxt"}]
    P = lambda f: {"field": f, "type": "quantitative", "scale": None}
    tip = [{"field": "market", "title": "Market"}, {"field": "adm1", "title": "State"},
           {"field": "last", "format": ",.0f", "title": "Last observed ₦/kg"}, {"field": "fc", "format": ",.0f", "title": "Forecast ₦/kg"},
           {"field": "lo80", "format": ",.0f", "title": "80% low"}, {"field": "hi80", "format": ",.0f", "title": "80% high"},
           {"field": "budget", "format": ",.0f", "title": "Plan for ₦/kg"},
           {"field": "gbm", "format": "+.0%", "title": "Gradient boosting expects"}]
    L = [
        {"mark": {"type": "text", "align": "left", "baseline": "top", "fontSize": 14, "fontWeight": 700, "color": INK},
         "encoding": {"x": px(14), "y": px(8), "text": {"value": "Markets to watch"}}},
        {"transform": [{"window": [{"op": "row_number", "as": "k"}]}, {"filter": "datum.k == 1"}],
         "mark": {"type": "text", "align": "left", "baseline": "top", "fontSize": 11, "color": MUTED},
         "encoding": {"x": px(14), "y": px(28), "text": {"field": "subtitle"}}},
        {"transform": rows + [{"filter": "datum.i == 1"}],
         "mark": {"type": "rect", "cornerRadius": 6, "color": CORAL},
         "encoding": {"x": px(w - 92), "x2": px(w - 12), "y": px(10), "y2": px(32), "opacity": {"condition": {"test": "datum.nalerts > 0", "value": 1}, "value": 0}}},
        {"transform": rows + [{"filter": "datum.i == 1"}, {"calculate": "datum.nalerts == 1 ? ' alert' : ' alerts'", "as": "word"},
                              {"calculate": "datum.nalerts > 0 ? format(datum.nalerts, '.0f') + datum.word : ''", "as": "lab"}],
         "mark": {"type": "text", "fontSize": 11, "fontWeight": 700, "color": "#FFFFFF", "baseline": "middle"},
         "encoding": {"x": px(w - 52), "y": px(21), "text": {"field": "lab"}}},
        # rows
        {"transform": rows, "mark": {"type": "rect", "cornerRadius": 10, "color": "#FFFFFF"},
         "encoding": {"x": px(4), "x2": px(w - 4), "y": P("y"), "y2": {"field": "y", "type": "quantitative"}, "tooltip": tip}},
    ]
    # y2 must be y + row_h
    L[-1]["transform"] = rows + [{"calculate": "datum.y + %d" % row_h, "as": "y2"}]
    L[-1]["encoding"]["y2"] = {"field": "y2"}
    L += [
        {"transform": rows, "mark": {"type": "text", "align": "left", "baseline": "bottom", "fontSize": 12, "fontWeight": 700, "color": INK, "limit": 124},
         "encoding": {"x": px(18), "y": {"field": "yc", "type": "quantitative", "scale": None}, "text": {"field": "market"}, "tooltip": tip}},
        {"transform": rows, "mark": {"type": "text", "align": "left", "baseline": "top", "fontSize": 10, "color": MUTED, "dy": 2},
         "encoding": {"x": px(18), "y": {"field": "yc", "type": "quantitative", "scale": None}, "text": {"field": "adm1"}}},
        {"transform": rows, "mark": {"type": "rule", "strokeWidth": 6, "strokeCap": "round", "color": "#EEEDF6"},
         "encoding": {"x": px(bx0), "x2": px(bx0 + bw), "y": P("yc")}},
        {"transform": rows, "mark": {"type": "rule", "strokeWidth": 6, "strokeCap": "round", "color": TEAL, "opacity": 0.6},
         "encoding": {"x": P("xl"), "x2": {"field": "xh"}, "y": P("yc"), "tooltip": tip}},
        {"transform": rows, "mark": {"type": "tick", "orient": "vertical", "thickness": 2, "size": 12, "color": INK},
         "encoding": {"x": P("xlast"), "y": P("yc"), "tooltip": tip}},
        {"transform": rows, "mark": {"type": "circle", "size": 40, "color": TEAL_D, "stroke": "white", "strokeWidth": 1.5, "opacity": 1},
         "encoding": {"x": P("xf"), "y": P("yc"), "tooltip": tip}},
        {"transform": rows, "mark": {"type": "tick", "orient": "vertical", "thickness": 3, "size": 14, "color": ORANGE},
         "encoding": {"x": P("xb"), "y": P("yc"), "tooltip": tip}},
        {"transform": rows, "mark": {"type": "text", "align": "right", "baseline": "middle", "fontSize": 12, "fontWeight": 700, "color": ORANGE},
         "encoding": {"x": px(w - 84), "y": P("yc"), "text": {"field": "btxt"}, "tooltip": tip}},
        {"transform": rows, "mark": {"type": "rect", "cornerRadius": 6},
         "encoding": {"x": px(w - 76), "x2": px(w - 14), "y": {"field": "yc", "type": "quantitative", "scale": None, "bandPosition": 0},
                      "y2": {"field": "yc"}, "color": {"condition": {"test": "datum.alert == 1", "value": CORAL}, "value": "#F1F0F7"}}},
        {"transform": rows, "mark": {"type": "text", "baseline": "middle", "fontSize": 10, "fontWeight": 700},
         "encoding": {"x": px(w - 45), "y": P("yc"), "text": {"field": "badge"},
                      "color": {"condition": {"test": "datum.alert == 1", "value": "#FFFFFF"}, "value": MUTED}, "tooltip": tip}},
    ]
    # badge rect needs explicit y/y2 offsets
    L[-2]["transform"] = rows + [{"calculate": "datum.yc - 11", "as": "by1"}, {"calculate": "datum.yc + 11", "as": "by2"}]
    L[-2]["encoding"]["y"] = P("by1")
    L[-2]["encoding"]["y2"] = {"field": "by2"}
    # legend line at the bottom
    leg_y = 448 - 16
    L += [{"data": {"values": [{"t": "│ last", "x": 14, "c": INK}, {"t": "● forecast", "x": 58, "c": TEAL_D},
                               {"t": "━ 80% range", "x": 126, "c": TEAL}, {"t": "┃ plan for", "x": 206, "c": ORANGE},
                               {"t": "shared ₦ scale", "x": 284, "c": MUTED}]},
           "mark": {"type": "text", "align": "left", "baseline": "middle", "fontSize": 9.5},
           "encoding": {"x": {"field": "x", "type": "quantitative", "scale": None}, "y": px(leg_y), "text": {"field": "t"},
                        "color": {"field": "c", "type": "nominal", "scale": None}}}]
    return {"$schema": V, "width": w - 4, "height": G["markets"][3] - 4, "autosize": "none", "config": CFG, "data": {"name": "dataset"}, "layer": L}


def spec_trust():
    return {
        "$schema": V, "width": "container", "height": "container", "config": CFG, "data": {"name": "dataset"},
        "padding": {"left": 16, "right": 16, "top": 14, "bottom": 10},
        "title": {"text": "Model accuracy", "fontSize": 13,
                  "subtitle": ["Past forecast error (MASE). Lower is better.", "Dark bar: the model in use. Gaps under 5% are noise."]},
        "transform": [{"calculate": "datum.model == 'Gradient boosting' ? 'GBM' : datum.model == 'Naive + seasonal' ? 'Seasonal' : "
                                    "datum.model == 'Combination' ? 'Combo' : datum.model == 'Switch rule' ? 'Switch' : datum.model", "as": "short"},
                      {"joinaggregate": [{"op": "max", "field": "mase", "as": "mx"}]}],
        "encoding": {"x": {"field": "short", "type": "nominal", "sort": {"field": "mase", "op": "min", "order": "ascending"},
                           "axis": {"labelAngle": 0, "labelColor": MUTED, "labelFontSize": 10, "grid": False, "labelPadding": 4}}},
        "layer": [
            {"transform": [{"calculate": "datum.mx * 1.18", "as": "track"}],
             "mark": {"type": "bar", "width": 14, "cornerRadius": 4, "color": "#E9E7F4"},
             "encoding": {"y": {"field": "track", "type": "quantitative", "axis": None, "scale": {"zero": True}}}},
            {"mark": {"type": "bar", "width": 14, "cornerRadius": 4},
             "encoding": {"y": {"field": "mase", "type": "quantitative"},
                          "color": {"condition": {"test": "datum.used == 1", "value": INDIGO}, "value": TEAL},
                          "tooltip": [{"field": "model", "title": "Model"}, {"field": "mase", "format": ".2f", "title": "MASE"},
                                      {"field": "vsb", "format": "+.0%", "title": "vs benchmark"}]}},
            {"transform": [{"calculate": "datum.mx * 1.18", "as": "track"}],
             "mark": {"type": "text", "dy": -7, "fontSize": 10, "fontWeight": 700, "color": INK, "baseline": "bottom"},
             "encoding": {"y": {"field": "track", "type": "quantitative"}, "text": {"field": "mase", "format": ".2f"}}},
        ]}


def page_specs(theme):
    s = dict(hero=spec_hero(), fan=spec_fan(), coverage=spec_coverage(), markets=spec_markets(), trust=spec_trust())
    if theme == "paper":
        s = {k: paperize(v) for k, v in s.items()}
        s["alerts"] = paperize(spec_alerts(PAPER[0], PAPER[3], PAPER[6]))
    else:
        s["alerts"] = spec_alerts()
    return s


# ======================================================================================
# Report (PBIR)
# ======================================================================================
VC = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.0.0/schema.json"
DENEB = "deneb7E15AEF80B9E4D4F8E12924291ECE89A"
BG_NAME = "nga_outlook_background5512094381.png"  # Desktop-style unique resource name


def wj(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")


def lit(v):
    if isinstance(v, bool):
        s = "true" if v else "false"
    elif isinstance(v, (int, float)):
        s = "%gD" % v
    else:
        s = "'%s'" % v.replace("'", "''")
    return {"expr": {"Literal": {"Value": s}}}


def color(c):
    return {"solid": {"color": lit(c)}}


def props(**kw):
    return {"properties": {k: (color(v) if k.lower().endswith("color") or k in ("fill", "background") and isinstance(v, str) and v.startswith("#") else lit(v))
                           for k, v in kw.items()}}


def field(entity, prop, measure=True):
    return {("Measure" if measure else "Column"): {"Expression": {"SourceRef": {"Entity": entity}}, "Property": prop}}


def proj(entity, prop, measure=True, display=None):
    p = {"field": field(entity, prop, measure), "queryRef": "%s.%s" % (entity, prop), "nativeQueryRef": display or prop}
    if display:
        p["displayName"] = display
    return p


def bare_container():
    return {"background": [props(show=False)], "border": [props(show=False)], "dropShadow": [props(show=False)],
            "title": [props(show=False)], "visualHeader": [props(show=False)]}


VISUALS = []


def add(name, box, visual):
    x, y, w, h = box
    VISUALS.append({"$schema": VC, "name": name,
                    "position": {"x": x, "y": y, "z": (len(VISUALS) + 1) * 1000, "width": w, "height": h, "tabOrder": (len(VISUALS) + 1) * 1000},
                    "visual": visual})


def deneb(name, box, spec, fields):
    """fields: list of (entity, property, is_measure, field_name_in_spec)"""
    vis = {"visualType": DENEB,
           "query": {"queryState": {"dataset": {"projections": [proj(e, p, m, d) for e, p, m, d in fields]}}},
           "objects": {"vega": [{"properties": {
               "jsonSpec": lit(json.dumps(spec, ensure_ascii=False, indent=1)),
               "jsonConfig": lit("{}"),
               "provider": lit("vegaLite"),
               "renderMode": lit("svg"),
               "enableTooltips": lit(True),
               "enableContextMenu": lit(True),
               "enableSelection": lit(False),
               "enableHighlight": lit(False)}}]},
           "visualContainerObjects": bare_container(), "drillFilterOtherVisuals": True}
    vis["objects"]["display"] = [props(scrollbarOpacity=0, scrollbarWidth=0)]
    add(name, box, vis)


def L(n):
    return {"expr": {"Literal": {"Value": "%dL" % n}}}


def state(obj_props, sel="default"):
    return {"properties": obj_props, "selector": {"id": sel}}


def button_slicer(name, box, entity, column, default, cols, image_measure=None, font_size=11, sel_fill="#FFFFFF",
                  sel_font=INK, rest_fill="#FFFFFF", rest_transparency=45, rest_font=MUTED, radius=12, gap=12, shadow=True, vpad=8, sel_outline=None, sync=None):
    """Power BI's button slicer (advancedSlicerVisual): designed cards with a selected state, optional image per item."""
    val = "%dL" % default if isinstance(default, int) else "'%s'" % default
    objects = {
        "general": [{"properties": {"filter": {"filter": {
            "Version": 2, "From": [{"Name": "s", "Entity": entity, "Type": 0}],
            "Where": [{"Condition": {"In": {"Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "s"}}, "Property": column}}],
                                            "Values": [[{"Literal": {"Value": val}}]]}}}]}}}}],
        "selection": [props(singleSelect=True, strictSingleSelect=True)],
        "layout": [{"properties": {"rowCount": L(1), "columnCount": L(cols), "cellPadding": L(gap),
                                   "orientation": {"expr": {"Literal": {"Value": "0D"}}},
                                   "showFixedSize": lit(False)}}],
        "shapeCustomRectangle": [state({"tileShape": lit("rectangleRounded"), "rectangleRoundedCurve": L(radius)})],
        "outline": [state({"show": lit(False)})] + ([state({"show": lit(True), "lineColor": color(sel_outline), "weight": L(1)},
                                                            "selection:selected")] if sel_outline else []),
        "label": [state({"show": lit(False)})],
        "selectionIcon": [{"properties": {"show": lit(False)}}],
        "selectedOnly": [{"properties": {"show": lit(False)}}],
        "fillCustom": [
            state({"show": lit(True), "fillColor": color(rest_fill), "transparency": lit(rest_transparency)}),
            state({"fillColor": color(rest_fill), "transparency": lit(max(rest_transparency - 25, 0))}, "interaction:hover"),
            state({"fillColor": color(sel_fill), "transparency": lit(0)}, "selection:selected")],
        "value": [
            {"properties": {"fontColor": color(rest_font), "fontSize": lit(font_size), "horizontalAlignment": lit("center"),
                            "verticalAlignment": lit("middle"), "bold": lit(False),
                            "fontFamily": lit("'Segoe UI Semibold', wf_segoe-ui_semibold, helvetica, arial, sans-serif")},
             "selector": {"id": "default", "hierarchyMatching": 1}},
            state({"fontColor": color(sel_font), "bold": lit(True)}, "selection:selected")],
        "padding": [state({"paddingSelection": lit("Custom"), "topMargin": L(vpad), "bottomMargin": L(vpad),
                           "leftMargin": L(4), "rightMargin": L(4)})],
    }
    if shadow:
        objects["shadowCustom"] = [state({"show": lit(False)}),
                                   state({"show": lit(True), "color": color(INDIGO), "transparency": lit(86),
                                          "shadowBlur": L(18), "shadowDistance": L(6), "angle": L(90)}, "selection:selected")]
    if image_measure:
        objects["image"] = [
            state({"show": lit(True), "sourceType": lit("imageUrl"), "position": lit("Top"), "height": L(58),
                   "imageAreaSize": L(62), "padding": L(2), "enhancedFit": lit("Normal")}),
            {"properties": {"url": {"expr": field("_Measures", image_measure)}},
             "selector": {"data": [{"dataViewWildcard": {"matchingOption": 1}}], "id": "default", "hierarchyMatching": 1}}]
    vis = {"visualType": "advancedSlicerVisual",
           "query": {"queryState": {"Values": {"projections": [proj(entity, column, measure=False)]}}},
           "objects": objects,
           "visualContainerObjects": dict(bare_container(), padding=[props(top=0, bottom=0, left=0, right=0)]),
           "drillFilterOtherVisuals": True}
    if sync:  # keep the same food and horizon selected on both pages
        vis["syncGroup"] = {"groupName": sync, "fieldChanges": True, "filterChanges": True}
    add(name, box, vis)


def textbox(name, box, paragraphs):
    paras = [{"textRuns": [{"value": t, "textStyle": dict({"fontFamily": fam, "fontSize": "%gpt" % size, "color": col})}
                           for t, size, col, fam in runs]} for runs in paragraphs]
    add(name, box, {"visualType": "textbox", "objects": {"general": [{"properties": {"paragraphs": paras}}]},
                    "visualContainerObjects": dict(bare_container(), padding=[props(top=0, bottom=0, left=0, right=0)])})


PAGES = [("outlook", "Outlook", "color"), ("paper", "Paper Quiet", "paper")]
RAIL = [("house-f", "outlook"), ("circle-half-f", "paper"), ("github-logo-f", None)]  # every icon does something
RAIL_TOP, RAIL_STEP = 62, 56


def rail_y(i):
    return G["rail"][1] + RAIL_TOP + i * RAIL_STEP


def build_page(page_id, theme):
    th = THEMES[theme]
    sp = page_specs(theme)
    sfx = "" if theme == "color" else "_" + theme
    textbox("app_title" + sfx, G["title"], [
        [("Food Price Outlook", 18, th["ink"], "Segoe UI Bold")],
        [("Nigeria · forecast issued Nov 2026 · World Bank RTFP observed prices", 9, th["muted"], "Segoe UI")]])
    hx, hy, hw, hh = G["horizon"]
    button_slicer("slicer_horizon" + sfx, (hx + 6, hy + 6, hw - 12, hh - 12), "Horizon", "Horizon", "6 months", cols=3, font_size=10.5,
                  sel_fill=th["horizon_sel"], sel_font=th["horizon_sel_font"], rest_font=th["muted"], rest_transparency=100,
                  radius=6, gap=4, shadow=False, vpad=0, sync="horizon")
    deneb("hero" + sfx, G["hero_vis"], sp["hero"], [
        ("_Measures", "Hero title", True, "title"), ("_Measures", "Hero subtitle", True, "subtitle"),
        ("_Measures", "Pill last", True, "pill_last"), ("_Measures", "Pill forecast", True, "pill_forecast"),
        ("_Measures", "Pill budget", True, "pill_budget")])
    cx, cy, cw, ch = G["chips"]
    button_slicer("slicer_food" + sfx, (cx - 6, cy - 6, cw + 12, ch + 12), "Commodity", "Food", "Yam", cols=5, image_measure=th["chip_image"],
                  font_size=11, gap=12, shadow=False, rest_fill=th["chip_rest"], rest_transparency=0, rest_font=th["chip_font"],
                  sel_fill=th["chip_sel"], sel_font=th["ink"], sel_outline=th["chip_outline"], radius=RAD["inner"], sync="food")
    deneb("fan" + sfx, G["fan"], sp["fan"], [
        ("Calendar", "Month", False, "month"), ("_Measures", "Observed price", True, "obs"), ("_Measures", "Fan forecast", True, "p50"),
        ("_Measures", "Fan low 80", True, "lo80"), ("_Measures", "Fan high 80", True, "hi80"), ("_Measures", "Fan low 95", True, "lo95"),
        ("_Measures", "Fan high 95", True, "hi95"), ("_Measures", "Fan budget", True, "budget"), ("_Measures", "Fan knot", True, "knot")])
    deneb("coverage" + sfx, G["cov"], sp["coverage"], [
        ("Backtest", "period", False, "period"), ("Backtest", "period_order", False, "order"),
        ("_Measures", "Range held", True, "held"), ("_Measures", "Backtest n", True, "n")])
    deneb("alerts" + sfx, G["alert"], sp["alerts"], [
        ("_Measures", "Alert precision", True, "prec"), ("_Measures", "Alert recall", True, "rec"),
        ("_Measures", "Alerts issued", True, "alerts"), ("_Measures", "Large rises", True, "events")])
    deneb("markets" + sfx, G["markets"], sp["markets"], [
        ("Market", "market", False, "market"), ("Market", "adm1_name", False, "adm1"),
        ("_Measures", "Last observed", True, "last"), ("_Measures", "Forecast", True, "fc"), ("_Measures", "Low 80", True, "lo80"),
        ("_Measures", "High 80", True, "hi80"), ("_Measures", "Budget on", True, "budget"), ("_Measures", "Alert flag", True, "alert"),
        ("_Measures", "GBM change", True, "gbm"), ("_Measures", "Markets subtitle", True, "subtitle")])
    deneb("trust" + sfx, G["trust"], sp["trust"], [
        ("Metrics", "model", False, "model"), ("_Measures", "MASE", True, "mase"), ("_Measures", "MASE vs benchmark", True, "vsb"),
        ("_Measures", "Model used flag", True, "used")])
    # Invisible buttons over the rail icons: the two page icons switch pages, the last opens the GitHub repo
    for i, (icon_name, target) in enumerate(RAIL):
        if target == page_id:
            continue
        link = props(show=True, type="WebUrl", webUrl=REPO_URL) if target is None else props(show=True, type="PageNavigation", navigationSection=target)
        tip = "Open the code on GitHub" if target is None else "Go to the %s page" % dict((p, n) for p, n, _ in PAGES)[target]
        add("nav_%d%s" % (i, sfx), (25, rail_y(i) - 5, 40, 40), {
            "visualType": "actionButton",
            "objects": {"icon": [props(shapeType="blank")], "fill": [props(show=False)], "outline": [props(show=False)]},
            "visualContainerObjects": {"visualLink": [dict(link, properties=dict(link["properties"], tooltip=lit(tip)))],
                                       "background": [props(show=False)], "title": [props(show=False)]},
            "drillFilterOtherVisuals": True})


# ======================================================================================
# Background image (cards, rail, logo, hero photo) rendered with headless Chrome
# ======================================================================================
def background_html(theme="color", page_id="outlook"):
    th = THEMES[theme]

    def box(k, extra=""):
        x, y, w, h = G[k]
        return "left:%dpx;top:%dpx;width:%dpx;height:%dpx;%s" % (x, y, w, h, extra)

    icons = json.loads((DESIGN / "icons.json").read_text())

    def icon(n, c, s=22):
        return '<svg width="%d" height="%d" viewBox="0 0 256 256" fill="%s">%s</svg>' % (s, s, c, icons[n])

    rail = "".join('<div class="it">%s%s</div>' % ('<span class="bar"></span>' if t == page_id else "",
                                                   icon(n, th["rail_on"] if t == page_id else th["rail_off"]))
                   for n, t in RAIL)
    hx0, hpw = HERO_PHOTO
    hch = G["hero_card"][3]
    mask = "linear-gradient(90deg,transparent 0%,rgba(0,0,0,.5) 32%,#000 64%)"
    hero_photo = (f'<div style="position:absolute;left:{hx0}px;top:0;width:{hpw}px;height:{hch}px;'
                  f'-webkit-mask-image:{mask};mask-image:{mask}">'
                  f'<img src="{photo_uri("market")}" style="width:100%;height:100%;object-fit:cover;object-position:62% 70%;'
                  f'filter:{th["photo_filter"]}">'
                  f'<div style="position:absolute;inset:0;background:{th["hero_tint"]}"></div></div>')
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
*{{box-sizing:border-box;margin:0}}
body{{width:1280px;height:720px;overflow:hidden;background:{th['canvas']};position:relative}}
.a{{position:absolute}}
.card{{position:absolute;background:{th['card']};border-radius:{RAD['card']}px;box-shadow:{th['shadow']}}}
.rail{{position:absolute;{box('rail')}background:{th['rail']};border-top-right-radius:{RAD['rail']}px;display:flex;flex-direction:column;align-items:center;padding-top:{RAIL_TOP}px;gap:{RAIL_STEP - 30}px}}
.rail .it{{position:relative;width:90px;height:30px;display:flex;align-items:center;justify-content:center}}
.rail .bar{{position:absolute;left:0;top:3px;width:4px;height:24px;background:{th['rail_on']};border-radius:0 3px 3px 0}}
</style></head><body>
<div class="a" style="{box('logo')}border-radius:{RAD['inner']}px;background:{th['logo_bg']};display:flex;align-items:center;justify-content:center;box-shadow:{th['shadow']}">{icon('basket-f', th['logo_ink'], 26)}</div>
<div class="rail">{rail}</div>
<div class="card" style="{box('horizon')}border-radius:{RAD['control']}px"></div>
<div class="card" style="{box('hero_card')}background:{th['hero_bg']};box-shadow:{th['hero_glow']};overflow:hidden">{hero_photo}</div>
<div class="card" style="{box('fan')}"></div>
<div class="card" style="{box('cov')}"></div>
<div class="card" style="{box('alert')}background:{th['alert_card']}"></div>
<div class="a" style="{box('panel')}background:{th['panel']};border-radius:{RAD['panel']}px"></div>
<div class="card" style="{box('trust')}border-radius:{RAD['inner']}px;box-shadow:none"></div>
</body></html>"""


def render_background(path, theme="color", page_id="outlook"):
    chrome_shot(background_html(theme, page_id), path, scale=2)


def background_uri(theme, page_id):
    with tempfile.TemporaryDirectory() as td:
        bgp = Path(td) / "bg.png"
        render_background(bgp, theme, page_id)
        from PIL import Image
        im = Image.open(bgp).convert("RGB")
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=90, optimize=True)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def page_background(uri, canvas):
    """Per-page background (the theme's page background only covers the first look)."""
    return {"background": [{"properties": {"image": {"image": {"name": lit("background"), "url": lit(uri), "scaling": lit("Fit")}},
                                           "transparency": lit(0)}}],
            "outspace": [{"properties": {"color": color(canvas), "transparency": lit(0)}}]}


def write_report(root):
    d = root / "definition"
    res = root / "StaticResources" / "RegisteredResources"
    res.mkdir(parents=True)
    bg_uri = background_uri("color", "outlook")
    theme = {"name": "NGA Outlook", "dataColors": [TEAL, ORANGE, CORAL, INDIGO, MUTED, "#9DB9DD", "#2E8B57", "#7F5AB5"],
             "background": "#FFFFFF", "foreground": INK, "tableAccent": INDIGO,
             "textClasses": {"label": {"fontFace": "Segoe UI", "color": INK}},
             "visualStyles": {"page": {"*": {
                 "background": [{"image": {"name": "background", "url": bg_uri, "scaling": "Fit"}, "transparency": 0}],
                 "outspace": [{"color": {"solid": {"color": CANVAS}}, "transparency": 0}]}}}}
    wj(res / "nga_outlook_theme.json", theme)
    wj(root / "definition.pbir", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definitionProperties/2.0.0/schema.json",
        "version": "4.0", "datasetReference": {"byPath": {"path": "../%s.SemanticModel" % NAME}}})
    d.mkdir(parents=True, exist_ok=True)
    wj(d / "report.json", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/report/3.0.0/schema.json",
        "themeCollection": {"customTheme": {"name": "nga_outlook_theme.json",
                                            "reportVersionAtImport": {"visual": "2.0.0", "report": "3.0.0", "page": "2.0.0"},
                                            "type": "RegisteredResources"}},
        "publicCustomVisuals": [DENEB],
        "resourcePackages": [{"name": "RegisteredResources", "type": "RegisteredResources",
                              "items": [{"name": "nga_outlook_theme.json", "path": "nga_outlook_theme.json", "type": "CustomTheme"}]}],
        "settings": {"useStylableVisualContainerHeader": True, "defaultDrillFilterOtherVisuals": True}})
    wj(d / "version.json", {"$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/versionMetadata/1.0.0/schema.json",
                            "version": "2.0.0"})
    (d / "pages").mkdir()
    wj(d / "pages" / "pages.json",
       {"$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/pagesMetadata/1.0.0/schema.json",
        "pageOrder": [p for p, _, _ in PAGES], "activePageName": PAGES[0][0]})
    for page_id, display, th in PAGES:
        VISUALS.clear()
        build_page(page_id, th)
        vdir = d / "pages" / page_id / "visuals"
        vdir.mkdir(parents=True)
        page = {"$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/page/2.0.0/schema.json",
                "name": page_id, "displayName": display, "displayOption": "FitToPage", "height": 720, "width": 1280}
        if th != "color":
            page["objects"] = page_background(background_uri(th, page_id), THEMES[th]["canvas"])
        wj(d / "pages" / page_id / "page.json", page)
        for v in VISUALS:
            (vdir / v["name"]).mkdir()
            wj(vdir / v["name"] / "visual.json", v)


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    write_model(OUT / ("%s.SemanticModel" % NAME))
    write_report(OUT / ("%s.Report" % NAME))
    wj(OUT / ("%s.pbip" % NAME), {"$schema": "https://developer.microsoft.com/json-schemas/fabric/pbip/pbipProperties/1.0.0/schema.json",
                                  "version": "1.0", "artifacts": [{"report": {"path": "%s.Report" % NAME}}],
                                  "settings": {"enableAutoRecovery": True}})
    (OUT / ".gitignore").write_text("**/.pbi/localSettings.json\n**/.pbi/cache.abf\n", encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
