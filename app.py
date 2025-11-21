# app.py
import pandas as pd
import plotly.express as px
import re
from dash import Dash, dcc, html, Input, Output, State

# -------------------------
# Load dataset from Google Drive
# -------------------------
FILE_ID = "11WUL3DJlbgZTbOvN81cqmhBspJGUPZqh"
url = f"https://drive.google.com/uc?id={FILE_ID}"
df = pd.read_csv(url, low_memory=False)

# Standardize column names
df.columns = df.columns.str.strip().str.upper()

# Ensure CRASH_DATETIME exists
if "CRASH_DATETIME" not in df.columns:
    if "CRASH DATE" in df.columns and "CRASH TIME" in df.columns:
        df["CRASH_DATETIME"] = pd.to_datetime(
            df["CRASH DATE"].astype(str) + " " + df["CRASH TIME"].astype(str),
            errors="coerce"
        )
    else:
        df["CRASH_DATETIME"] = pd.NaT
else:
    df["CRASH_DATETIME"] = pd.to_datetime(df["CRASH_DATETIME"], errors="coerce")

# Helper columns
if "YEAR" not in df.columns:
    df["YEAR"] = df["CRASH_DATETIME"].dt.year

# Ensure numeric columns exist
for c in ["PERSONS_COUNT","INJURED_PERSONS","KILLED_PERSONS",
          "NUMBER OF PERSONS INJURED","NUMBER OF PERSONS KILLED"]:
    if c not in df.columns:
        df[c] = 0

# Fix BOROUGH
if "BOROUGH" in df.columns:
    df["BOROUGH"] = df["BOROUGH"].astype("string").str.strip().str.title()
else:
    df["BOROUGH"] = "Unknown"

# Combine contributing factors
factor_cols = [f"CONTRIBUTING FACTOR VEHICLE {i}" for i in range(1,6) if f"CONTRIBUTING FACTOR VEHICLE {i}" in df.columns]
if factor_cols:
    df['UNIFIED_FACTOR'] = df[factor_cols].bfill(axis=1).iloc[:,0].fillna('Unknown')
else:
    df['UNIFIED_FACTOR'] = 'Unknown'

# Dropdown options
borough_options = [{"label": b, "value": b} for b in sorted(df["BOROUGH"].dropna().unique())]
year_options = [{"label": str(y), "value": y} for y in sorted(df["YEAR"].dropna().unique())]
factor_options = [{"label": f, "value": f} for f in sorted(df['UNIFIED_FACTOR'].unique())]

# -------------------------
# Search parser
# -------------------------
BOROUGHS = set([b.lower() for b in df["BOROUGH"].dropna()])
def parse_search(q):
    if not q or not str(q).strip():
        return {}
    s = str(q).lower()
    out = {}
    yrs = re.findall(r"\b(20[1-2]\d|201[2-9]|202[0-9]|2025)\b", s)
    if yrs:
        out["year"] = int(yrs[0])
    for b in BOROUGHS:
        if b in s:
            out["borough"] = b.title()
            break
    if "pedestrian" in s or "ped " in s or "ped." in s:
        out["person_type"] = "pedestrian"
    if "killed" in s or "fatal" in s:
        out["injury_type"] = "killed"
    if "injur" in s:
        out["injury_type"] = "injured"
    return out

# -------------------------
# Filtering helper
# -------------------------
def apply_filters(dfin, borough=None, year=None, factor=None, search_filters=None):
    d = dfin
    injury_type = None
    if search_filters:
        borough = borough or search_filters.get("borough")
        year = year or search_filters.get("year")
        injury_type = search_filters.get("injury_type")

    if borough:
        d = d[d["BOROUGH"] == borough]
    if year:
        d = d[d["YEAR"] == int(year)]
    if factor and str(factor).strip():
        fac = str(factor).strip().lower()
        d = d[d['UNIFIED_FACTOR'].str.lower().str.contains(fac, na=False)]

    if injury_type == "killed":
        d = d[d.get("KILLED_PERSONS", d.get("NUMBER OF PERSONS KILLED", pd.Series([0]))) > 0]
    if injury_type == "injured":
        d = d[d.get("INJURED_PERSONS", d.get("NUMBER OF PERSONS INJURED", pd.Series([0]))) > 0]

    return d

# -------------------------
# Dash app
# -------------------------
app = Dash(__name__, title="NYC Collisions Explorer")

app.layout = html.Div([
    html.H2("NYC Motor Vehicle Collisions — Explorer", style={"textAlign":"center"}),

    html.Div([
        html.Div([html.Label("Borough"), dcc.Dropdown(options=borough_options, id="dd-borough", placeholder="All")], style={"width":"24%","display":"inline-block","paddingRight":"8px"}),
        html.Div([html.Label("Year"), dcc.Dropdown(options=year_options, id="dd-year", placeholder="All")], style={"width":"16%","display":"inline-block","paddingRight":"8px"}),
        html.Div([html.Label("Contributing Factor"), dcc.Dropdown(options=factor_options, id="dd-factor", placeholder="All", searchable=True)], style={"width":"40%","display":"inline-block","paddingRight":"8px"}),
    ], style={"marginBottom":"12px","padding":"0 12px"}),

    html.Div([
        dcc.Input(id="search-query", type="text", placeholder="Search...", style={"width":"75%"}),
        html.Button("Generate Report", id="btn-generate", n_clicks=0, style={"marginLeft":"8px","height":"38px"})
    ], style={"padding":"0 12px","marginBottom":"12px"}),

    html.Div(id="summary", style={"padding":"0 12px","marginBottom":"12px"}),

    html.Div([
        dcc.Graph(id="fig-bar", style={"width":"49%","display":"inline-block"}),
        dcc.Graph(id="fig-line", style={"width":"49%","display":"inline-block"})
    ], style={"padding":"0 12px"}),

    html.Div([
        dcc.Graph(id="fig-pie", style={"width":"49%","display":"inline-block"}),
        dcc.Graph(id="fig-heat", style={"width":"49%","display":"inline-block"})
    ], style={"padding":"0 12px","marginTop":"8px"})
])

@app.callback(
    Output("summary","children"),
    Output("fig-bar","figure"),
    Output("fig-line","figure"),
    Output("fig-pie","figure"),
    Output("fig-heat","figure"),
    Input("btn-generate","n_clicks"),
    State("dd-borough","value"),
    State("dd-year","value"),
    State("dd-factor","value"),
    State("search-query","value"),
    prevent_initial_call=False
)
def update_all(n_clicks, borough, year, factor, query):
    search_filters = parse_search(query)
    d = apply_filters(df, borough=borough, year=year, factor=factor, search_filters=search_filters)

    total_crashes = len(d)
    persons = int(d.get("PERSONS_COUNT", d.get("NUMBER OF PERSONS INJURED", pd.Series([0]))).sum())
    injured = int(d.get("INJURED_PERSONS", d.get("NUMBER OF PERSONS INJURED", pd.Series([0]))).sum())
    killed = int(d.get("KILLED_PERSONS", d.get("NUMBER OF PERSONS KILLED", pd.Series([0]))).sum())
    summary = html.Div([
        html.B(f"Filtered crashes: {total_crashes:,}"),
        html.Span(f"  — persons involved: {persons:,}"),
        html.Span(f"  — injured: {injured:,}"),
        html.Span(f"  — killed: {killed:,}", style={"color":"firebrick","paddingLeft":"12px"})
    ])

    bar_df = d["BOROUGH"].value_counts().reset_index()
    bar_df.columns = ["BOROUGH","count"]
    fig_bar = px.bar(bar_df, x="BOROUGH", y="count", title="Crashes by Borough", text="count")

    line_df = d.groupby("YEAR")["COLLISION_ID"].count().reset_index().sort_values("YEAR")
    line_df.columns = ["year","count"]
    fig_line = px.line(line_df, x="year", y="count", title="Crashes by Year", markers=True)

    inj_total = int(d.get("NUMBER OF PERSONS INJURED", d.get("INJURED_PERSONS", pd.Series([0]))).sum())
    killed_total = int(d.get("NUMBER OF PERSONS KILLED", d.get("KILLED_PERSONS", pd.Series([0]))).sum())
    pie_df = pd.DataFrame({"type":["Injured","Killed"], "count":[inj_total, killed_total]})
    fig_pie = px.pie(pie_df, names="type", values="count", title="Persons: Injured vs Killed")

    if "CRASH_DATETIME" in d.columns:
        heat_src = d.dropna(subset=["CRASH_DATETIME"]).assign(hour=d["CRASH_DATETIME"].dt.hour, dow=d["CRASH_DATETIME"].dt.day_name())
        fig_heat = px.density_heatmap(heat_src, x="hour", y="dow", nbinsx=24, title="Crash density (Hour vs Day)") if len(heat_src) > 0 else px.imshow([[0]], title="No datetime data")
    else:
        fig_heat = px.imshow([[0]], title="No datetime data")

    return summary, fig_bar, fig_line, fig_pie, fig_heat

if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=8050)

