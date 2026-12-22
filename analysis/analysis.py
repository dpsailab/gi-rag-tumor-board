# =========================
# Imports
# =========================
import os
import itertools
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
from scipy.stats import chi2, norm
from statsmodels.stats.proportion import proportion_confint
import ast


# =========================
# Paths & global settings
# =========================
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_PATH = os.path.join(SCRIPT_DIR, "..", "data", "anonymized_dataset", "Tumorboard_ChatGPT_anonymized_dataset.csv")
TABLE_DIR = os.path.join(SCRIPT_DIR, "tables")
IMG_DIR = os.path.join(SCRIPT_DIR, "img")

# Ensure directories exist
os.makedirs(TABLE_DIR, exist_ok=True)
os.makedirs(IMG_DIR, exist_ok=True)

# Plot settings (default matplotlib style, as in the manuscript figures)
SHOW_PLOTS = False  # set True to display figures interactively; figures are always saved to IMG_DIR


def _finish_figure(fig=None):
    """Show the current figure if SHOW_PLOTS is True, otherwise close it."""
    if SHOW_PLOTS:
        plt.show()
    else:
        plt.close(fig if fig is not None else plt.gcf())

# =========================
# Column definitions
# =========================
REFERENCE_COL = "anonymized_tumorboard_recommedation"

MODEL_COLS = [
    'No retrieval_4o-mini', 'No retrieval_4o',
    'Assistant with guidelines_4o-mini', 'Assistant with guidelines_4o',
    'RAG w/ Full Corpora_4o-mini', 'RAG w/ Full Corpora_4o',
    'RAG w/ Selected Corpora_4o-mini', 'RAG w/ Selected Corpora_4o',
    'rw-No retrieval_4o-mini', 'rw-No retrieval_4o',
    'rw-Assistant with guidelines_4o-mini', 'rw-Assistant with guidelines_4o',
    'rw-RAG w/ Full Corpora_4o-mini', 'rw-RAG w/ Full Corpora_4o',
    'rw-RAG w/ Selected Corpora_4o-mini', 'rw-RAG w/ Selected Corpora_4o'
]

# Map values to the labels used in the manuscript figures
VALUE_RENAME = {
    "esophageal": "Oesophagus-Ca",
    "pancreatic": "Pancreatic-Ca",
    "gastric": "Gastric-Ca",
    "colorectal": "Colorectal-Ca",
    "hepatobiliary": "Hepatobiliary-Ca",
    1: "First Presentation",
    2: "FUP-Consultation",
    "1": "First Presentation",
    "2": "FUP-Consultation",
    "Diagnostics": "Further Diagnostics",
    "Follow-up": "Active Surveillance",
}

# Column titles used in figure titles
TITLE_COLUMN_RENAME = {
    "tumour_type": "Tumor Type",
    "presentation": "Consultation Type",
    "mdt_primary_treatment": "Tumor Board Recommendation",
}

# Colors and hatch patterns for bar plots (GPT-4o: blue, dotted; GPT-4o-mini: yellow, diagonal lines)
COLOR_4O = '#1E90FF'
COLOR_4O_MINI = '#FFD700'
PATTERN_4O = '.'
PATTERN_4O_MINI = '\\\\'
BAR_WIDTH = 0.35

# =========================
# Data loading
# =========================
def load_data(path: str) -> pd.DataFrame:
    """
    Load anonymized tumor board dataset.

    The 'anonymized_tumorboard_recommedation_treatment' column is expected to contain lists.
    """


    df = pd.read_csv(path, converters={
        "anonymized_tumorboard_recommedation_treatment": lambda x: ast.literal_eval(x) if pd.notna(x) else []
    })

    # Primary MDT recommendation (first documented option), used for the sub-analysis by recommendation type
    df["mdt_primary_treatment"] = df["anonymized_tumorboard_recommedation_treatment"].apply(
        lambda x: x[0] if isinstance(x, list) and len(x) > 0 else None
    )

    print(f"Loaded dataset with {len(df)} cases")
    return df

# =========================
# Correctness calculations
# =========================
def calculate_correct_percentages(df: pd.DataFrame, model_cols: list) -> dict:
    """Return the percentage of concordant recommendations per model."""
    return {col: df[f"{col}_treatment_concordance"].mean() * 100 for col in model_cols}

def calculate_correct_counts(df: pd.DataFrame, model_cols: list) -> dict:
    """Return the count of concordant recommendations per model."""
    return {col: df[f"{col}_treatment_concordance"].sum() for col in model_cols}

# =========================
# Overall agreement with 95% CI
# =========================
def compute_overall_agreement_with_CI(df: pd.DataFrame, model_cols: list, alpha=0.05, save_dir=None):
    """
    Compute overall agreement percentages with 95% confidence intervals (Wilson method)
    for all models.

    Returns a dictionary and optionally saves a CSV to `save_dir`.
    """
    n_total = len(df)
    results = {}

    print("\n=== Overall Agreement Percentages with 95% CI ===")
    for col in model_cols:
        correct = df[f"{col}_treatment_concordance"].sum()
        p = correct / n_total
        ci_low, ci_up = proportion_confint(count=correct, nobs=n_total, alpha=alpha, method='wilson')
        results[col] = {"percent": p*100, "ci_lower": ci_low*100, "ci_upper": ci_up*100}
        print(f"{col}: {p*100:.2f}% ({correct}/{n_total}), 95% CI: {ci_low*100:.2f}% - {ci_up*100:.2f}%")

    if save_dir:
        os.makedirs(save_dir, exist_ok=True)
        ci_df = pd.DataFrame.from_dict(results, orient='index')
        save_path = os.path.join(save_dir, "overall_agreement_with_CI.csv")
        ci_df.to_csv(save_path)
        print(f"Saved overall agreement with 95% CI to {save_path}")

    return results


# =========================
# Sub-analysis with 95% CI per categorical column
# =========================
def sub_analysis_with_CI(df: pd.DataFrame, category_col: str, model_cols: list, rename_dict=None, alpha=0.05,
                         save_dir=None):
    """
    Compute agreement percentages and 95% confidence intervals per value of a categorical column.

    Parameters:
    - df: pandas DataFrame
    - category_col: column name to group by (e.g., 'tumour_type', 'presentation')
    - model_cols: list of model columns (without _treatment_concordance suffix)
    - rename_dict: optional dict to map column names to nicer labels
    - alpha: significance level for CI (default 0.05)
    - save_dir: if specified, save CSVs for each category

    Returns:
    - results_dict: nested dictionary {category_value: {model_col: {"percent":..., "ci_lower":..., "ci_upper":...}}}
    """
    from statsmodels.stats.proportion import proportion_confint
    import os

    z = norm.ppf(1 - alpha / 2)
    results_dict = {}
    categories = df[category_col].unique()

    if save_dir:
        os.makedirs(save_dir, exist_ok=True)

    print(f"\n=== 95% CI per {category_col} ===")
    for cat in categories:
        df_sub = df[df[category_col] == cat]
        n = len(df_sub)
        print(f"\n{category_col}: {VALUE_RENAME.get(cat, cat)} (N={n})")
        results_dict[cat] = {}

        for col in model_cols:
            correct = df_sub[f"{col}_treatment_concordance"].sum()
            p = correct / n if n > 0 else 0
            # Wilson confidence interval using statsmodels
            ci_low, ci_up = proportion_confint(count=correct, nobs=n, alpha=alpha, method='wilson') if n > 0 else (0, 0)

            results_dict[cat][col] = {"percent": p * 100, "ci_lower": ci_low * 100, "ci_upper": ci_up * 100}

            label = rename_dict[col] if rename_dict and col in rename_dict else col
            print(f"{label}: {p * 100:.2f}% ({correct}/{n}), 95% CI: {ci_low * 100:.2f}% - {ci_up * 100:.2f}%")

        # Optionally save CSV for this category
        if save_dir:
            df_cat = pd.DataFrame.from_dict(results_dict[cat], orient='index')
            save_path = os.path.join(save_dir, f"{category_col}_{cat}_CI.csv")
            df_cat.to_csv(save_path)
            print(f"Saved 95% CI table to {save_path}")

    return results_dict


# =========================
# Statistical tests
# =========================
def run_mcnemar(df: pd.DataFrame, col1: str, col2: str, alpha=0.05) -> dict:
    """Perform McNemar test for two treatment concordance columns."""
    b = np.sum((df[f"{col1}_treatment_concordance"] == 1) & (df[f"{col2}_treatment_concordance"] == 0))
    c = np.sum((df[f"{col1}_treatment_concordance"] == 0) & (df[f"{col2}_treatment_concordance"] == 1))
    stat = ((abs(b - c) - 1) ** 2) / (b + c) if (b + c) > 0 else 0
    p = chi2.sf(stat, 1)
    return {"b": b, "c": c, "statistic": stat, "pvalue": p, "reject": p < alpha}

def run_cochran_q(df: pd.DataFrame, model_cols: list, alpha=0.05) -> dict:
    """Perform Cochran's Q test across all models."""
    X = df[[f"{col}_treatment_concordance" for col in model_cols]].values
    k = X.shape[1]
    row_sums = X.sum(axis=1)
    col_sums = X.sum(axis=0)
    T = X.sum()
    Q = (k * (k - 1) * np.sum((col_sums - T / k) ** 2)) / np.sum(row_sums * (k - row_sums))
    p = chi2.sf(Q, k - 1)
    return {"Q": Q, "df": k - 1, "pvalue": p, "reject": p < alpha}

def save_primary_contingency_tables(df: pd.DataFrame, save_dir="tables"):
    """
    Paired contingency tables and McNemar tests (continuity correction) for the prespecified
    primary comparisons: baseline (no retrieval, original query) vs optimized configuration
    (rewritten query + curated-corpus RAG), per model (Supplementary Table 9).
    """
    comparisons = [
        ("GPT-4o-mini", "No retrieval_4o-mini", "rw-RAG w/ Selected Corpora_4o-mini"),
        ("GPT-4o", "No retrieval_4o", "rw-RAG w/ Selected Corpora_4o"),
    ]
    rows = []
    for model, base, opt in comparisons:
        a = df[f"{base}_treatment_concordance"]
        o = df[f"{opt}_treatment_concordance"]
        res = run_mcnemar(df, base, opt)
        rows.append({
            "model": model,
            "both_concordant": int(((a == 1) & (o == 1)).sum()),
            "baseline_only": int(res["b"]),
            "optimized_only": int(res["c"]),
            "neither_concordant": int(((a == 0) & (o == 0)).sum()),
            "chi2_continuity_corrected": round(res["statistic"], 2),
            "p_value": round(res["pvalue"], 4),
        })
    table = pd.DataFrame(rows)
    os.makedirs(save_dir, exist_ok=True)
    save_path = os.path.join(save_dir, "primary_comparisons_contingency.csv")
    table.to_csv(save_path, index=False)
    print("\n=== Primary comparisons: paired contingency tables (Supplementary Table 9) ===")
    print(table.to_string(index=False))
    print(f"Saved to {save_path}")
    return table

# =========================
# McNemar Power
# =========================
def mcnemar_power(b, c, alpha=0.05):
    """Approximate power of McNemar's test using normal approximation."""
    n_disc = b + c
    if n_disc == 0:
        return 0.0
    delta = abs(b - c) / np.sqrt(b + c)
    z_alpha = norm.ppf(1 - alpha / 2)
    return 1 - norm.cdf(z_alpha - delta)

def mcnemar_power_from_df(df, col1, col2, alpha=0.05):
    """Compute McNemar power from two columns of treatment concordance."""
    b = np.sum((df[f"{col1}_treatment_concordance"] == 1) & (df[f"{col2}_treatment_concordance"] == 0))
    c = np.sum((df[f"{col1}_treatment_concordance"] == 0) & (df[f"{col2}_treatment_concordance"] == 1))
    power = mcnemar_power(b, c, alpha)
    return {"b": b, "c": c, "discordant_n": b + c, "power": power}

def compute_and_plot_power_matrix(df, model_cols, rename_dict, alpha=0.05, figsize=(12,12), save_dir="img"):
    """
    Compute McNemar power for all model pairs and plot as a symmetric matrix.

    Saves a CSV and PNG figure to `save_dir`.
    """
    os.makedirs(save_dir, exist_ok=True)

    # Rename columns for display
    renamed_columns = [rename_dict.get(col, col) for col in model_cols]
    axis_labels = [f"{col.split('_')[0]} 4o-mini" if "4o-mini" in col else f"{col.split('_')[0]} 4o" for col in renamed_columns]

    n = len(model_cols)
    power_matrix = pd.DataFrame(np.zeros((n,n)), index=renamed_columns, columns=renamed_columns)

    # Compute pairwise power
    for i in range(n):
        for j in range(i, n):
            if i == j:
                power_matrix.iloc[i,j] = 1.0
            else:
                res = mcnemar_power_from_df(df, model_cols[i], model_cols[j], alpha)
                power_matrix.iloc[i,j] = res['power']
                power_matrix.iloc[j,i] = res['power']

    # Plot matrix
    plt.figure(figsize=figsize)
    im = plt.imshow(power_matrix, cmap='coolwarm', vmin=0, vmax=1)
    for i in range(n):
        for j in range(n):
            plt.text(j, i, f"{power_matrix.iloc[i,j]:.2f}", ha='center', va='center', fontsize=8)
    plt.xticks(range(n), axis_labels, rotation=90)
    plt.yticks(range(n), axis_labels)
    plt.colorbar(im, label="McNemar Power")
    plt.title("McNemar Power Matrix")
    plt.tight_layout()
    plt.savefig(os.path.join(save_dir, "mcnemar_power_matrix.png"), dpi=300, bbox_inches='tight')
    print(f"Power matrix figure saved at {save_dir}/mcnemar_power_matrix.png")
    _finish_figure()

    # Save CSV
    csv_path = os.path.join(TABLE_DIR, "mcnemar_power_matrix.csv")
    power_matrix.to_csv(csv_path)
    print(f"Power matrix CSV saved at {csv_path}")

    return power_matrix


# =========================
# Full / Mostly Right/Wrong Analysis
# =========================
def analyze_correctness_extremes(df: pd.DataFrame, model_cols: list, comparison_col_prefix="_treatment_concordance",
                                 save_dir="tables"):
    """
    Analyze cases that are always wrong, mostly right (>90%), and always right (100%).

    Adds a 'Correct_Percentage' column to df, saves subsets to Excel,
    and prints counts & diagnosis distributions.
    """
    os.makedirs(save_dir, exist_ok=True)

    # Calculate number of correct models per row
    correctness_counts = df[[f"{col}{comparison_col_prefix}" for col in model_cols]].sum(axis=1)

    total_models = len(model_cols)
    df['Correct_Percentage'] = (correctness_counts / total_models) * 100

    # Subsets
    always_wrong = df[df['Correct_Percentage'] <= 30].copy()
    mostly_right_90 = df[df['Correct_Percentage'] > 90].copy()
    always_right_100 = df[df['Correct_Percentage'] == 100].copy()

    # Save to Excel
    always_wrong_path = os.path.join(save_dir, "always_wrong.csv")
    mostly_right_90_path = os.path.join(save_dir, "mostly_right_90.csv")
    always_right_100_path = os.path.join(save_dir, "always_right_100.csv")

    always_wrong.to_csv(always_wrong_path, index=False)
    mostly_right_90.to_csv(mostly_right_90_path, index=False)
    always_right_100.to_csv(always_right_100_path, index=False)

    # Print counts & diagnosis distribution
    print("\n=== Always Wrong (≤30%) ===")
    print(f"Count: {len(always_wrong)}")
    print(always_wrong['tumour_type'].value_counts(), end="\n\n")

    print("=== Mostly Right (>90%) ===")
    print(f"Count: {len(mostly_right_90)}")
    print(mostly_right_90['tumour_type'].value_counts(), end="\n\n")

    print("=== Always Right (100%) ===")
    print(f"Count: {len(always_right_100)}")
    print(always_right_100['tumour_type'].value_counts(), end="\n\n")

    print(f"Excel files saved to {save_dir}:")
    print(f"- Always Wrong: {always_wrong_path}")
    print(f"- Mostly Right (>90%): {mostly_right_90_path}")
    print(f"- Always Right (100%): {always_right_100_path}")

    return always_wrong, mostly_right_90, always_right_100


# =========================
# Secondary Matching Analysis
# =========================
# INSERT THIS FUNCTION after analyze_correctness_extremes() and before the
# Visualization functions section (around line 200 in the original file).
#
# Then in __main__, insert the call AFTER analyze_correctness_extremes():
#
#   secondary_results = analyze_secondary_matching(df, MODEL_COLS, save_dir=TABLE_DIR)
#
# =========================

def analyze_secondary_matching(df: pd.DataFrame, model_cols: list, save_dir="tables"):
    """
    Quantify how often concordance was achieved via the secondary MDT option
    (liberal matching rule) rather than the primary recommendation.

    For each concordant case (treatment_concordance == 1), checks whether
    the model's treatment output matches only the second element of
    anonymized_tumorboard_recommedation_treatment (i.e., primary match failed,
    secondary match succeeded).

    Also counts:
        - Total cases with two MDT options (list length > 1)
        - Cases where secondary matching was the only path to concordance
        - Breakdown by tumour_type

    Expects columns:
        - 'anonymized_tumorboard_recommedation_treatment': list of strings, e.g. ['Multistep', 'Multimodal']
        - f'{col}_treatment': model output treatment string
        - f'{col}_treatment_concordance': 1 if concordant, 0 if not
        - 'tumour_type': cancer type string

    Parameters:
        df        : main dataframe
        model_cols: list of model column name prefixes (MODEL_COLS)
        save_dir  : directory to save CSV outputs

    Returns:
        summary_df : per-model summary of secondary matching counts
        detail_df  : per-case detail of secondary matching flags
    """

    import ast
    import os
    import pandas as pd

    os.makedirs(save_dir, exist_ok=True)

    # ------------------------------------------------------------------
    # Step 1: Parse MDT treatment lists
    # ------------------------------------------------------------------
    def parse_list(x):
        if isinstance(x, list):
            return x
        if pd.isna(x) or x == "":
            return []
        try:
            parsed = ast.literal_eval(x)
            return parsed if isinstance(parsed, list) else [parsed]
        except Exception:
            return [str(x)]

    df["_mdt_treatment_list"] = df["anonymized_tumorboard_recommedation_treatment"].apply(parse_list)

    # ------------------------------------------------------------------
    # Step 2: Count cases with two MDT options
    # ------------------------------------------------------------------
    df["_mdt_has_two_options"] = df["_mdt_treatment_list"].apply(lambda x: len(x) > 1)
    n_two_options = df["_mdt_has_two_options"].sum()
    n_one_option  = (~df["_mdt_has_two_options"]).sum()

    print("\n=== MDT Treatment Options Distribution ===")
    print(f"  Cases with 1 MDT option : {n_one_option} ({n_one_option/len(df)*100:.1f}%)")
    print(f"  Cases with 2 MDT options: {n_two_options} ({n_two_options/len(df)*100:.1f}%)")
    print(f"  Total cases             : {len(df)}")

    # Breakdown of first and second elements where two options exist
    two_option_df = df[df["_mdt_has_two_options"]].copy()
    two_option_df["_mdt_first"]  = two_option_df["_mdt_treatment_list"].apply(lambda x: x[0] if len(x) > 0 else None)
    two_option_df["_mdt_second"] = two_option_df["_mdt_treatment_list"].apply(lambda x: x[1] if len(x) > 1 else None)

    print("\n=== First MDT option distribution (cases with 2 options) ===")
    print(two_option_df["_mdt_first"].value_counts().to_string())

    print("\n=== Second MDT option distribution (cases with 2 options) ===")
    print(two_option_df["_mdt_second"].value_counts().to_string())

    # Save distribution
    dist_df = pd.DataFrame({
        "first_option_counts":  two_option_df["_mdt_first"].value_counts(),
        "second_option_counts": two_option_df["_mdt_second"].value_counts()
    }).fillna(0).astype(int)
    dist_df.to_csv(os.path.join(save_dir, "mdt_two_option_distribution.csv"))
    print(f"\nTwo-option distribution saved.")

    # ------------------------------------------------------------------
    # Step 3: Per-model secondary matching detection
    # ------------------------------------------------------------------
    # For each concordant case, check if model output matches ONLY the
    # second MDT option (i.e., would NOT be concordant under strict
    # primary-only matching).

    secondary_flags = {}   # col -> boolean Series (True = secondary match only)

    for col in model_cols:
        treatment_col     = f"{col}_treatment"
        concordance_col   = f"{col}_treatment_concordance"

        if treatment_col not in df.columns or concordance_col not in df.columns:
            print(f"  WARNING: columns missing for {col}, skipping.")
            continue

        def is_secondary_only(row):
            """
            Returns True only if:
              - concordance == 1 (case is concordant)
              - MDT has 2 options
              - model output does NOT match the first MDT option
              - model output DOES match the second MDT option
            """
            if row[concordance_col] != 1:
                return False
            mdt_list = row["_mdt_treatment_list"]
            if len(mdt_list) < 2:
                return False
            model_val = str(row[treatment_col]).strip().lower()
            primary   = str(mdt_list[0]).strip().lower()
            secondary = str(mdt_list[1]).strip().lower()
            matches_primary   = (model_val == primary)
            matches_secondary = (model_val == secondary)
            return (not matches_primary) and matches_secondary

        secondary_flags[col] = df.apply(is_secondary_only, axis=1)

    # ------------------------------------------------------------------
    # Step 4: Summary table per model
    # ------------------------------------------------------------------
    rows = []
    for col in model_cols:
        if col not in secondary_flags:
            continue
        flag_series    = secondary_flags[col]
        concordance_col = f"{col}_treatment_concordance"

        n_concordant        = df[concordance_col].sum()
        n_secondary_only    = flag_series.sum()
        pct_of_concordant   = (n_secondary_only / n_concordant * 100) if n_concordant > 0 else 0
        pct_of_total        = (n_secondary_only / len(df) * 100)

        rows.append({
            "model":                    col,
            "n_concordant":             n_concordant,
            "n_secondary_match_only":   n_secondary_only,
            "pct_of_concordant":        round(pct_of_concordant, 1),
            "pct_of_total_100":         round(pct_of_total, 1),
        })

    summary_df = pd.DataFrame(rows)

    print("\n=== Secondary Matching Summary (per model) ===")
    print(summary_df.to_string(index=False))

    summary_df.to_csv(os.path.join(save_dir, "secondary_matching_summary.csv"), index=False)
    print(f"\nSecondary matching summary saved.")

    # ------------------------------------------------------------------
    # Step 5: Per-case detail dataframe
    # ------------------------------------------------------------------
    detail_df = df[["tumour_type", "_mdt_has_two_options", "_mdt_treatment_list"]].copy()
    for col in model_cols:
        if col in secondary_flags:
            detail_df[f"secondary_only_{col}"] = secondary_flags[col]

    # Count across models: how many models used secondary matching for this case
    sec_cols = [f"secondary_only_{col}" for col in model_cols if col in secondary_flags]
    detail_df["n_models_secondary"] = detail_df[sec_cols].sum(axis=1)

    detail_df.to_csv(os.path.join(save_dir, "secondary_matching_per_case.csv"), index=False)
    print(f"Per-case secondary matching detail saved.")

    # ------------------------------------------------------------------
    # Step 6: Subanalysis by tumour_type
    # ------------------------------------------------------------------
    print("\n=== Secondary Matching by Tumour Type ===")

    # Average secondary match rate across all models, per tumour type
    detail_df["any_secondary"] = detail_df[sec_cols].any(axis=1)

    by_type = detail_df.groupby("tumour_type").agg(
        n_cases          = ("any_secondary", "count"),
        n_with_two_opts  = ("_mdt_has_two_options", "sum"),
        n_any_secondary  = ("any_secondary", "sum"),
    ).reset_index()
    by_type["pct_secondary"] = (by_type["n_any_secondary"] / by_type["n_cases"] * 100).round(1)

    print(by_type.to_string(index=False))
    by_type.to_csv(os.path.join(save_dir, "secondary_matching_by_tumour_type.csv"), index=False)
    print(f"By-tumour-type breakdown saved.")

    # ------------------------------------------------------------------
    # Step 7: What are the most/least common second-option categories?
    # ------------------------------------------------------------------
    if len(two_option_df) > 0:
        print("\n=== Cases where secondary option was MOST used across models ===")
        top_secondary = (
            detail_df[detail_df["any_secondary"]]
            .merge(two_option_df[["_mdt_second", "tumour_type"]], left_index=True, right_index=True,
                   suffixes=("", "_two"))
            ["_mdt_second"]
            .value_counts()
        )
        print(top_secondary.to_string())

    return summary_df, detail_df


# =========================
# Visualization functions
# =========================
def _stem(col: str) -> str:
    """Framework name without the model suffix (e.g. 'rw-RAG w/ Selected Corpora_4o' -> 'rw-RAG w/ Selected Corpora')."""
    return col.split('_')[0]


def _ordered_stems(model_cols: list) -> list:
    """Framework names in the order of MODEL_COLS, without duplicates."""
    stems = []
    for col in model_cols:
        if _stem(col) not in stems:
            stems.append(_stem(col))
    return stems


def _bar_style(col: str):
    """Color and hatch pattern for a model column."""
    if '4o-mini' in col:
        return COLOR_4O_MINI, PATTERN_4O_MINI
    return COLOR_4O, PATTERN_4O


def _bar_label(col: str) -> str:
    """x-axis label for a model column, e.g. 'RAG w/ Full Corpora 4o-mini'."""
    return f"{_stem(col)} 4o-mini" if '4o-mini' in col else f"{_stem(col)} 4o"


def _draw_paired_bars(ax, percentages: dict, model_cols: list, group_gap: float, fontsize: int):
    """
    Draw bars grouped by framework (GPT-4o-mini and GPT-4o side by side) on `ax`.
    Returns the x positions and labels of the bars.
    """
    x_positions, x_labels = [], []
    offset = 0
    for stem in _ordered_stems(model_cols):
        group = [col for col in model_cols if _stem(col) == stem]
        for i, col in enumerate(group):
            color, pattern = _bar_style(col)
            pos = offset + i * BAR_WIDTH
            value = percentages[col]
            ax.bar(pos, value, color=color, hatch=pattern, width=BAR_WIDTH)
            ax.text(pos, value + 2, f'{value:.2f}%', ha='center', va='bottom', fontsize=fontsize)
            x_positions.append(pos)
            x_labels.append(_bar_label(col))
        offset += len(group) * BAR_WIDTH + group_gap
    return x_positions, x_labels


def create_bar_plot(percentages: dict, title: str, save_path: str = None, model_cols: list = MODEL_COLS):
    """Bar plot of agreement rates, GPT-4o-mini and GPT-4o paired per framework (manuscript Figure 1 style)."""
    fig, ax = plt.subplots(figsize=(12, 6))
    x_positions, x_labels = _draw_paired_bars(ax, percentages, model_cols, group_gap=0.1, fontsize=10)

    ax.set_xticks(x_positions)
    ax.set_xticklabels(x_labels, rotation=90)
    ax.set_xlabel('Frameworks')
    ax.set_ylabel('Agreement Rate (%)')
    ax.set_title(title)
    ax.set_ylim(0, 110)
    fig.tight_layout()

    if save_path:
        fig.savefig(save_path, dpi=300, bbox_inches='tight')
        print(f"Saved figure: {save_path}")
    _finish_figure(fig)


# =========================
# Sub-analysis by categorical column
# =========================
def sub_analysis_by_column(df: pd.DataFrame, column_name: str, model_cols: list, save_dir=None):
    """One bar plot of agreement rates per unique value of a categorical column."""
    for val in df[column_name].unique():
        sub_df = df[df[column_name] == val]
        percentages = calculate_correct_percentages(sub_df, model_cols)
        title = (f"Agreement Rate by {TITLE_COLUMN_RENAME.get(column_name, column_name)} = "
                 f"{VALUE_RENAME.get(val, val)} (N = {len(sub_df)})")
        save_path = os.path.join(save_dir, f"{title.replace('/', '-')}.png") if save_dir else None
        create_bar_plot(percentages, title, save_path, model_cols)


def sub_analysis_by_column_stacked(df: pd.DataFrame, column_name: str, model_cols: list, save_dir=None,
                                   chunk_size: int = 5):
    """
    Vertically stacked panels of agreement rates, one panel per value of `column_name`
    (Supplementary Figures 4, 5 and 7). At most `chunk_size` panels per figure; more values
    are split into Part 1, Part 2, ...
    """
    unique_values = df[column_name].dropna().unique()
    n_total = len(unique_values)
    num_chunks = (n_total + chunk_size - 1) // chunk_size
    column_title = TITLE_COLUMN_RENAME.get(column_name, column_name)

    for chunk_index in range(num_chunks):
        chunk_values = unique_values[chunk_index * chunk_size:(chunk_index + 1) * chunk_size]

        fig, axes = plt.subplots(len(chunk_values), 1, figsize=(14, 4 * len(chunk_values)),
                                 sharex=True, constrained_layout=True)
        if len(chunk_values) == 1:
            axes = [axes]

        if num_chunks > 1:
            plot_title = f"Agreement Rates Across Frameworks, Stratified by {column_title} (Part {chunk_index + 1})"
        else:
            plot_title = f"Agreement Rates Across Frameworks, Stratified by {column_title}"
        fig.suptitle(plot_title, fontsize=16)

        for idx, value in enumerate(chunk_values):
            sub_df = df[df[column_name] == value]
            percentages = calculate_correct_percentages(sub_df, model_cols)
            ax = axes[idx]
            x_positions, x_labels = _draw_paired_bars(ax, percentages, model_cols, group_gap=0.2, fontsize=9)

            ax.set_title(f"{VALUE_RENAME.get(value, value)} (N = {len(sub_df)})", fontsize=11)
            ax.set_ylim(0, 110)
            ax.set_ylabel('Agreement Rate (%)')

            if idx == len(chunk_values) - 1:
                ax.set_xticks(x_positions)
                ax.set_xticklabels(x_labels, rotation=90)
                ax.set_xlabel('Frameworks')
            else:
                ax.set_xticks([])

        if save_dir:
            suffix = f"_part{chunk_index + 1}" if num_chunks > 1 else ""
            save_path = os.path.join(save_dir, f"sub_analysis_{column_name}{suffix}.png")
            fig.savefig(save_path, dpi=300, bbox_inches='tight')
            print(f"Saved figure: {save_path}")
        _finish_figure(fig)


def sub_analysis_grouped_by_diagnosis(df: pd.DataFrame, diagnosis_col: str, presentation_col: str,
                                      model_cols: list, save_dir=None):
    """
    For each tumour type, two stacked panels (first presentation / follow-up) of agreement rates
    across frameworks (Supplementary Figure 6).
    """
    for diagnosis in df[diagnosis_col].unique():
        sub_df_diag = df[df[diagnosis_col] == diagnosis]
        presentations = sorted(sub_df_diag[presentation_col].unique())

        if len(presentations) != 2:
            print(f"Skipping {diagnosis} (needs 2 presentations)")
            continue

        fig, axes = plt.subplots(2, 1, figsize=(14, 8), sharex=True, constrained_layout=True)

        for i, pres in enumerate(presentations):
            sub_df = sub_df_diag[sub_df_diag[presentation_col] == pres]
            percentages = calculate_correct_percentages(sub_df, model_cols)
            ax = axes[i]
            x_positions, x_labels = _draw_paired_bars(ax, percentages, model_cols, group_gap=0.2, fontsize=9)

            ax.set_title(f"{VALUE_RENAME.get(pres, pres)} (N = {len(sub_df)})", fontsize=13)
            ax.set_ylim(0, 110)
            ax.set_ylabel("Agreement Rate (%)")

        axes[1].set_xticks(x_positions)
        axes[1].set_xticklabels(x_labels, rotation=90)
        axes[1].set_xlabel('Frameworks')

        fig.suptitle(f"Agreement Rates for {VALUE_RENAME.get(diagnosis, diagnosis)} by Consultation Type",
                     fontsize=16)

        if save_dir:
            save_path = os.path.join(save_dir, f"agreement_by_{diagnosis_col}_{str(diagnosis).replace('/', '-')}.png")
            fig.savefig(save_path, dpi=300, bbox_inches='tight')
            print(f"Saved figure: {save_path}")
        _finish_figure(fig)


# =========================
# Jaccard Similarity Analysis
# =========================
def analyze_jaccard_similarity(df: pd.DataFrame, save_dir="tables"):
    """
    Compute Jaccard similarities between retrieval strategies.

    1. Converts the index columns (sets of integers) to Python sets.
    2. Computes pairwise Jaccard similarity per case.
    3. Computes average Jaccard similarity matrix.
    4. Saves per-case similarities and average matrix as CSVs.
    5. Plots heatmaps (optional).

    Expects columns:
        'Chunk Indices_RAG Full Corpora',
        'Chunk Indices_RAG Selected Corpora',
        'Chunk Indices_tr_RAG Full Corpora',
        'Chunk Indices_tr_RAG Selected Corpora'
        'Chunk Indices_rw_RAG Full Corpora',
        'Chunk Indices_rw_RAG Selected Corpora'
    """

    os.makedirs(save_dir, exist_ok=True)

    # Columns containing sets of indices
    index_cols = [
        'Chunk Indices_RAG Full Corpora',
        'Chunk Indices_RAG Selected Corpora',
        'Chunk Indices_tr_RAG Full Corpora',
        'Chunk Indices_tr_RAG Selected Corpora',
        'Chunk Indices_rw_RAG Full Corpora',
        'Chunk Indices_rw_RAG Selected Corpora'
    ]

    # Convert string to set of ints if not already set
    def to_set(s):
        if isinstance(s, set):
            return s
        if pd.isna(s) or s == "":
            return set()
        return set(map(int, s.split(',')))

    for col in index_cols:
        df[col] = df[col].apply(to_set)

    # Define Jaccard similarity
    def jaccard(a, b):
        return len(a & b) / len(a | b) if len(a | b) > 0 else 0

    # Compute pairwise Jaccard per case
    jaccard_cols = {
        # RAG baseline vs everything
        'Jaccard_RAG_Full_vs_Selected': ('Chunk Indices_RAG Full Corpora', 'Chunk Indices_RAG Selected Corpora'),
        'Jaccard_RAG_Full_vs_tr_Full': ('Chunk Indices_RAG Full Corpora', 'Chunk Indices_tr_RAG Full Corpora'),
        'Jaccard_RAG_Full_vs_tr_Selected': ('Chunk Indices_RAG Full Corpora', 'Chunk Indices_tr_RAG Selected Corpora'),
        'Jaccard_RAG_Full_vs_rw_Full': ('Chunk Indices_RAG Full Corpora', 'Chunk Indices_rw_RAG Full Corpora'),
        'Jaccard_RAG_Full_vs_rw_Selected': ('Chunk Indices_RAG Full Corpora', 'Chunk Indices_rw_RAG Selected Corpora'),

        # RAG Selected vs translated and rewritten
        'Jaccard_RAG_Selected_vs_tr_Full': ('Chunk Indices_RAG Selected Corpora', 'Chunk Indices_tr_RAG Full Corpora'),
        'Jaccard_RAG_Selected_vs_tr_Selected': ('Chunk Indices_RAG Selected Corpora',
                                                'Chunk Indices_tr_RAG Selected Corpora'),
        'Jaccard_RAG_Selected_vs_rw_Full': ('Chunk Indices_RAG Selected Corpora', 'Chunk Indices_rw_RAG Full Corpora'),
        'Jaccard_RAG_Selected_vs_rw_Selected': ('Chunk Indices_RAG Selected Corpora',
                                                'Chunk Indices_rw_RAG Selected Corpora'),

        # Translated Full vs translated selected and rewritten
        'Jaccard_tr_Full_vs_tr_Selected': ('Chunk Indices_tr_RAG Full Corpora',
                                           'Chunk Indices_tr_RAG Selected Corpora'),
        'Jaccard_tr_Full_vs_rw_Full': ('Chunk Indices_tr_RAG Full Corpora', 'Chunk Indices_rw_RAG Full Corpora'),
        'Jaccard_tr_Full_vs_rw_Selected': ('Chunk Indices_tr_RAG Full Corpora',
                                           'Chunk Indices_rw_RAG Selected Corpora'),

        # Translated Selected vs rewritten
        'Jaccard_tr_Selected_vs_rw_Full': ('Chunk Indices_tr_RAG Selected Corpora',
                                           'Chunk Indices_rw_RAG Full Corpora'),
        'Jaccard_tr_Selected_vs_rw_Selected': ('Chunk Indices_tr_RAG Selected Corpora',
                                               'Chunk Indices_rw_RAG Selected Corpora'),

        # Rewritten Full vs Rewritten Selected
        'Jaccard_rw_Full_vs_rw_Selected': ('Chunk Indices_rw_RAG Full Corpora',
                                           'Chunk Indices_rw_RAG Selected Corpora'),
    }

    for jcol, (col1, col2) in jaccard_cols.items():
        df[jcol] = df.apply(lambda row: jaccard(row[col1], row[col2]), axis=1)

    # Save per-case similarities
    per_case_csv = os.path.join(save_dir, "jaccard_similarity_per_case.csv")
    df[list(jaccard_cols.keys())].to_csv(per_case_csv, index=False)
    print(f"Per-case Jaccard similarities saved to {per_case_csv}")

    # Compute average pairwise Jaccard similarities (4x4 matrix)
    methods = {name: df[col] for name, col in zip(
        ['RAG_Full', 'RAG_Selected', 'tr_RAG_Full', 'tr_RAG_Selected', 'rw_RAG_Full', 'rw_RAG_Selected'],
        index_cols
    )}

    similarity_matrix = pd.DataFrame(index=methods.keys(), columns=methods.keys(), dtype=float)

    for name1 in methods:
        for name2 in methods:
            sims = [jaccard(a, b) for a, b in zip(methods[name1], methods[name2])]
            similarity_matrix.loc[name1, name2] = sum(sims) / len(sims)

    # Save average matrix
    matrix_csv = os.path.join(save_dir, "jaccard_similarity_matrix.csv")
    similarity_matrix.to_csv(matrix_csv)
    print(f"Average Jaccard similarity matrix saved to {matrix_csv}")

    plt.figure(figsize=(8, 6))
    sns.heatmap(similarity_matrix, annot=True, cmap='YlGnBu', vmin=0, vmax=1, fmt=".2f")
    plt.title("Average Jaccard Similarity Between Retrieval Strategies")
    plt.tight_layout()
    heatmap_path = os.path.join(IMG_DIR, "jaccard_similarity_matrix_heatmap.png")
    plt.savefig(heatmap_path, dpi=300, bbox_inches='tight')
    _finish_figure()
    print(f"Heatmap saved to {heatmap_path}")

    return df, similarity_matrix


# =========================
# Charts Retrieved Analysis
# =========================
def analyze_charts_retrieved(df: pd.DataFrame, save_dir="tables"):
    """
    Analyze how many charts were retrieved by different RAG strategies.

    Columns expected:
        - 'Charts N_RAG Full Corpora'
        - 'Charts N_RAG Selected Corpora'
        - 'Charts N_tr_RAG Full Corpora'
        - 'Charts N_tr_RAG Selected Corpora'
        - 'Charts N_rw_RAG Full Corpora'
        - 'Charts N_rw_RAG Selected Corpora'

    Returns:
        overall_mean, mean_by_diagnosis, mean_by_presentation, mean_by_treatment
    """

    os.makedirs(save_dir, exist_ok=True)

    columns_to_analyze = [
        'Charts N_RAG Full Corpora',
        'Charts N_RAG Selected Corpora',
        'Charts N_tr_RAG Full Corpora',
        'Charts N_tr_RAG Selected Corpora',
        'Charts N_rw_RAG Full Corpora',
        'Charts N_rw_RAG Selected Corpora',
    ]

    # Convert treatment column lists to strings to allow groupby
    df['treatment_str'] = df['anonymized_tumorboard_recommedation_treatment'].apply(lambda x: str(x))

    # Overall mean
    overall_mean = df[columns_to_analyze].mean()
    print("=== Overall Mean ===")
    print(overall_mean)

    # Mean by diagnosis
    mean_by_diagnosis = df.groupby('tumour_type')[columns_to_analyze].mean().reset_index()
    print("\n=== Mean by Diagnosis ===")
    print(mean_by_diagnosis)

    # Mean by presentation
    mean_by_presentation = df.groupby('presentation')[columns_to_analyze].mean().reset_index()
    print("\n=== Mean by Presentation ===")
    print(mean_by_presentation)

    # Save CSVs
    overall_mean.to_csv(os.path.join(save_dir, "charts_overall_mean.csv"))
    mean_by_diagnosis.to_csv(os.path.join(save_dir, "charts_mean_by_diagnosis.csv"), index=False)
    mean_by_presentation.to_csv(os.path.join(save_dir, "charts_mean_by_presentation.csv"), index=False)
    print(f"\nCharts retrieved analysis saved to folder: {save_dir}")

    return overall_mean, mean_by_diagnosis, mean_by_presentation



# =========================
# Main execution
# =========================

# =========================
# Distinct treatment suggestions per case
# =========================
def analyze_distinct_suggestions(df: pd.DataFrame, model_cols: list, save_dir="tables"):
    """
    Inter-framework variability: number of distinct treatment categories suggested per case
    across all model configurations, averaged by primary MDT recommendation
    (Supplementary Note 2, Recommendation Type Performance).
    """
    treatment_cols = [f"{c}_treatment" for c in model_cols]
    distinct = df[treatment_cols].apply(lambda row: len(set(row.dropna())), axis=1)
    summary = (pd.DataFrame({"mdt_primary_treatment": df["mdt_primary_treatment"].map(lambda v: VALUE_RENAME.get(v, v)),
                             "n_distinct": distinct})
               .groupby("mdt_primary_treatment")["n_distinct"]
               .agg(n_cases="size", mean_distinct_suggestions="mean")
               .round(2)
               .sort_values("mean_distinct_suggestions"))
    os.makedirs(save_dir, exist_ok=True)
    save_path = os.path.join(save_dir, "distinct_suggestions_by_recommendation.csv")
    summary.to_csv(save_path)
    print("\n=== Distinct treatment suggestions per case, by primary MDT recommendation ===")
    print(summary.to_string())
    print(f"Saved to {save_path}")
    return summary


if __name__ == "__main__":
    df = load_data(DATA_PATH)


    # Overall percentages
    percentages = calculate_correct_percentages(df, MODEL_COLS)
    print("Overall agreement percentages:")
    for k, v in percentages.items():
        print(f"{k}: {v:.2f}%")

    # Overall bar plot (manuscript Figure 1)
    create_bar_plot(percentages, "Overall Agreement Rates Across Frameworks", os.path.join(IMG_DIR, "overall_agreement.png"))

    # Overall agreement with 95% CI
    overall_ci = compute_overall_agreement_with_CI(df, MODEL_COLS, alpha=0.05, save_dir=TABLE_DIR)

    # Sub-analysis with 95% CI per tumor type
    ci_results_tumor = sub_analysis_with_CI(
        df,
        category_col="tumour_type",
        model_cols=MODEL_COLS,
        rename_dict=VALUE_RENAME,
        alpha=0.05,
        save_dir=TABLE_DIR
    )

    # Sub-analysis with 95% CI per presentation
    ci_results_presentation = sub_analysis_with_CI(
        df,
        category_col="presentation",
        model_cols=MODEL_COLS,
        rename_dict=VALUE_RENAME,
        alpha=0.05,
        save_dir=TABLE_DIR
    )

    # Cochran Q + pairwise McNemar
    print("\n=== Cochran's Q Test ===")
    res_q = run_cochran_q(df, MODEL_COLS)
    print(res_q)

    print("\n=== Pairwise McNemar Tests ===")
    for col1, col2 in itertools.combinations(MODEL_COLS, 2):
        res_m = run_mcnemar(df, col1, col2)
        print(f"{col1} vs {col2}: χ²={res_m['statistic']:.2f}, p={res_m['pvalue']:.4f}, reject={res_m['reject']}")

    # Prespecified primary comparisons (Supplementary Table 9)
    primary_table = save_primary_contingency_tables(df, save_dir=TABLE_DIR)

    # McNemar power matrix
    power_matrix = compute_and_plot_power_matrix(df, MODEL_COLS, VALUE_RENAME, alpha=0.05, figsize=(12, 12), save_dir=IMG_DIR)

    # Extreme correctness analysis
    always_wrong, mostly_right_90, always_right_100 = analyze_correctness_extremes(df, MODEL_COLS, save_dir=TABLE_DIR)

    # Secondary matching analysis
    secondary_results = analyze_secondary_matching(df, MODEL_COLS, save_dir=TABLE_DIR)

    # Concordance with 95% CI per primary MDT recommendation (Supplementary Note 2, Figure 7)
    ci_results_recommendation = sub_analysis_with_CI(
        df,
        category_col="mdt_primary_treatment",
        model_cols=MODEL_COLS,
        rename_dict=VALUE_RENAME,
        alpha=0.05,
        save_dir=TABLE_DIR
    )

    # Distinct treatment suggestions per case (Supplementary Note 2)
    distinct_summary = analyze_distinct_suggestions(df, MODEL_COLS, save_dir=TABLE_DIR)

    # Sub-analyses: one figure per category
    sub_analysis_by_column(df, "tumour_type", MODEL_COLS, save_dir=IMG_DIR)
    sub_analysis_by_column(df, "presentation", MODEL_COLS, save_dir=IMG_DIR)
    sub_analysis_by_column(df, "mdt_primary_treatment", MODEL_COLS, save_dir=IMG_DIR)

    # Sub-analyses: stacked panels (Supplementary Figures 4, 5 and 7)
    sub_analysis_by_column_stacked(df, "tumour_type", MODEL_COLS, save_dir=IMG_DIR)
    sub_analysis_by_column_stacked(df, "presentation", MODEL_COLS, save_dir=IMG_DIR)
    sub_analysis_by_column_stacked(df, "mdt_primary_treatment", MODEL_COLS, save_dir=IMG_DIR)

    # Sub-analysis by tumour type and consultation type (Supplementary Figure 6)
    sub_analysis_grouped_by_diagnosis(df, "tumour_type", "presentation", MODEL_COLS, save_dir=IMG_DIR)

    # Save overall percentages as CSV
    pd.DataFrame.from_dict(percentages, orient='index', columns=['Agreement_Percentage']).to_csv(os.path.join(TABLE_DIR, "overall_percentages.csv"))
    print(f"Saved overall percentages table to {TABLE_DIR}/overall_percentages.csv")

    # Jaccard similarity analysis
    df, jaccard_matrix = analyze_jaccard_similarity(df, save_dir=TABLE_DIR)

    # Charts retrieved analysis
    charts_overall, charts_by_diag, charts_by_ev_wv = analyze_charts_retrieved(df, save_dir=TABLE_DIR)