import os, glob, re, time, io
from collections import defaultdict

import numpy as np
import pandas as pd
from datetime import datetime, date, time as dtime
from openpyxl.utils.datetime import to_excel
from sqlalchemy import create_engine
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.model_selection import GroupShuffleSplit
from fastapi import Depends, FastAPI, BackgroundTasks, Header, HTTPException
from fastapi.responses import FileResponse, JSONResponse

import analytics_provenance
import analytics_transfer

from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from sklearn.metrics import roc_auc_score, average_precision_score, precision_recall_curve, f1_score

from sklearn.linear_model import LogisticRegression, SGDClassifier
from sklearn.naive_bayes import GaussianNB
from sklearn.discriminant_analysis import LinearDiscriminantAnalysis, QuadraticDiscriminantAnalysis
from sklearn.neighbors import KNeighborsClassifier
from sklearn.tree import DecisionTreeClassifier
from sklearn.svm import SVC

from collections import Counter
import time

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from sklearn.metrics import (
    roc_curve, precision_recall_curve, auc,
    average_precision_score, roc_auc_score
)
from sklearn.calibration import calibration_curve
from fastapi.middleware.cors import CORSMiddleware


from sklearn.ensemble import (
    RandomForestClassifier,
    ExtraTreesClassifier,
    BaggingClassifier,
    AdaBoostClassifier,
    GradientBoostingClassifier,
    HistGradientBoostingClassifier
)
from sklearn.neural_network import MLPClassifier

def get_pg_connection_string():
    host = os.getenv("POSTGRES_HOST", "localhost")
    port = os.getenv("POSTGRES_PORT", "5432")
    db   = os.getenv("POSTGRES_DB", "telegram")
    user = os.getenv("POSTGRES_USER", "postgres")
    pwd  = os.getenv("POSTGRES_PASSWORD", "1234qwerty")
    return f"postgresql+psycopg2://{user}:{pwd}@{host}:{port}/{db}"

def load_data_from_pg(table="Comments"):
    conn_str = get_pg_connection_string()
    engine = create_engine(conn_str)
    df = pd.read_sql(f'SELECT * FROM "{table}"', con=engine)
    return df

# -----------------------------
# FastAPI init
# -----------------------------
app = FastAPI()
# Z1-OFFLINE-FIRST / CORS: server-to-server analytics API, never called
# from a browser - see TelegramParser.ChannelAudience/app.py's identical
# comment. allow_origins=["*"] + allow_credentials=True was also invalid
# per the CORS spec.
_cors_origins = [o.strip() for o in os.getenv("ANALYTICS_CORS_ORIGINS", "").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=bool(_cors_origins),
    allow_methods=["*"],
    allow_headers=["*"],
)
# Z1-SECRETS: read from the environment (see ../.env.example /
# docker-compose.yml), not hardcoded. Shared with ChannelAudience's own
# API_TOKEN - see that file's comment and docs/security_policy.md.
API_TOKEN = os.environ["ANALYTICS_API_TOKEN"]
OUTPUT_DIR = "output"
DENSE_MARK = "dense"
CFG = {
    "MAX_WINDOW_SEC": 300,          # 5 minutes window for dyads
    "MAX_PAIRS_PER_COMMENT": 15,    # cap to avoid O(n^2)
    "BURST_WINDOW_SEC": 60,         # burst features (previous 60 sec)
    "SIM_THR_EDGE": 0.90,           # near-duplicate threshold for "edges"
    "MIN_UNIQUE_SENDERS_CLUSTER": 3,# for weak labels from clusters
    "MIN_CLUSTER_SIZE": 3,          # cluster size threshold
    "TEST_SIZE": 0.20,
    "RANDOM_STATE": 42,
    "BATCH_LATENCY_SIZE": 1000,     # for p95 inference latency benchmark
}

def read_csv_robust(path: str, nrows: int | None = None) -> pd.DataFrame:
    encodings = ["utf-8", "utf-8-sig", "cp1251", "windows-1251", "latin-1"]
    seps = [",", ";", "\t"]
    last_err = None

    # Z1-OFFLINE-DMZ: a transfer file written by
    # TelegramParser.ServerPy/analytics_transfer.py (management-app) is
    # encrypted at rest (see that module's docstring and
    # docs/security_policy.md's "Offline-first / DMZ separation"). Decrypt
    # it once up front and read from the plaintext bytes in memory instead
    # of the path directly - any other input_path (a plain CSV, as before
    # this feature existed) is read exactly as before, unaffected.
    if analytics_transfer.is_encrypted_transfer_file(path):
        plaintext = analytics_transfer.read_snapshot_bytes(path)
    else:
        plaintext = None

    def _source():
        return io.BytesIO(plaintext) if plaintext is not None else path

    for enc in encodings:
        for sep in seps:
            try:
                df = pd.read_csv(
                    _source(),
                    encoding=enc,
                    sep=sep,
                    engine="python",
                    on_bad_lines="skip",
                    encoding_errors="strict",
                    nrows=nrows,
                )
                if df.shape[1] >= 4:
                    return df
            except Exception as e:
                last_err = e

    for enc in encodings:
        for sep in seps:
            try:
                df = pd.read_csv(
                    _source(),
                    encoding=enc,
                    sep=sep,
                    engine="python",
                    on_bad_lines="skip",
                    encoding_errors="replace",
                    nrows=nrows,
                )
                if df.shape[1] >= 4:
                    print(f"[WARN] Loaded with encoding_errors='replace' (enc={enc}, sep={repr(sep)})")
                    return df
            except Exception as e:
                last_err = e

    raise RuntimeError(f"Could not read CSV robustly. Last error: {last_err}")


def pr_recall_lift_at_k(y_true, scores, k_list):
    """
    Returns dataframe with Precision@K, Recall@K, Lift@K.
    Lift@K = Precision@K / base_rate.
    """
    base_rate = float(np.mean(y_true)) if len(y_true) else np.nan
    out = []
    order = np.argsort(-scores)
    y_sorted = y_true[order]
    cum_tp = np.cumsum(y_sorted)

    total_pos = max(1, int(y_true.sum()))
    for k in k_list:
        k = min(int(k), len(y_sorted))
        if k <= 0:
            out.append((k, np.nan, np.nan, np.nan))
            continue
        tp = int(cum_tp[k - 1])
        prec = tp / k
        rec = tp / total_pos
        lift = prec / max(base_rate, 1e-12) if not np.isnan(base_rate) else np.nan
        out.append((k, prec, rec, lift))
    return pd.DataFrame(out, columns=["K", "Precision@K", "Recall@K", "Lift@K"]), base_rate


def compute_prev_window_stats(df, window_sec=60):
    prev_cnt = np.zeros(len(df), dtype=np.int16)
    prev_unique = np.zeros(len(df), dtype=np.int16)

    # iterate per (channel, post)
    for (_, _), idx in df.groupby(["ChannelUserName", "PostId"]).indices.items():
        idx = np.array(idx, dtype=np.int32)
        times = df.loc[idx, "dt"].values.astype("datetime64[ns]")
        senders = df.loc[idx, "SenderId"].values

        left = 0
        freq = defaultdict(int)

        for pos in range(len(idx)):
            t = times[pos]
            while left < pos and (t - times[left]) / np.timedelta64(1, "s") > window_sec:
                sid = senders[left]
                freq[sid] -= 1
                if freq[sid] <= 0:
                    del freq[sid]
                left += 1

            prev_cnt[idx[pos]] = pos - left
            prev_unique[idx[pos]] = len(freq)

            # add current for next iterations
            freq[senders[pos]] += 1

    return prev_cnt, prev_unique

def build_dyads(df, max_window_sec=300, max_pairs_per_comment=15):
    i_list, j_list = [], []

    for (_, _), idx in df.groupby(["ChannelUserName", "PostId"]).indices.items():
        idx = np.array(idx, dtype=np.int32)
        times = df.loc[idx, "dt"].values.astype("datetime64[ns]")

        n = len(idx)
        for a in range(n):
            t0 = times[a]
            count = 0
            b = a + 1
            while b < n:
                dt_sec = (times[b] - t0) / np.timedelta64(1, "s")
                if dt_sec > max_window_sec:
                    break
                i_list.append(idx[a])
                j_list.append(idx[b])
                count += 1
                if count >= max_pairs_per_comment:
                    break
                b += 1

    return np.array(i_list, dtype=np.int32), np.array(j_list, dtype=np.int32)

def normalize_raw(s: str) -> str:
    if not isinstance(s, str):
        return ""
    s = s.lower()
    s = re.sub(r"http\S+|www\.\S+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def pairwise_cosine_sparse(X, i_idx, j_idx, batch_size=8000):
    sims = np.zeros(len(i_idx), dtype=np.float32)
    for start in range(0, len(i_idx), batch_size):
        end = min(start + batch_size, len(i_idx))
        Xi = X[i_idx[start:end]]
        Xj = X[j_idx[start:end]]
        sims[start:end] = np.asarray(Xi.multiply(Xj).sum(axis=1)).ravel().astype(np.float32)
    return sims

def upper_ratio(s: str) -> float:
    letters = [ch for ch in s if ch.isalpha()]
    if not letters:
        return 0.0
    upp = sum(1 for ch in letters if ch.isupper())
    return upp / len(letters)

def group_split_with_both_classes(X, y, groups, test_size=0.2, seed=42, max_tries=80):
    last = None
    for k in range(max_tries):
        gss = GroupShuffleSplit(n_splits=1, test_size=test_size, random_state=seed + k)
        tr_idx, te_idx = next(gss.split(X, y, groups=groups))
        y_tr, y_te = y[tr_idx], y[te_idx]
        if (len(np.unique(y_tr)) == 2) and (len(np.unique(y_te)) == 2):
            return tr_idx, te_idx
        last = (tr_idx, te_idx, int(y_tr.sum()), len(y_tr), int(y_te.sum()), len(y_te))

    tr_idx, te_idx, pos_tr, n_tr, pos_te, n_te = last
    print(f"[WARN] Could not find a split with both classes after {max_tries} tries.")
    print(f"       Train positives: {pos_tr}/{n_tr}, Test positives: {pos_te}/{n_te}")
    return tr_idx, te_idx


def safe_auc(y_true, y_score):
    return roc_auc_score(y_true, y_score) if len(np.unique(y_true)) == 2 else np.nan

def safe_ap(y_true, y_score):
    return average_precision_score(y_true, y_score) if y_true.sum() > 0 else np.nan

def precision_recall_at_k(y_true, scores, k):
    k = min(int(k), len(scores))
    if k <= 0:
        return np.nan, np.nan
    idx = np.argsort(-scores)[:k]
    yk = y_true[idx]
    p = float(yk.mean())
    r = float(yk.sum() / max(1, y_true.sum())) if y_true.sum() > 0 else np.nan
    return p, r

def best_f1_threshold(y_true, scores):
    if y_true.sum() == 0 or len(np.unique(y_true)) < 2:
        return np.nan, np.nan, np.nan, np.nan
    prec, rec, thr = precision_recall_curve(y_true, scores)
    f1s = 2 * (prec[:-1] * rec[:-1]) / (prec[:-1] + rec[:-1] + 1e-12)
    i = int(np.nanargmax(f1s))
    return float(thr[i]), float(f1s[i]), float(prec[i]), float(rec[i])

def fit_predict_proba(model, Xtr, ytr, Xte):
    # dense-mark models (GaussianNB/LDA/QDA)
    if isinstance(model, tuple) and model[0] == DENSE_MARK:
        mdl = model[1]
        mdl.fit(Xtr.to_numpy(), ytr)
        proba = mdl.predict_proba(Xte.to_numpy())[:, 1].astype(np.float32)
        return mdl, proba

    # CatBoost: краще numpy (прибирає попередження)
    if "CatBoostClassifier" in str(type(model)):
        model.fit(Xtr.to_numpy(), ytr)
        proba = model.predict_proba(Xte.to_numpy())[:, 1].astype(np.float32)
        return model, proba

    # standard
    model.fit(Xtr, ytr)
    proba = model.predict_proba(Xte)[:, 1].astype(np.float32)
    return model, proba

def safe_auc(y_true, y_score):
    if len(np.unique(y_true)) < 2:
        return np.nan
    return roc_auc_score(y_true, y_score)

def precision_recall_at_k(y_true, scores, k):
    k = min(int(k), len(scores))
    if k <= 0:
        return np.nan, np.nan
    idx = np.argsort(-scores)[:k]
    yk = y_true[idx]
    p_at_k = float(yk.mean())
    r_at_k = float(yk.sum() / max(1, y_true.sum())) if y_true.sum() > 0 else np.nan
    return p_at_k, r_at_k

def benchmark_latency_p95(model, X_test, batch_size=1000, repeats=30):
    times_ms = []
    n = len(X_test)
    if n == 0:
        return np.nan
    rng = np.random.default_rng(123)
    for _ in range(repeats):
        start = int(rng.integers(0, max(1, n - batch_size)))
        xb = X_test.iloc[start:start + batch_size]

        t0 = time.perf_counter()
        if hasattr(model, "predict_proba"):
            _ = model.predict_proba(xb)
        else:
            # should not happen here
            _ = model.predict(xb)
        t1 = time.perf_counter()
        times_ms.append((t1 - t0) * 1000.0)

    return float(np.percentile(times_ms, 95))


def _safe_roc(y_true, y_score):
    if len(np.unique(y_true)) < 2:
        return None
    fpr, tpr, thr = roc_curve(y_true, y_score)
    return fpr, tpr, thr


def _safe_pr(y_true, y_score):
    if y_true.sum() == 0:
        return None
    prec, rec, thr = precision_recall_curve(y_true, y_score)
    return prec, rec, thr


def _safe_auc(y_true, y_score):
    return roc_auc_score(y_true, y_score) if len(np.unique(y_true)) == 2 else np.nan


def _safe_ap(y_true, y_score):
    return average_precision_score(y_true, y_score) if y_true.sum() > 0 else np.nan

def gains_at_k(y_true, scores, ks):
    order = np.argsort(-scores)
    y_sorted = y_true[order]
    cum_tp = np.cumsum(y_sorted)
    total_pos = max(1, int(y_true.sum()))
    out = []
    for k in ks:
        k = min(int(k), len(y_sorted))
        tp = int(cum_tp[k - 1]) if k > 0 else 0
        recall_k = tp / total_pos
        prec_k = tp / max(1, k)
        out.append((k, prec_k, recall_k))
    return pd.DataFrame(out, columns=["K", "Precision@K", "Recall@K"])

def hist_by_class(y_true, score, title, out_dir, bins=40):
    plt.figure()
    s0 = score[y_true == 0]
    s1 = score[y_true == 1]
    plt.hist(s0, bins=bins, alpha=0.7, label=f"y=0 (n={len(s0)})")
    plt.hist(s1, bins=bins, alpha=0.7, label=f"y=1 (n={len(s1)})")
    plt.xlabel("Score")
    plt.ylabel("Count")
    plt.title(title)
    plt.legend()
    plt.savefig(os.path.join(out_dir, "roc_curve.png"))
    plt.close()


def latency_p95_for_batch(model, Xsrc, batch_size, repeats=20, seed=123):
    n = len(Xsrc)
    if n == 0:
        return np.nan

    rng = np.random.default_rng(seed)
    times_ms = []

    for _ in range(repeats):
        start = int(rng.integers(0, max(1, n - batch_size)))
        xb = Xsrc.iloc[start:start + batch_size]

        t0 = time.perf_counter()
        _ = model.predict_proba(xb)
        t1 = time.perf_counter()
        times_ms.append((t1 - t0) * 1000.0)

    return float(np.percentile(times_ms, 95))

def latency_p95_for_batch(model, Xsrc, batch_size, repeats=20, seed=123):
    n = len(Xsrc)
    if n == 0:
        return np.nan

    rng = np.random.default_rng(seed)
    times_ms = []

    for _ in range(repeats):
        start = int(rng.integers(0, max(1, n - batch_size)))
        xb = Xsrc.iloc[start:start + batch_size]

        t0 = time.perf_counter()
        _ = model.predict_proba(xb)
        t1 = time.perf_counter()
        times_ms.append((t1 - t0) * 1000.0)

    return float(np.percentile(times_ms, 95))

# -----------------------------
# Main analysis pipeline
# -----------------------------
def run_analysis(input_path: str, out_dir: str):
    try:
        os.makedirs(out_dir, exist_ok=True)

        # Stage 1: Load data
        if input_path and os.path.exists(input_path):
            df = read_csv_robust(input_path)
            # Z1-OFFLINE-DMZ: distinguish a decrypted transfer file (the
            # no-network-to-collection-tier path) from a plain manually
            # supplied CSV, for the provenance manifest below.
            data_source_mode = "transfer" if analytics_transfer.is_encrypted_transfer_file(input_path) else "csv"
        else:
            # Інакше читаємо напряму з Postgres
            df = load_data_from_pg("Comments")
            data_source_mode = "postgres"

        df.to_csv(os.path.join(out_dir, "raw_loaded.csv"), index=False)

        expected_cols = {"ChannelUserName", "PostId", "CommentId", "CommentDate", "CommentText", "SenderId"}
        missing = expected_cols - set(df.columns)
        if missing:
            raise ValueError(f"Missing columns in CSV: {missing}")

        def clean_text(s: str) -> str:
            if not isinstance(s, str):
                return ""
            s = s.lower()
            s = re.sub(r"http\S+|www\.\S+", " ", s)  # remove urls
            s = re.sub(r"\s+", " ", s).strip()  # normalize spaces
            # keep unicode word chars + basic punctuation
            s = re.sub(r"[^\w\s\.\,\!\?\:\;\-\–\—\(\)\"\'\#\@\%]", " ", s, flags=re.UNICODE)
            s = re.sub(r"\s+", " ", s).strip()
            return s

        df["dt"] = pd.to_datetime(df["CommentDate"], utc=True, errors="coerce")
        df = df.dropna(subset=["dt"]).copy()

        df["text"] = df["CommentText"].fillna("").map(clean_text)
        df["text_len"] = df["text"].str.len().astype(np.int32)

        df["thread_id"] = df["ChannelUserName"].astype(str) + "_" + df["PostId"].astype(str)
        df = df.sort_values(["ChannelUserName", "PostId", "dt", "CommentId"]).reset_index(drop=True)

        # -----------------------------
        # Stage A: Rules baseline
        # -----------------------------
        BASE_DIR = os.path.dirname(os.path.abspath(__file__))
        RULES_PATH = os.getenv("RULES_PATH", os.path.join(BASE_DIR, "rules.xlsx"))

        df["prev60_cnt"], df["prev60_unique"] = compute_prev_window_stats(df, window_sec=CFG["BURST_WINDOW_SEC"])
        df["prev300_cnt"], df["prev300_unique"] = compute_prev_window_stats(df, window_sec=300)

        i_idx, j_idx = build_dyads(df, max_window_sec=CFG["MAX_WINDOW_SEC"],
                                   max_pairs_per_comment=CFG["MAX_PAIRS_PER_COMMENT"])

        # -----------------------------
        # 4) Text vectors + pairwise similarities (improved)
        # -----------------------------
        df["text_raw"] = df["CommentText"].fillna("").map(normalize_raw)

        # UA+RU stopwords (НЕ додаємо "да/ок" у стоп-слова, бо це важливі реакції)
        STOP_UA = {"і", "й", "та", "але", "або", "що", "як", "де", "коли", "бо", "то", "це", "ця", "цей", "ці",
                   "у", "в", "на", "до", "з", "із", "зі", "за", "для", "про", "при", "під", "над", "між", "без",
                   "не", "ні", "ще", "вже", "лише", "тільки", "теж", "же",
                   "я", "ти", "він", "вона", "воно", "ми", "ви", "вони", "мене", "тебе", "його", "її", "нас", "вас",
                   "їм"}
        STOP_RU = {"и", "а", "но", "или", "что", "как", "где", "когда", "то", "это", "эта", "этот", "эти",
                   "в", "на", "до", "из", "за", "для", "про", "при", "под", "над", "между", "без",
                   "не", "ни", "еще", "уже", "только", "тоже", "же",
                   "я", "ты", "он", "она", "оно", "мы", "вы", "они", "меня", "тебя", "его", "ее", "нас", "вас", "их"}
        STOPWORDS = sorted(STOP_UA | STOP_RU)

        texts_word = df["text"].tolist()  # очищений (для семантики)
        texts_char = df["text_raw"].tolist()  # raw (для шаблонів+емодзі)

        tfidf_word = TfidfVectorizer(
            min_df=2, max_df=0.9,
            ngram_range=(1, 2),
            stop_words=STOPWORDS,
            token_pattern=r"(?u)\b[\w']{2,}\b"
        )
        X_word = tfidf_word.fit_transform(texts_word)

        # важливо: analyzer="char" (а не char_wb), щоб емодзі теж працювали
        tfidf_char = TfidfVectorizer(
            analyzer="char",
            ngram_range=(3, 5),
            min_df=2
        )
        X_char = tfidf_char.fit_transform(texts_char)

        word_sim = pairwise_cosine_sparse(X_word, i_idx, j_idx)
        char_sim = pairwise_cosine_sparse(X_char, i_idx, j_idx)

        raw_text = df["CommentText"].fillna("").astype(str).values
        text_len_msg = df["text_len"].values.astype(np.int32)

        # flags/metrics per message
        url_flag_msg = np.array([1 if re.search(r"https?://|www\.", t, flags=re.IGNORECASE) else 0 for t in raw_text],
                                dtype=np.int8)
        admin_flag_msg = np.array(
            [1 if re.search(r"(^|\s)(#admin|@admin|admin)(\s|$)", t, flags=re.IGNORECASE) else 0 for t in raw_text],
            dtype=np.int8)

        excl_cnt_msg = np.array([t.count("!") for t in raw_text], dtype=np.int16)
        ques_cnt_msg = np.array([t.count("?") for t in raw_text], dtype=np.int16)

        upper_ratio_msg = np.array([upper_ratio(t) for t in raw_text], dtype=np.float32)

        # dyad-level for j
        len_j = text_len_msg[j_idx].astype(np.int32)
        url_flag_j = url_flag_msg[j_idx]
        admin_flag_j = admin_flag_msg[j_idx]
        excl_cnt_j = excl_cnt_msg[j_idx]
        ques_cnt_j = ques_cnt_msg[j_idx]
        upper_ratio_j = upper_ratio_msg[j_idx]

        # sender density in 60s
        prev60_cnt_j_tmp = df["prev60_cnt"].values[j_idx].astype(np.int16)
        prev60_unique_j_tmp = df["prev60_unique"].values[j_idx].astype(np.int16)
        sender_density60_j = (prev60_unique_j_tmp / np.maximum(prev60_cnt_j_tmp, 1)).astype(np.float32)

        # --- 5.1 Base dyad features (як у вас) ---
        times = df["dt"].values.astype("datetime64[ns]")
        time_lag_sec = ((times[j_idx] - times[i_idx]) / np.timedelta64(1, "s")).astype(np.float32)
        same_sender = (df["SenderId"].values[i_idx] == df["SenderId"].values[j_idx]).astype(np.int8)

        prev60_cnt_j = df["prev60_cnt"].values[j_idx].astype(np.int16)
        prev60_unique_j = df["prev60_unique"].values[j_idx].astype(np.int16)
        prev300_cnt_j = df["prev300_cnt"].values[j_idx].astype(np.int16)
        prev300_unique_j = df["prev300_unique"].values[j_idx].astype(np.int16)

        # --- 5.2 Feature dict для правил (імена мають збігатися з DSL) ---
        feat = {
            "time_lag_sec": pd.Series(time_lag_sec),
            "same_sender": pd.Series(same_sender),
            "char_sim": pd.Series(char_sim),
            "word_sim": pd.Series(word_sim),
            "prev60_cnt_j": pd.Series(prev60_cnt_j),
            "prev60_unique_j": pd.Series(prev60_unique_j),
            "prev300_cnt_j": pd.Series(prev300_cnt_j),
            "prev300_unique_j": pd.Series(prev300_unique_j),
            "len_j": pd.Series(len_j),
            "url_flag_j": pd.Series(url_flag_j),
            "admin_flag_j": pd.Series(admin_flag_j),
            "excl_cnt_j": pd.Series(excl_cnt_j),
            "ques_cnt_j": pd.Series(ques_cnt_j),
            "upper_ratio_j": pd.Series(upper_ratio_j),
            "sender_density60_j": pd.Series(sender_density60_j),
        }

        # --- 5.3 Helpers: detect columns + parse weights safely ---
        def weight_to_float(v):
            """Convert Excel cells (including datetime/time formatting) to float weights."""
            if pd.isna(v):
                return np.nan

            # pandas Timestamp / numpy datetime
            if isinstance(v, (pd.Timestamp, np.datetime64)):
                v = pd.Timestamp(v).to_pydatetime()

            # Excel can store 0.8 as time (19:12) or datetime around 1899-12-30
            if isinstance(v, (datetime, date)):
                return float(to_excel(v))  # returns Excel serial (0.8 -> 0.8, 1.0 -> 1.0)

            if isinstance(v, dtime):
                # time-of-day => fraction of day
                return (v.hour * 3600 + v.minute * 60 + v.second) / 86400.0

            try:
                return float(v)
            except Exception:
                return np.nan

        def is_expr_cell(x):
            if not isinstance(x, str):
                return False
            s = x.strip()
            return any(tok in s for tok in [">=", "<=", "==", "AND", "OR", "&", "|", "(", ")"])

        def pick_sheet_and_columns(xls_sheets: dict):
            """
            Returns: sheet_name, df_sheet, col_id, col_enabled, col_weight, col_expr
            Auto-detects by content (expression-like cells) and column names hints.
            """
            best = None

            for name, tdf in xls_sheets.items():
                if tdf is None or len(tdf) == 0:
                    continue
                df0 = tdf.copy()
                df0.columns = [str(c).strip() for c in df0.columns]

                # score sheet by how many expression-like cells exist
                expr_score = 0.0
                expr_col = None
                for c in df0.columns:
                    col = df0[c]
                    if col.dtype == "object":
                        vals = col.dropna().astype(str).head(200)
                        if len(vals) == 0:
                            continue
                        frac = np.mean([is_expr_cell(v) for v in vals])
                        if frac > expr_score:
                            expr_score = frac
                            expr_col = c

                # heuristic: also reward presence of "weight/rule/enabled" in col names
                name_bonus = 0
                lower_cols = " ".join([c.lower() for c in df0.columns])
                for kw in ["rule", "weight", "enabled", "condition", "dsl"]:
                    if kw in lower_cols:
                        name_bonus += 0.1

                total = expr_score + name_bonus
                if best is None or total > best[0]:
                    best = (total, name, df0, expr_col)

            if best is None or best[2] is None:
                raise ValueError("Could not read any sheet from rules.xlsx")

            _, sheet_name, rules_df, expr_col_guess = best

            def find_col_by_name(keywords):
                for c in rules_df.columns:
                    cl = c.lower()
                    if any(k in cl for k in keywords):
                        return c
                return None

            col_id = find_col_by_name(["ruleid", "rule_id", "rule id", "rule"])
            col_enabled = find_col_by_name(["enabled", "enable", "active", "is_enabled"])
            col_weight = find_col_by_name(["weight", "w "])  # weight
            col_expr = find_col_by_name(["condition", "dsl", "expr", "formula", "rule condition"])

            # if expr not found by name, use best expr-like column
            if col_expr is None:
                col_expr = expr_col_guess

            # fallback for id: first text-like column that looks like "R1_..."
            if col_id is None:
                obj_cols = [c for c in rules_df.columns if rules_df[c].dtype == "object"]
                for c in obj_cols:
                    vals = rules_df[c].dropna().astype(str)
                    if len(vals) and np.mean(vals.str.match(r"(?i)r\d")) > 0.5:
                        col_id = c
                        break
                if col_id is None and obj_cols:
                    col_id = obj_cols[0]

            # fallback for weight: try any column where parsed weights look small (median <= 5)
            if col_weight is None:
                candidates = []
                for c in rules_df.columns:
                    wnum = rules_df[c].apply(weight_to_float)
                    wnum = wnum.dropna()
                    if len(wnum) < max(3, int(0.3 * len(rules_df))):
                        continue
                    med = float(np.median(wnum))
                    mx = float(np.max(wnum))
                    if 0 < med <= 5 and mx <= 20:
                        candidates.append((med, mx, c))
                if candidates:
                    # prefer smaller median closer to 1
                    candidates.sort(key=lambda x: abs(x[0] - 1.0))
                    col_weight = candidates[0][2]

            if col_expr is None:
                raise ValueError(
                    f"Cannot detect expression/condition column in sheet '{sheet_name}'. Columns: {rules_df.columns.tolist()}")
            if col_weight is None:
                raise ValueError(
                    f"Cannot detect weight column in sheet '{sheet_name}'. Columns: {rules_df.columns.tolist()}")

            # enabled default = 1 if absent
            if col_enabled is None:
                rules_df["_Enabled"] = 1
                col_enabled = "_Enabled"

            return sheet_name, rules_df, col_id, col_enabled, col_weight, col_expr

        def dsl_to_expr(s: str) -> str:
            s = str(s).strip()
            # normalize AND/OR
            s = re.sub(r"\bAND\b", "&", s, flags=re.IGNORECASE)
            s = re.sub(r"\bOR\b", "|", s, flags=re.IGNORECASE)
            # remove double spaces
            s = re.sub(r"\s+", " ", s).strip()
            return s

        # --- 5.4 Load all sheets, auto-pick the right one ---
        sheets = pd.read_excel(RULES_PATH, sheet_name=None)
        sheet_name, rules_df, col_id, col_enabled, col_weight, col_expr = pick_sheet_and_columns(sheets)

        print("Using rules sheet:", sheet_name)
        print("Detected columns:",
              {"RuleID": col_id, "Enabled": col_enabled, "Weight": col_weight, "Expr": col_expr})

        # clean + filter enabled
        rules_df = rules_df.copy()
        rules_df[col_enabled] = rules_df[col_enabled].fillna(0).astype(int)
        rules_df = rules_df[rules_df[col_enabled] == 1].copy()

        # parse weights robustly
        rules_df["_weight_num"] = rules_df[col_weight].apply(weight_to_float)
        rules_df = rules_df.dropna(subset=["_weight_num"]).copy()

        # sanity check
        if len(rules_df) == 0:
            raise ValueError("No enabled rules with valid numeric weights found in rules.xlsx")

        wmed = float(np.median(rules_df["_weight_num"]))
        if wmed > 10:
            print(
                "[WARN] Weight median is large (looks like real dates). Please check rules.xlsx weight formatting/values.")
            print(rules_df[[col_id, col_weight, "_weight_num"]].head(10))

        # --- 5.5 Apply rules to compute risk score ---
        n = len(time_lag_sec)
        risk_raw = np.zeros(n, dtype=np.float32)
        triggered_rules = [[] for _ in range(n)]  # store RuleIDs for explanation (optional)

        for _, r in rules_df.iterrows():
            rid = str(r[col_id]).strip()
            w = float(r["_weight_num"])
            expr = dsl_to_expr(r[col_expr])

            try:
                mask = pd.eval(expr, local_dict=feat, engine="python").astype(bool).values
            except Exception as e:
                raise ValueError(f"Failed to eval rule {rid}: `{expr}`. Error: {e}")

            risk_raw += w * mask.astype(np.float32)

            # optional explanation lists (costly but OK for ~50k dyads)
            idxs = np.where(mask)[0]
            for k in idxs:
                triggered_rules[k].append(rid)

        # aggregation: cap + normalize to 0..1
        CAP = 4.0
        risk_score = np.minimum(risk_raw, CAP) / CAP

        # risk level
        thr_low, thr_med, thr_high = 0.25, 0.50, 0.75
        risk_level = np.where(risk_score >= thr_high, "high",
                              np.where(risk_score >= thr_med, "medium",
                                       np.where(risk_score >= thr_low, "low", "none")))
        sim = np.maximum(char_sim, word_sim)

        cand = (same_sender == 0) & (time_lag_sec <= 120)
        context = (
                (prev60_cnt_j >= 5) |
                (prev300_cnt_j >= 15) |
                (prev60_unique_j >= 3) |
                (prev300_unique_j >= 5)
        )

        mask = cand & context & (risk_score >= 0.50)
        print("mask size:", int(mask.sum()), "/", len(mask))

        # ЦІЛЬ: ~1% позитивів серед mask (потім можна змінити на 0.02, 0.03...)
        target_pos_rate = 0.01  # 1%
        q = 1.0 - target_pos_rate

        if mask.sum() == 0:
            y = np.zeros(len(sim), dtype=np.int8)
            thr = None
            print("[WARN] mask empty -> y all zeros")
        else:
            thr = float(np.quantile(sim[mask], q))
            y = (mask & (sim >= thr)).astype(np.int8)

        X_full = pd.DataFrame({
            "time_lag_sec": time_lag_sec,
            "word_sim": word_sim,
            "char_sim": char_sim,
            "same_sender": same_sender.astype(np.int8),

            "len_i": df["text_len"].values[i_idx].astype(np.int32),
            "len_j": df["text_len"].values[j_idx].astype(np.int32),
            "len_diff": (df["text_len"].values[j_idx] - df["text_len"].values[i_idx]).astype(np.int32),

            "prev60_cnt_j": prev60_cnt_j,
            "prev60_unique_j": prev60_unique_j,
            "prev300_cnt_j": prev300_cnt_j,
            "prev300_unique_j": prev300_unique_j,

            # додаткові НЕ-leak ознаки (вже пораховані вище)
            "url_flag_j": url_flag_j.astype(np.int8),
            "admin_flag_j": admin_flag_j.astype(np.int8),
            "excl_cnt_j": excl_cnt_j.astype(np.int16),
            "ques_cnt_j": ques_cnt_j.astype(np.int16),
            "upper_ratio_j": upper_ratio_j.astype(np.float32),
            "sender_density60_j": sender_density60_j.astype(np.float32),
        })

        # ⚠️ ВАЖЛИВО: risk_score НЕ додаємо в X, інакше це підсилює leakage/тривіальний результат
        # (ви його використовуєте окремо як Stage A baseline)

        # Якщо ви робите weak labels через (sim + lag + context), то для "чесного" Stage B
        # тренуйте модель без ознак, які прямо створювали y (інакше AUC=1.0 майже гарантований).
        leaky_cols = [
            "word_sim", "char_sim", "time_lag_sec",
            "prev60_cnt_j", "prev60_unique_j", "prev300_cnt_j", "prev300_unique_j"
        ]

        # Варіант А (як було): X = X_full   -> буде близько 1.0 на weak labels
        # Варіант Б (рекомендовано для адекватності): no-leak
        X = X_full.drop(columns=leaky_cols, errors="ignore")

        pair_thread = df["thread_id"].values[j_idx]
        pair_channel = df["ChannelUserName"].values[j_idx]

        BASE_LAG_SEC = 120
        POOL_TOP_N = 8000  # 2000..15000 (чим більше — тим більше кандидатів)
        # POOL_RISK_THR = 0.50      # альтернативно: поріг, замість top-N

        # Базовий фільтр: різні акаунти + швидкий лаг
        base_mask = (same_sender == 0) & (time_lag_sec <= BASE_LAG_SEC)

        eligible = np.where(base_mask)[0]
        if len(eligible) == 0:
            raise ValueError("No eligible dyads for candidate pool. Check BASE_LAG_SEC / dyad construction.")

        # Варіант A (рекомендовано): top-N за risk_score серед eligible
        triage_score = risk_score + 0.20 * np.maximum(char_sim, word_sim)  # невелика домішка sim
        ord_idx = np.argsort(-triage_score[eligible])
        pool_idx = eligible[ord_idx[:min(POOL_TOP_N, len(ord_idx))]]

        # Варіант B (альтернатива): поріг risk_score
        # pool_idx = eligible[risk_score[eligible] >= POOL_RISK_THR]

        X_pool = X.iloc[pool_idx].reset_index(drop=True)
        y_pool = y[pool_idx]

        pair_thread_pool = pair_thread[pool_idx]
        pair_channel_pool = pair_channel[pool_idx]
        risk_pool = risk_score[pool_idx]

        # ---- split on POOL ----
        tr_idx, te_idx = group_split_with_both_classes(
            X_pool, y_pool, groups=pair_thread_pool,
            test_size=CFG["TEST_SIZE"],
            seed=CFG["RANDOM_STATE"],
            max_tries=80
        )

        X_train, y_train = X_pool.iloc[tr_idx], y_pool[tr_idx]
        X_test, y_test = X_pool.iloc[te_idx], y_pool[te_idx]

        print("Pool Train size:", len(X_train), "| Pool Test size:", len(X_test))
        print("Pool Train positives:", int(y_train.sum()), "| Pool Test positives:", int(y_test.sum()))

        # groups for TRAIN/TEST (для CV/аналізу)
        groups_train = pair_thread_pool[tr_idx]
        groups_test = pair_thread_pool[te_idx]

        # -----------------------------
        # VARIANT 2 (SAFE): Downsample negatives ONLY if there are "too many" negatives
        # -----------------------------
        rng = np.random.default_rng(CFG["RANDOM_STATE"])

        pos_idx = np.where(y_train == 1)[0]
        neg_idx = np.where(y_train == 0)[0]

        NEG_POS_RATIO = 50

        if len(pos_idx) == 0:
            raise ValueError("No positives in y_train. Try different split/POOL_TOP_N/weak-label settings.")

        # якщо негативів мало/небагато — downsampling не робимо, але bal-змінні ОДНОЗНАЧНО визначаємо
        if len(neg_idx) <= len(pos_idx) * NEG_POS_RATIO:
            keep_idx = np.arange(len(y_train), dtype=np.int32)
            print(
                f"[INFO] No negative downsampling applied (neg={len(neg_idx)}, pos={len(pos_idx)}, ratio={NEG_POS_RATIO}).")
        else:
            n_neg_keep = len(pos_idx) * NEG_POS_RATIO
            keep_neg = rng.choice(neg_idx, size=n_neg_keep, replace=False)
            keep_idx = np.concatenate([pos_idx, keep_neg]).astype(np.int32)
            rng.shuffle(keep_idx)
            print(f"[INFO] Negative downsampling applied: kept neg={n_neg_keep} for pos={len(pos_idx)}.")

        X_train_bal = X_train.iloc[keep_idx].reset_index(drop=True)
        y_train_bal = y_train[keep_idx]
        groups_train_bal = groups_train[keep_idx]

        print("Balanced TRAIN size:", len(X_train_bal),
              "| positives:", int(y_train_bal.sum()),
              f"({y_train_bal.mean() * 100:.2f}%)",
              "| negatives:", int((y_train_bal == 0).sum()))

        # -----------------------------
        # Prepare arrays for evaluation/robustness on POOL TEST (TEST untouched)
        # -----------------------------
        risk_test = risk_pool[te_idx]  # heuristic score on test (pool)
        test_channels = pair_channel_pool[te_idx]  # channel labels on test (pool)

        # -----------------------------
        # imbalance helpers (NOW correct: after y_train_bal exists)
        # -----------------------------
        pos = float(y_train_bal.sum())
        neg = float(len(y_train_bal) - y_train_bal.sum())
        scale_pos_weight = neg / max(pos, 1.0)

        # imbalance helpers (use BALANCED train)
        pos = float(y_train_bal.sum())
        neg = float(len(y_train_bal) - y_train_bal.sum())
        scale_pos_weight = neg / max(pos, 1.0)

        # --- marker for models that MUST use dense numpy arrays
        models = []

        models.append(("LogReg",
                       Pipeline([
                           ("scaler", StandardScaler()),
                           ("clf", LogisticRegression(
                               max_iter=1200,
                               class_weight="balanced",
                               n_jobs=1,
                               random_state=CFG["RANDOM_STATE"]
                           ))
                       ])
                       ))

        models.append(("SGD_logloss",
                       Pipeline([
                           ("scaler", StandardScaler()),
                           ("clf", SGDClassifier(
                               loss="log_loss",
                               alpha=1e-4,
                               max_iter=2000,
                               class_weight="balanced",
                               random_state=CFG["RANDOM_STATE"]
                           ))
                       ])
                       ))

        models.append(("GaussianNB", (DENSE_MARK, GaussianNB(var_smoothing=1e-9))))
        models.append(("LDA_shrink", (DENSE_MARK, LinearDiscriminantAnalysis(solver="lsqr", shrinkage="auto"))))
        models.append(("QDA_reg", (DENSE_MARK, QuadraticDiscriminantAnalysis(reg_param=0.1))))

        models.append(("kNN",
                       Pipeline([
                           ("scaler", StandardScaler()),
                           ("clf", KNeighborsClassifier(
                               n_neighbors=25,
                               weights="distance"
                           ))
                       ])
                       ))

        models.append(("DecisionTree",
                       DecisionTreeClassifier(
                           max_depth=8,
                           min_samples_leaf=2,
                           class_weight="balanced",
                           random_state=CFG["RANDOM_STATE"]
                       )
                       ))

        models.append(("RandomForest",
                       RandomForestClassifier(
                           n_estimators=900,
                           min_samples_leaf=2,
                           n_jobs=1,
                           class_weight="balanced_subsample",
                           random_state=CFG["RANDOM_STATE"]
                       )
                       ))

        models.append(("ExtraTrees",
                       ExtraTreesClassifier(
                           n_estimators=1200,
                           min_samples_leaf=2,
                           n_jobs=1,
                           class_weight="balanced_subsample",
                           random_state=CFG["RANDOM_STATE"]
                       )
                       ))

        models.append(("Bagging_DT",
                       BaggingClassifier(
                           estimator=DecisionTreeClassifier(max_depth=5, random_state=CFG["RANDOM_STATE"]),
                           n_estimators=400,
                           max_samples=0.8,
                           max_features=1.0,
                           random_state=CFG["RANDOM_STATE"],
                           n_jobs=1
                       )
                       ))

        models.append(("AdaBoost",
                       AdaBoostClassifier(
                           estimator=DecisionTreeClassifier(max_depth=2, random_state=CFG["RANDOM_STATE"]),
                           n_estimators=500,
                           learning_rate=0.05,
                           random_state=CFG["RANDOM_STATE"]
                       )
                       ))

        models.append(("GradBoost",
                       GradientBoostingClassifier(
                           n_estimators=400,
                           learning_rate=0.05,
                           random_state=CFG["RANDOM_STATE"]
                       )
                       ))

        models.append(("HistGB",
                       HistGradientBoostingClassifier(
                           learning_rate=0.05,
                           max_depth=6,
                           max_iter=600,
                           random_state=CFG["RANDOM_STATE"]
                       )
                       ))

        models.append(("SVC_RBF",
                       Pipeline([
                           ("scaler", StandardScaler()),
                           ("clf", SVC(
                               kernel="rbf",
                               C=2.0,
                               gamma="scale",
                               probability=True,
                               class_weight="balanced",
                               random_state=CFG["RANDOM_STATE"]
                           ))
                       ])
                       ))

        models.append(("MLP",
                       Pipeline([
                           ("scaler", StandardScaler()),
                           ("clf", MLPClassifier(
                               hidden_layer_sizes=(64, 32),
                               activation="relu",
                               alpha=1e-4,
                               learning_rate_init=1e-3,
                               max_iter=400,
                               early_stopping=True,
                               random_state=CFG["RANDOM_STATE"]
                           ))
                       ])
                       ))

        # --- Optional external libs (adds >15 models)
        have_xgb = False
        try:
            from xgboost import XGBClassifier
            have_xgb = True
        except Exception:
            pass

        have_lgbm = False
        try:
            from lightgbm import LGBMClassifier
            have_lgbm = True
        except Exception:
            pass

        have_cat = False
        try:
            from catboost import CatBoostClassifier
            have_cat = True
        except Exception:
            pass

        if have_xgb:
            base_score = float(np.clip(y_train_bal.mean(), 1e-3, 1 - 1e-3))
            models.append(("XGBoost",
                           XGBClassifier(
                               n_estimators=1200,
                               max_depth=6,
                               learning_rate=0.05,
                               subsample=0.9,
                               colsample_bytree=0.9,
                               reg_lambda=1.0,
                               min_child_weight=1.0,
                               objective="binary:logistic",
                               eval_metric="aucpr",
                               tree_method="hist",
                               random_state=CFG["RANDOM_STATE"],
                               base_score=base_score,
                               scale_pos_weight=scale_pos_weight,
                           )
                           ))

        if have_lgbm:
            models.append(("LightGBM",
                           LGBMClassifier(
                               n_estimators=1500,
                               learning_rate=0.05,
                               num_leaves=63,
                               subsample=0.9,
                               colsample_bytree=0.9,
                               reg_lambda=1.0,
                               random_state=CFG["RANDOM_STATE"],
                               class_weight="balanced",
                               force_col_wise=True,
                           )
                           ))

        if have_cat:
            models.append(("CatBoost",
                           CatBoostClassifier(
                               iterations=1500,
                               learning_rate=0.05,
                               depth=6,
                               loss_function="Logloss",
                               eval_metric="AUC",
                               verbose=False,
                               random_seed=CFG["RANDOM_STATE"]
                           )
                           ))

        print("Models prepared:", len(models))

        # -----------------------------
        # Run zoo + report
        # -----------------------------
        rows = []
        fitted = {}

        for name, m in models:
            mdl, proba = fit_predict_proba(m, X_train_bal, y_train_bal, X_test)
            fitted[name] = (mdl, proba)

            auc = safe_auc(y_test, proba)
            ap = safe_ap(y_test, proba)
            thr_best, f1_best, p_best, r_best = best_f1_threshold(y_test, proba)

            p100, r100 = precision_recall_at_k(y_test, proba, 100)
            p500, r500 = precision_recall_at_k(y_test, proba, 500)

            rows.append([name, auc, ap, thr_best, f1_best, p_best, r_best, p100, r100, p500, r500])

        report = pd.DataFrame(rows, columns=[
            "model", "ROC_AUC", "PR_AUC", "best_thr", "F1_best", "Prec_best", "Rec_best",
            "P@100", "R@100", "P@500", "R@500"
        ]).sort_values(["PR_AUC", "ROC_AUC"], ascending=False)

        report.to_csv(os.path.join(out_dir, "stageB_report.csv"), index=False)

        best_name = report.iloc[0]["model"]
        model, proba_test = fitted[best_name]

        # --- core metrics ---
        auc_model = safe_auc(y_test, proba_test)
        ap_model = average_precision_score(y_test, proba_test) if y_test.sum() > 0 else np.nan

        auc_heur = safe_auc(y_test, risk_test)
        ap_heur = average_precision_score(y_test, risk_test) if y_test.sum() > 0 else np.nan

        # --- F1@0.5 (reference only) ---
        pred_05 = (proba_test >= 0.5).astype(int)
        f1_05 = f1_score(y_test, pred_05) if y_test.sum() > 0 else np.nan

        # --- Best threshold by F1 on TEST ---
        best_thr = np.nan
        best_f1 = np.nan
        best_prec = np.nan
        best_rec = np.nan

        if y_test.sum() > 0 and len(np.unique(y_test)) == 2:
            prec, rec, thr = precision_recall_curve(y_test, proba_test)
            # thr length = len(prec)-1
            f1s = 2 * (prec[:-1] * rec[:-1]) / (prec[:-1] + rec[:-1] + 1e-12)
            best_i = int(np.nanargmax(f1s))
            best_thr = float(thr[best_i])
            best_f1 = float(f1s[best_i])
            best_prec = float(prec[best_i])
            best_rec = float(rec[best_i])

        print("\n=== Results (Weak-label benchmark) ===")
        print(f"Heuristics:  ROC-AUC={auc_heur:.4f} | PR-AUC={ap_heur:.4f}")
        print(f"Model:      ROC-AUC={auc_model:.4f} | PR-AUC={ap_model:.4f} | F1@0.5={f1_05:.4f}")

        if not np.isnan(best_thr):
            print(
                f"Model(best): threshold={best_thr:.4f} | F1={best_f1:.4f} | Precision={best_prec:.4f} | Recall={best_rec:.4f}")

        # --- Top-K metrics (useful for security early-warning) ---
        print("\n=== Top-K (Model vs Heuristics) ===")
        for k in [50, 100, 200, 500, 1000]:
            p_k, r_k = precision_recall_at_k(y_test, proba_test, k)
            print(f"Model  P@{k}={p_k:.4f} | R@{k}={r_k:.4f}")

        for k in [50, 100, 200, 500, 1000]:
            p_k, r_k = precision_recall_at_k(y_test, risk_test, k)
            print(f"Heur.  P@{k}={p_k:.4f} | R@{k}={r_k:.4f}")

        # --- Robustness by channel (AUC only when both classes exist) ---
        print("\n=== Robustness (AUC by channel on test) ===")
        # test_channels = pair_channel[te_idx]
        for ch in pd.unique(test_channels):
            m = (test_channels == ch)
            auc_ch = safe_auc(y_test[m], proba_test[m])
            print(f"{ch}: AUC={auc_ch:.4f} | n={int(m.sum())} | pos={int(y_test[m].sum())}")

        # -----------------------------
        # 11) Latency benchmark (batch inference p95)
        # -----------------------------
        p95_ms = benchmark_latency_p95(model, X_test, batch_size=CFG["BATCH_LATENCY_SIZE"], repeats=30)
        print(f"\nLatency p95 (batch={CFG['BATCH_LATENCY_SIZE']} dyads): {p95_ms:.2f} ms")

        # -----------------------------
        # 12) Early-warning export: Stage A scores for all dyads + Stage B scores ONLY for candidate pool
        # -----------------------------
        # model_score only makes sense on candidate pool (Variant 1). Others -> NaN.
        model_score_all = np.full(len(y), np.nan, dtype=np.float32)
        model_score_pool = model.predict_proba(X_pool)[:, 1].astype(np.float32)
        model_score_all[pool_idx] = model_score_pool

        out = df.loc[j_idx, ["ChannelUserName", "PostId", "CommentId", "dt", "SenderId", "CommentText"]].copy()
        out = out.reset_index(drop=True)

        out["risk_score"] = risk_score.astype(np.float32)
        out["model_score"] = model_score_all  # NaN outside candidate pool
        out["char_sim"] = char_sim
        out["word_sim"] = word_sim
        out["time_lag_sec"] = time_lag_sec
        out["weak_label"] = y.astype(np.int8)

        # (optional) flag whether dyad was evaluated by Stage B
        pool_flag = np.zeros(len(y), dtype=np.int8)
        pool_flag[pool_idx] = 1
        out["in_candidate_pool"] = pool_flag

        # -----------------------------
        # 13) (Optional) Save artifacts for reuse
        # -----------------------------
        try:
            import joblib
            joblib.parallel_backend("loky", inner_max_num_threads=1)

            os.makedirs("artifacts", exist_ok=True)
            joblib.dump(model, "artifacts/stageB_model.joblib")
            joblib.dump(tfidf_word, "artifacts/tfidf_word.joblib")
            joblib.dump(tfidf_char, "artifacts/tfidf_char.joblib")
            print("\nSaved to artifacts/: stageB_model.joblib, tfidf_word.joblib, tfidf_char.joblib")
        except Exception as e:
            print("\nCould not save artifacts:", e)

        cand = (same_sender == 0) & (time_lag_sec <= 120)  # різні акаунти + 2 хв
        print("Candidate dyads:", int(cand.sum()), "/", len(cand))

        if cand.sum() > 0:
            print("char_sim percentiles:", np.percentile(char_sim[cand], [50, 90, 95, 99, 99.5, 99.9]))
            print("word_sim percentiles:", np.percentile(word_sim[cand], [50, 90, 95, 99, 99.5, 99.9]))

        # 1) ROC curves
        roc_m = _safe_roc(y_test, proba_test)
        roc_h = _safe_roc(y_test, risk_test)

        plt.figure()
        if roc_m is not None:
            fpr, tpr, _ = roc_m
            plt.plot(fpr, tpr, label=f"Model (AUC={_safe_auc(y_test, proba_test):.3f})")
        if roc_h is not None:
            fpr, tpr, _ = roc_h
            plt.plot(fpr, tpr, label=f"Heuristics (AUC={_safe_auc(y_test, risk_test):.3f})")
        plt.plot([0, 1], [0, 1], linestyle="--", label="Random")
        plt.xlabel("False Positive Rate")
        plt.ylabel("True Positive Rate")
        plt.title("ROC Curve (Model vs Heuristics)")
        plt.legend()
        plt.savefig(os.path.join(out_dir, "ROC_Curve_Model_Heruistics.png"))
        plt.close()

        # 2) PR curves
        pr_m = _safe_pr(y_test, proba_test)
        pr_h = _safe_pr(y_test, risk_test)

        plt.figure()
        if pr_m is not None:
            p, r, _ = pr_m
            plt.plot(r, p, label=f"Model (AP={_safe_ap(y_test, proba_test):.3f})")
        if pr_h is not None:
            p, r, _ = pr_h
            plt.plot(r, p, label=f"Heuristics (AP={_safe_ap(y_test, risk_test):.3f})")
        base_rate = float(y_test.mean())
        plt.hlines(base_rate, 0, 1, linestyles="--", label=f"Base rate={base_rate:.3f}")
        plt.xlabel("Recall")
        plt.ylabel("Precision")
        plt.title("Precision–Recall Curve (Model vs Heuristics)")
        plt.legend()
        plt.savefig(os.path.join(out_dir, "Precision–Recall_Curve.png"))
        plt.close()

        # 3) Cumulative Recall@K (Gains) + Precision@K
        ks = [10, 20, 50, 100, 200, 500, 1000]
        g_model = gains_at_k(y_test, proba_test, ks)
        g_heur = gains_at_k(y_test, risk_test, ks)

        plt.figure()
        plt.plot(g_model["K"], g_model["Recall@K"], marker="o", label="Model Recall@K")
        plt.plot(g_heur["K"], g_heur["Recall@K"], marker="o", label="Heuristics Recall@K")
        plt.xscale("log")
        plt.xlabel("K (log scale)")
        plt.ylabel("Cumulative Recall@K")
        plt.title("Cumulative Gains: how many positives are found in top-K")
        plt.legend()
        plt.savefig(os.path.join(out_dir, "ROC_Curve_Model_Heruistics.png"))
        plt.close()

        plt.figure()
        plt.plot(g_model["K"], g_model["Precision@K"], marker="o", label="Model Precision@K")
        plt.plot(g_heur["K"], g_heur["Precision@K"], marker="o", label="Heuristics Precision@K")
        plt.xscale("log")
        plt.xlabel("K (log scale)")
        plt.ylabel("Precision@K")
        plt.title("Top-K Precision (triage relevance)")
        plt.legend()
        plt.savefig(os.path.join(out_dir, "Top-K_Precision.png"))
        plt.close()

        g_merge = g_model.merge(g_heur, on="K", suffixes=("_model", "_heur"))
        g_merge.to_csv(os.path.join(out_dir, "gains_model_vs_heur.csv"), index=False)

        # 4) Score distributions by class
        hist_by_class(y_test, proba_test, "Model score distribution by class (TEST)", out_dir)
        hist_by_class(y_test, risk_test, "Heuristic risk_score distribution by class (TEST)", out_dir)

        # 5) Calibration curve (only for model)
        # (показує, чи proba можна інтерпретувати як ймовірність)
        if len(np.unique(y_test)) == 2:
            prob_true, prob_pred = calibration_curve(y_test, proba_test, n_bins=10, strategy="quantile")
            plt.figure()
            plt.plot(prob_pred, prob_true, marker="o", label="Model calibration")
            plt.plot([0, 1], [0, 1], linestyle="--", label="Perfect calibration")
            plt.xlabel("Mean predicted probability")
            plt.ylabel("Fraction of positives")
            plt.title("Calibration curve (Model)")
            plt.legend()
            plt.savefig(os.path.join(out_dir, "Calibration_curve.png"))
            plt.close()

        # 6) Robustness by channel (bar chart) – AUC/AP only where possible
        rows = []
        for ch in pd.unique(test_channels):
            m = (test_channels == ch)
            auc_ch = _safe_auc(y_test[m], proba_test[m])
            ap_ch = _safe_ap(y_test[m], proba_test[m])
            rows.append((ch, int(m.sum()), int(y_test[m].sum()), auc_ch, ap_ch))

        rob = pd.DataFrame(rows, columns=["channel", "n", "pos", "AUC", "AP"]).sort_values("n", ascending=False)
        rob.to_csv(os.path.join(out_dir, "robustness.csv"), index=False)

        # plot only channels with >=1 pos and valid AUC/AP
        rob_plot = rob.dropna(subset=["AUC"]).copy()
        if len(rob_plot) > 0:
            plt.figure()
            plt.bar(rob_plot["channel"], rob_plot["AUC"])
            plt.xticks(rotation=45, ha="right")
            plt.ylabel("ROC-AUC")
            plt.title("Robustness by channel (ROC-AUC)")
            plt.savefig(os.path.join(out_dir, "Robustness_by_channel_roc_auc.png"))
            plt.close()

        rob_plot2 = rob.dropna(subset=["AP"]).copy()
        if len(rob_plot2) > 0:
            plt.figure()
            plt.bar(rob_plot2["channel"], rob_plot2["AP"])
            plt.xticks(rotation=45, ha="right")
            plt.ylabel("Average Precision (AP)")
            plt.title("Robustness by channel (PR-AUC / AP)")
            plt.savefig(os.path.join(out_dir, "Robustness_by_channel_pr_auc.png"))
            plt.close()

        if "triggered_rules" not in globals():
            print("[SKIP] 'triggered_rules' not found. Enable it in Stage A (rule engine) to plot rule contributions.")
        else:
            TOP_N = 500  # можна 200/500/1000
            top_idx = np.argsort(-risk_score)[:min(TOP_N, len(risk_score))]

            # flatten rules in top-N
            top_rules = []
            for k in top_idx:
                top_rules.extend(triggered_rules[k])

            cnt_top = Counter(top_rules)
            top_df = pd.DataFrame(cnt_top.most_common(20), columns=["RuleID", "count"])
            top_df.to_csv(os.path.join(out_dir, "top_rules_stageA.csv"), index=False)

            plt.figure()
            plt.bar(top_df["RuleID"], top_df["count"])
            plt.xticks(rotation=45, ha="right")
            plt.ylabel("Count in Top-N dyads")
            plt.title(f"Stage A Explainability: Most frequent rules in Top-{TOP_N} risk dyads")
            plt.savefig(os.path.join(out_dir, "Stage_A_Explainability.png"))
            plt.close()

            # -----------------------------
            # A2) Rule enrichment in high-risk bucket vs overall (simple concentration signal)
            # -----------------------------
            high_mask = (risk_score >= 0.75)
            high_idx = np.where(high_mask)[0]

            all_rules = []
            for k in range(len(triggered_rules)):
                all_rules.extend(triggered_rules[k])
            cnt_all = Counter(all_rules)

            high_rules = []
            for k in high_idx:
                high_rules.extend(triggered_rules[k])
            cnt_high = Counter(high_rules)

            enr_rows = []
            for rid, c_high in cnt_high.most_common(50):
                c_all = cnt_all.get(rid, 1)
                # fraction in high vs fraction overall (pseudo-enrichment)
                frac_high = c_high / max(1, len(high_idx))
                frac_all = c_all / max(1, len(risk_score))
                enrichment = frac_high / max(frac_all, 1e-12)
                enr_rows.append((rid, c_high, c_all, frac_high, frac_all, enrichment))

            enr = pd.DataFrame(enr_rows,
                               columns=["RuleID", "count_high", "count_all", "frac_high", "frac_all", "enrichment"])
            enr = enr.sort_values("enrichment", ascending=False).head(20)
            enr.to_csv(os.path.join(out_dir, "rules_enrichment_stageA.csv"), index=False)

            plt.figure()
            plt.bar(enr["RuleID"], enr["enrichment"])
            plt.xticks(rotation=45, ha="right")
            plt.ylabel("Enrichment (high-risk / overall)")
            plt.title("Stage A Explainability: Rules most concentrated in HIGH risk dyads")
            plt.savefig(os.path.join(out_dir, "Stage_A_Explainability_rules.png"))
            plt.close()

            # де міряти: найкраще на X_pool (бо Stage B працює на candidate pool)
            X_latency = X_pool if "X_pool" in globals() else X_test

            batch_grid = [50, 100, 250, 500, 1000]
            latencies = []

            for b in batch_grid:
                lat = latency_p95_for_batch(model, X_latency, batch_size=min(b, len(X_latency)), repeats=20)
                latencies.append(lat)

            lat_df = pd.DataFrame({"batch_size": batch_grid, "latency_p95_ms": latencies})

            plt.figure()
            plt.plot(lat_df["batch_size"], lat_df["latency_p95_ms"], marker="o")
            plt.xlabel("Batch size")
            plt.ylabel("Latency p95 (ms)")
            plt.title("Stage B Engineering: p95 batch inference latency vs batch size")
            plt.savefig(os.path.join(out_dir, "Stage_B_Explainability_p95.png"))
            plt.close()

            # Optional: latency per item (ms/item) – helpful to argue scaling
            lat_df["ms_per_item_p95"] = lat_df["latency_p95_ms"] / lat_df["batch_size"]

        # де міряти: найкраще на X_pool (бо Stage B працює на candidate pool)
        X_latency = X_pool if "X_pool" in globals() else X_test

        batch_grid = [50, 100, 250, 500, 1000]
        latencies = []

        for b in batch_grid:
            lat = latency_p95_for_batch(model, X_latency, batch_size=min(b, len(X_latency)), repeats=20)
            latencies.append(lat)

        lat_df = pd.DataFrame({"batch_size": batch_grid, "latency_p95_ms": latencies})

        plt.figure()
        plt.plot(lat_df["batch_size"], lat_df["latency_p95_ms"], marker="o")
        plt.xlabel("Batch size")
        plt.ylabel("Latency p95 (ms)")
        plt.title("Stage B Engineering: p95 batch inference latency vs batch size")
        plt.savefig(os.path.join(out_dir, "Stage_B_Explainability_p95_b.png"))
        plt.close()

        # Optional: latency per item (ms/item) – helpful to argue scaling
        lat_df["ms_per_item_p95"] = lat_df["latency_p95_ms"] / lat_df["batch_size"]
        lat_df.to_csv(os.path.join(out_dir, "latency_vs_batch.csv"), index=False)

        assert risk_score is not None, "risk_score not found"
        assert y is not None, "y (weak labels) not found"
        assert pool_idx is not None, "pool_idx not found (candidate pool indices)"

        # Ensure model_score_all exists (as you already do)
        if model_score_all is not None:
            # create it if missing (requires model + X_pool)
            assert model is not None and X_pool is not None, "Need model and X_pool to compute model_score_all"
            model_score_all = np.full(len(y), np.nan, dtype=np.float32)
            model_score_all[pool_idx] = model.predict_proba(X_pool)[:, 1].astype(np.float32)

        y_all = y.astype(int)
        risk_all = risk_score.astype(float)
        ms_all = model_score_all.astype(float)

        # K-grid (можна змінювати)
        K_LIST = [10, 20, 50, 100, 200, 500, 1000, 2000, 5000]

        # ---- Stage A on ALL dyads ----
        df_A_all, base_rate_all = pr_recall_lift_at_k(y_all, risk_all, K_LIST)

        # ---- Stage A restricted to POOL (apples-to-apples with Stage B candidate universe) ----
        y_pool_all = y_all[pool_idx]
        risk_pool_all = risk_all[pool_idx]
        df_A_pool, base_rate_pool = pr_recall_lift_at_k(y_pool_all, risk_pool_all, K_LIST)

        # ---- Stage B on POOL only ----
        ms_pool = ms_all[pool_idx]
        # replace NaN (should not be NaN inside pool) just in case:
        ms_pool = np.nan_to_num(ms_pool, nan=-1.0)
        df_B_pool, _ = pr_recall_lift_at_k(y_pool_all, ms_pool, K_LIST)

        # ---- Optional Oracle upper bound (sort by y) ----
        oracle_scores = y_pool_all.astype(float)  # 1s first
        df_oracle, _ = pr_recall_lift_at_k(y_pool_all, oracle_scores, K_LIST)

        pd.DataFrame({
            "base_rate_all_dyads": [base_rate_all],
            "base_rate_candidate_pool": [base_rate_pool],
            "n_all_dyads": [len(y_all)],
            "n_pool_dyads": [len(y_pool_all)],
            "pos_all": [int(y_all.sum())],
            "pos_pool": [int(y_pool_all.sum())],
        }).to_csv(os.path.join(out_dir, "base_rates_summary.csv"), index=False)

        # Merge for table view
        tab = df_B_pool.merge(df_A_pool, on="K", suffixes=("_StageB_pool", "_StageA_pool"))
        tab = tab.merge(df_oracle[["K", "Recall@K", "Precision@K", "Lift@K"]], on="K", how="left")
        tab = tab.rename(columns={
            "Recall@K": "Recall@K_Oracle",
            "Precision@K": "Precision@K_Oracle",
            "Lift@K": "Lift@K_Oracle"
        })
        tab.to_csv(os.path.join(out_dir, "triage_efficiency_comparison.csv"), index=False)

        # -----------------------------
        # Plot 1: Recall@K (pool)
        # -----------------------------
        plt.figure()
        plt.plot(df_A_pool["K"], df_A_pool["Recall@K"], marker="o", label="Stage A (risk_score) on pool")
        plt.plot(df_B_pool["K"], df_B_pool["Recall@K"], marker="o", label="Stage B (model_score) on pool")
        plt.plot(df_oracle["K"], df_oracle["Recall@K"], marker="o", linestyle="--", label="Oracle upper bound (pool)")
        plt.xscale("log")
        plt.xlabel("K (log scale)")
        plt.ylabel("Recall@K")
        plt.title("Triage efficiency (pool): cumulative Recall@K")
        plt.legend()
        plt.savefig(os.path.join(out_dir, "Triage_efficiency_pool_recall_k.png"))
        plt.close()

        # -----------------------------
        # Plot 2: Precision@K (pool)
        # -----------------------------
        plt.figure()
        plt.plot(df_A_pool["K"], df_A_pool["Precision@K"], marker="o", label="Stage A (risk_score) on pool")
        plt.plot(df_B_pool["K"], df_B_pool["Precision@K"], marker="o", label="Stage B (model_score) on pool")
        plt.plot(df_oracle["K"], df_oracle["Precision@K"], marker="o", linestyle="--",
                 label="Oracle upper bound (pool)")
        plt.xscale("log")
        plt.xlabel("K (log scale)")
        plt.ylabel("Precision@K")
        plt.title("Triage efficiency (pool): Precision@K")
        plt.legend()
        plt.savefig(os.path.join(out_dir, "Triage_efficiency_pool_precision_k.png"))
        plt.close()

        # -----------------------------
        # Plot 3: Lift@K (pool) – very readable for reviewers
        # -----------------------------
        plt.figure()
        plt.plot(df_A_pool["K"], df_A_pool["Lift@K"], marker="o", label="Stage A Lift@K (pool)")
        plt.plot(df_B_pool["K"], df_B_pool["Lift@K"], marker="o", label="Stage B Lift@K (pool)")
        plt.xscale("log")
        plt.xlabel("K (log scale)")
        plt.ylabel("Lift@K (Precision@K / base rate)")
        plt.title("Triage efficiency (pool): Lift@K vs random baseline")
        plt.legend()
        plt.savefig(os.path.join(out_dir, "Triage_efficiency_pool_lift_k.png"))
        plt.close()

        # -----------------------------
        # Plot 4 (optional): Stage A all-dyads vs Stage A pool (shows effect of triage restriction)
        # -----------------------------
        plt.figure()
        plt.plot(df_A_all["K"], df_A_all["Recall@K"], marker="o", label="Stage A on ALL dyads")
        plt.plot(df_A_pool["K"], df_A_pool["Recall@K"], marker="o", label="Stage A on POOL dyads")
        plt.xscale("log")
        plt.xlabel("K (log scale)")
        plt.ylabel("Recall@K")
        plt.title("Effect of candidate pooling on Stage A Recall@K")
        plt.legend()
        plt.savefig(os.path.join(out_dir, "Effect_of_candidate_pooling_stage_A.png"))
        plt.close()

        # Z1-CHAIN-OF-CUSTODY: RAW -> ANALYTICS link - see
        # analytics_provenance.py / TelegramParser.ChannelAudience/app.py's
        # identical use of it.
        analytics_provenance.write_provenance_manifest(
            out_dir, df, actor="management-app-trigger", operation="analyze",
            source_mode=data_source_mode,
        )

        # Service marker
        with open(os.path.join(out_dir, "done.txt"), "w") as f:
            f.write("analysis complete")

    except Exception as e:
        with open(os.path.join(out_dir, "error.log"), "w") as f:
            f.write(str(e))


# -----------------------------
# REST endpoints
# -----------------------------
async def check_token(api_token: str | None = Header(default=None, alias="ApiToken")) -> None:
    if api_token is None:
        raise HTTPException(status_code=401, detail="Missing ApiToken header")
    if api_token != API_TOKEN:
        raise HTTPException(status_code=403, detail="Invalid ApiToken")

@app.post("/analyze")
async def analyze(background_tasks: BackgroundTasks, input_path: str = None, _: None = Depends(check_token)):
    if input_path is None:
        input_path = os.getenv("DATA_PATH", "data.csv")
    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    out_dir = os.path.join(OUTPUT_DIR, ts)
    background_tasks.add_task(run_analysis, input_path, out_dir)
    analytics_provenance.log_access("analyze_trigger", out_dir, "success")
    return {"status": "started", "output_dir": out_dir}

@app.get("/results")
async def list_results(_: None = Depends(check_token)):
    if not os.path.exists(OUTPUT_DIR):
        analytics_provenance.log_access("list_results", None, "error", "no results")
        return {"status": "no results"}
    runs = sorted(os.listdir(OUTPUT_DIR))
    if not runs:
        analytics_provenance.log_access("list_results", None, "error", "no results")
        return {"status": "no results"}
    latest = os.path.join(OUTPUT_DIR, runs[-1])
    files = os.listdir(latest)
    analytics_provenance.log_access("list_results", runs[-1], "success")
    return {"latest_run": runs[-1], "files": files}

@app.get("/results/{filename}")
async def get_result(filename: str, _: None = Depends(check_token)):
    runs = sorted(os.listdir(OUTPUT_DIR))
    if not runs:
        analytics_provenance.log_access("download_result", filename, "error", "no results")
        return JSONResponse({"error": "no results"}, status_code=404)
    latest = os.path.join(OUTPUT_DIR, runs[-1])
    path = os.path.join(latest, filename)
    if not os.path.exists(path):
        analytics_provenance.log_access("download_result", f"{runs[-1]}/{filename}", "error", "file not found")
        return JSONResponse({"error": "file not found"}, status_code=404)
    analytics_provenance.log_access("download_result", f"{runs[-1]}/{filename}", "success")
    return FileResponse(path)

if __name__=="__main__":
    import uvicorn
    uvicorn.run(app,host="0.0.0.0",port=8000)