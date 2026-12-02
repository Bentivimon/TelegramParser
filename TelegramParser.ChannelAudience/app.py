import os, re, time, uuid, io
from datetime import datetime, timezone
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from scipy import sparse
import networkx as nx
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.decomposition import NMF
from sqlalchemy import create_engine
from fastapi import Depends, FastAPI, BackgroundTasks, Header, HTTPException
from fastapi.responses import FileResponse
import matplotlib
from fastapi.middleware.cors import CORSMiddleware

import analytics_provenance
import analytics_topics
import analytics_transfer

matplotlib.use("Agg")

app = FastAPI()
OUTPUT_DIR = "./srv/telegram_analysis"
# Z1-OFFLINE-FIRST / CORS: this is a server-to-server analytics API (called
# by management-app's run_data_analysis_async(), never from a browser) -
# allow_origins=["*"] + allow_credentials=True was also invalid per the CORS
# spec (browsers ignore a wildcard origin when credentials are allowed).
# ANALYTICS_CORS_ORIGINS (comma-separated) is empty by default, i.e. no
# browser origin is trusted at all; set it only if a real browser-based
# caller is ever added.
_cors_origins = [o.strip() for o in os.getenv("ANALYTICS_CORS_ORIGINS", "").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=bool(_cors_origins),
    allow_methods=["*"],
    allow_headers=["*"],
)
# Z1-SECRETS: read from the environment (see ../.env.example /
# docker-compose.yml), not hardcoded. Shared with Detection's own
# API_TOKEN - both analytics services trust the same token today (no
# per-service distinction yet, same gap as management-app's single-API-key
# model - see docs/security_policy.md).
API_TOKEN = os.environ["ANALYTICS_API_TOKEN"]

def get_pg_connection_string() -> str:
    host = os.getenv("POSTGRES_HOST", "localhost")
    port = os.getenv("POSTGRES_PORT", "5432")
    db   = os.getenv("POSTGRES_DB", "telegram")
    user = os.getenv("POSTGRES_USER", "postgres")
    pwd  = os.getenv("POSTGRES_PASSWORD", "1234qwerty")

    return f"postgresql+psycopg2://{user}:{pwd}@{host}:{port}/{db}"


# --- DB connection ---
conn_str = get_pg_connection_string()
engine = create_engine(conn_str)

UA_STOP = {
"і","й","та","але","або","що","як","де","коли","бо","то","це","ця","цей","ці","мене","тобі","тебе",
"його","її","їх","ми","ви","вони","я","ти","він","вона","воно","нас","вам","нам",
"у","в","на","до","з","із","зі","за","про","для","при","під","над","між","через","після","перед",
"тут","там","сюди","звідти","ось","вже","ще","не","ні","так","ну","ж","же","би","б","аб","чи",
"кожен","кожна","кожні","дуже","більш","менш","майже","тільки","лише","сам","сама","самі",
"тому","тоді","котрий","який","яка","яке","які","коли","поки","хоч","навіть","теж"
}

RU_STOP = {
"и","й","а","но","или","что","как","где","когда","потому","то","это","эта","этот","эти","меня","тебя","тебе",
"его","ее","их","мы","вы","они","я","ты","он","она","оно","нас","вам","нам",
"в","на","у","к","до","с","со","за","про","для","при","под","над","между","через","после","перед",
"тут","там","сюда","оттуда","вот","уже","еще","не","ни","да","ну","ж","же","бы","б","ли",
"каждый","каждая","каждые","очень","больше","меньше","почти","только","лишь","сам","сама","сами",
"поэтому","тогда","который","которого","которая","которое","которые","пока","хоть","даже","тоже"
}

BAD_WORDS = {
"хуй","нахуй","похуй","сука","блять","бля","ебать","ёб","еб","пиздец","пздц","мудак","гандон",
"шлюха","хуев","хер","пидарас","підарас","йоб","йобаний","йобана","йобані"
}

RANDOM_SEED = 42
EVID_TOP_EVENTS = 20
EVID_TOP_USERS = 20
DELTA_HOURS_EVID = 12
PAIRS_PER_USER = 3

def short_text(s, n=180):
    s = str(s).replace("\n", " ").strip()
    return s[:n] + ("..." if len(s) > n else "")

def extract_transfer_evidence(df, topic_labels, transfer_df, bridge_df, topic_keywords,
                              top_events=20, top_users=20, delta_hours=12, pairs_per_user=3):
    if len(transfer_df) == 0 or len(bridge_df) == 0:
        return pd.DataFrame()

    d = df[["ChannelUserName","SenderId","CommentDate","CommentId","CommentText"]].copy()
    d["CommentDate"] = pd.to_datetime(d["CommentDate"], utc=True, errors="coerce")
    d = d.dropna(subset=["CommentDate","SenderId","ChannelUserName"])
    d["SenderId"] = d["SenderId"].astype(str)
    d["topic"] = topic_labels

    evidence_rows = []
    events = transfer_df.sort_values(["corr","lag_hours"], ascending=[False, True]).head(top_events)

    for _, ev in events.iterrows():
        lead = ev["lead_channel"]
        follow = ev["follow_channel"]
        tpc = int(ev["topic_id"])
        lag = int(ev["lag_hours"])
        corr = float(ev["corr"])
        kw = topic_keywords[tpc] if tpc < len(topic_keywords) else ""

        cand = bridge_df[
            (bridge_df["lead_channel"] == lead) &
            (bridge_df["follow_channel"] == follow) &
            (bridge_df["topic_id"] == tpc) &
            (bridge_df["lag_hours"] == lag)
        ].copy()
        if len(cand) == 0:
            continue

        cand = cand.sort_values(["matches"], ascending=False).head(top_users)
        user_list = cand["SenderId"].astype(str).tolist()

        lead_msgs = d[(d["ChannelUserName"] == lead) & (d["topic"] == tpc) & (d["SenderId"].isin(user_list))].copy()
        follow_msgs = d[(d["ChannelUserName"] == follow) & (d["topic"] == tpc) & (d["SenderId"].isin(user_list))].copy()
        if len(lead_msgs) == 0 or len(follow_msgs) == 0:
            continue

        follow_msgs = follow_msgs.rename(columns={
            "CommentDate":"follow_time",
            "CommentId":"follow_comment_id",
            "CommentText":"follow_text"
        })

        lead_msgs["target_time"] = lead_msgs["CommentDate"] + pd.Timedelta(hours=lag)

        # global sort for merge_asof
        lead_msgs = lead_msgs.sort_values(["target_time","SenderId"]).reset_index(drop=True)
        follow_msgs = follow_msgs.sort_values(["follow_time","SenderId"]).reset_index(drop=True)

        m = pd.merge_asof(
            lead_msgs,
            follow_msgs[["SenderId","follow_time","follow_comment_id","follow_text"]],
            left_on="target_time",
            right_on="follow_time",
            by="SenderId",
            tolerance=pd.Timedelta(hours=delta_hours),
            direction="forward",   # ONLY after target_time
            allow_exact_matches=True
        )

        m = m.dropna(subset=["follow_time"])
        if len(m) == 0:
            continue

        # keep up to K pairs per user (instead of only 1)
        m = (m.sort_values(["SenderId","CommentDate"])
               .groupby("SenderId", as_index=False)
               .head(pairs_per_user))

        for _, r in m.iterrows():
            evidence_rows.append({
                "lead_channel": lead,
                "follow_channel": follow,
                "topic_id": tpc,
                "topic_keywords": kw,
                "corr": corr,
                "lag_hours": lag,
                "delta_hours": delta_hours,
                "SenderId": str(r["SenderId"]),
                "lead_time": r["CommentDate"],
                "lead_comment_id": r["CommentId"],
                "lead_text": short_text(r["CommentText"], 220),
                "follow_time": r["follow_time"],
                "follow_comment_id": r["follow_comment_id"],
                "follow_text": short_text(r["follow_text"], 220),
            })

    out = pd.DataFrame(evidence_rows)
    if len(out):
        out = out.drop_duplicates(subset=["SenderId","lead_comment_id","follow_comment_id"])
    return out

def tokenize_ua_ru(text: str):
    TOKEN_RE = re.compile(r"[a-zа-яіїєґё]+", flags=re.IGNORECASE)
    text = str(text).lower()
    text = re.sub(r"http\S+|www\.\S+", " ", text)
    toks = TOKEN_RE.findall(text)
    out = []
    for t in toks:
        if len(t) < 3:
            continue
        if t in UA_STOP or t in RU_STOP:
            continue
        if t in BAD_WORDS:
            continue
        out.append(t)
    return out

def _postprocess_comments_df(df: pd.DataFrame) -> pd.DataFrame:
    """Shared cleanup for a raw Comments-shaped dataframe, regardless of
    whether it came straight from Postgres (load_data_from_pg()) or from a
    decrypted Z1-OFFLINE-DMZ transfer file (load_data()) - both paths must
    produce an identical shape for the rest of run_analysis() to not care
    which one was used."""
    required = {"ChannelUserName","PostId","CommentId","CommentDate","CommentText","SenderId"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Missing columns in DB: {missing}")

    df["CommentDate"] = pd.to_datetime(df["CommentDate"], utc=True, errors="coerce")
    df = df.dropna(subset=["CommentDate","SenderId","ChannelUserName","CommentText"]).copy()
    df["SenderId"] = df["SenderId"].astype(str)
    df["ChannelUserName"] = df["ChannelUserName"].astype(str)
    df["PostId"] = df["PostId"].astype(str)
    df["thread_id"] = df["ChannelUserName"] + "::" + df["PostId"]
    return df

def load_data_from_pg() -> pd.DataFrame:
    query = """
    SELECT "Id","ChannelUserName","PostId","CommentId","CommentDate","CommentText","SenderId","Country","CollectionId"
    FROM "Comments";
    """  # CollectionId included so write_provenance_manifest() can link this
    # run's output back to the collection run(s) that produced the data
    # (Z1-CHAIN-OF-CUSTODY's RAW -> ANALYTICS link - see analytics_provenance.py).
    # Id included so analytics_topics.write_topic_assignments() can point
    # "Comments"."TopicId" at the exact row this topic label came from.
    df = pd.read_sql(query, engine)
    return _postprocess_comments_df(df)

def load_data(input_path: str | None = None) -> tuple[pd.DataFrame, str]:
    """Z1-OFFLINE-DMZ: if input_path is a transfer file written by
    TelegramParser.ServerPy/analytics_transfer.py (management-app),
    decrypt and read it instead of querying Postgres directly - this is
    what lets this service run with no network route to the collection
    tier at all (see docker-compose.yml's analytics_net /
    docs/security_policy.md's "Offline-first / DMZ separation"). A plain
    (unencrypted) CSV at input_path is also accepted, read as-is, for
    local/manual use without the transfer mechanism. With no input_path
    (or a path that doesn't exist), falls back to load_data_from_pg() -
    the original behaviour, for any deployment that hasn't adopted the
    DMZ network split yet.

    Returns (df, mode) where mode is "transfer" | "csv" | "postgres", so
    callers (run_analysis()) can record which path was actually used -
    same spirit as CommentsRepository.search()'s "indexed"/"fallback"
    mode reporting.
    """
    if input_path and os.path.exists(input_path):
        if analytics_transfer.is_encrypted_transfer_file(input_path):
            plaintext = analytics_transfer.read_snapshot_bytes(input_path)
            df = pd.read_csv(io.BytesIO(plaintext))
            mode = "transfer"
        else:
            df = pd.read_csv(input_path)
            mode = "csv"
        return _postprocess_comments_df(df), mode
    return load_data_from_pg(), "postgres"

def build_channel_topic_timeseries(df: pd.DataFrame, topic: np.ndarray, freq: str = "h"):
    d = df[["ChannelUserName", "CommentDate", "SenderId"]].copy()
    d["topic"] = topic
    d["t"] = d["CommentDate"].dt.floor(freq)

    channels = d["ChannelUserName"].unique()
    times = pd.date_range(d["t"].min(), d["t"].max(), freq=freq, tz="UTC")

    k = int(d["topic"].max()) + 1
    time_idx = {t: i for i, t in enumerate(times)}
    series = {c: np.zeros((len(times), k), dtype=np.float32) for c in channels}

    grp = d.groupby(["ChannelUserName", "t", "topic"]).size().rename("cnt").reset_index()
    for _, r in grp.iterrows():
        series[r["ChannelUserName"]][time_idx[r["t"]], int(r["topic"])] = r["cnt"]

    return series, times

def best_lag_corr(x, y, max_lag=24):
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    if x.std() == 0 or y.std() == 0:
        return None

    x = (x - x.mean()) / x.std()
    y = (y - y.mean()) / y.std()

    best_corr, best_lag = -1e9, 0
    for lag in range(-max_lag, max_lag + 1):
        if lag < 0:
            a, b = x[-lag:], y[: len(y) + lag]
        elif lag > 0:
            a, b = x[:-lag], y[lag:]
        else:
            a, b = x, y

        if len(a) < 6:
            continue

        corr = float(np.dot(a, b) / len(a))
        if corr > best_corr:
            best_corr, best_lag = corr, lag

    return best_corr, best_lag

# --- допоміжні функції ---
def build_sparse_biadj(df, row_col, col_col, binary=True):
    grp = df.groupby([row_col, col_col]).size().reset_index(name="w")
    row_labels = grp[row_col].unique()
    col_labels = grp[col_col].unique()
    r_index = {v: i for i, v in enumerate(row_labels)}
    c_index = {v: i for i, v in enumerate(col_labels)}
    rows = grp[row_col].map(r_index).to_numpy()
    cols = grp[col_col].map(c_index).to_numpy()
    data = grp["w"].astype(np.float32).to_numpy()
    M = sparse.csr_matrix((data, (rows, cols)), shape=(len(row_labels), len(col_labels)))
    if binary:
        M.data[:] = 1.0
    return M, row_labels, col_labels

def channel_overlap_metrics(df):
    B, users, chans = build_sparse_biadj(df, "SenderId", "ChannelUserName", binary=True)
    O = (B.T @ B).tocoo()
    chan_size = np.asarray(B.sum(axis=0)).ravel()
    rows = []
    for i, j, v in zip(O.row, O.col, O.data):
        if i >= j: continue
        inter = int(v)
        union = int(chan_size[i] + chan_size[j] - inter)
        jacc = inter / union if union else 0.0
        rows.append((chans[i], chans[j], inter, union, jacc))
    return pd.DataFrame(rows, columns=["channel_a","channel_b","overlap_users","union_users","jaccard"])

def project_user_user_from_user_thread(df, min_shared_threads=3, max_edges=300000):
    B_ut, users, threads = build_sparse_biadj(df, "SenderId", "thread_id", binary=True)
    UU = (B_ut @ B_ut.T).tocsr()
    UU.setdiag(0); UU.eliminate_zeros()
    coo = UU.tocoo()
    mask = (coo.row < coo.col) & (coo.data >= min_shared_threads)
    rr, cc, ww = coo.row[mask], coo.col[mask], coo.data[mask]
    if len(ww) > max_edges:
        idx = np.argpartition(ww, -max_edges)[-max_edges:]
        rr, cc, ww = rr[idx], cc[idx], ww[idx]
    G = nx.Graph()
    G.add_nodes_from(range(len(users)))
    for r,c,w in zip(rr,cc,ww):
        G.add_edge(int(r), int(c), weight=float(w))
    return G, users, threads, B_ut

def louvain_communities(G, seed=42):
    from networkx.algorithms.community import louvain_communities
    H = G.subgraph([n for n,d in G.degree() if d>0]).copy()
    if H.number_of_nodes()==0: return [],{}
    comms = louvain_communities(H, weight="weight", seed=seed)
    node2com = {}
    for cid, com in enumerate(comms):
        for n in com: node2com[n]=cid
    return comms, node2com

def centralities(G, sample_k=250, seed=42):
    deg = dict(G.degree(weight="weight"))
    if G.number_of_edges()==0:
        return deg,{n:0.0 for n in G.nodes()}
    nodes=list(G.nodes()); k=min(sample_k,len(nodes))
    rng=np.random.default_rng(seed)
    sources=rng.choice(nodes,size=k,replace=False).tolist()
    btw=nx.betweenness_centrality_subset(G,sources=sources,targets=nodes,normalized=True,weight="weight")
    return deg,btw

def find_transfer_events(series, top_words, min_corr=0.55, max_lag=24):
    channels = list(series.keys())
    if not channels:
        return pd.DataFrame()

    k = series[channels[0]].shape[1]
    rows = []

    for i, a in enumerate(channels):
        for b in channels[i + 1 :]:
            for tpc in range(k):
                res = best_lag_corr(series[a][:, tpc], series[b][:, tpc], max_lag=max_lag)
                if res is None:
                    continue
                corr, lag = res
                if corr < min_corr or lag == 0:
                    continue

                lead = a if lag > 0 else b
                follow = b if lag > 0 else a

                rows.append(
                    {
                        "lead_channel": lead,
                        "follow_channel": follow,
                        "topic_id": tpc,
                        "topic_keywords": top_words[tpc] if top_words else "",
                        "lag_hours": abs(int(lag)),
                        "corr": float(corr),
                    }
                )

    out = pd.DataFrame(rows)
    return out.sort_values(["corr", "lag_hours"], ascending=[False, True]) if len(out) else out

def topic_model_nmf_better(df: pd.DataFrame, n_topics: int = 10, min_df: int = 5, max_features: int = 20000):
    vec = TfidfVectorizer(
        tokenizer=tokenize_ua_ru,
        preprocessor=None,
        token_pattern=None,     # важливо, бо є кастомний tokenizer
        lowercase=False,
        min_df=min_df,
        max_features=max_features,
        ngram_range=(1, 2),
        sublinear_tf=True
    )
    X = vec.fit_transform(df["CommentText"].astype(str))

    nmf = NMF(
        n_components=n_topics,
        random_state=RANDOM_SEED,
        init="nndsvda",
        max_iter=400,
    )
    W = nmf.fit_transform(X)
    H = nmf.components_

    vocab = np.array(vec.get_feature_names_out())
    top_words = []
    for t in range(n_topics):
        idx = np.argsort(H[t])[::-1][:12]
        top_words.append(", ".join(vocab[idx]))

    topic_labels = W.argmax(axis=1)
    return topic_labels, top_words

def bridge_users_for_event(df, topic_labels, lead, follow, topic_id, lag_hours, delta_hours=12):
    d = df[["ChannelUserName","SenderId","CommentDate","CommentId"]].copy()
    d["CommentDate"] = pd.to_datetime(d["CommentDate"], utc=True, errors="coerce")
    d = d.dropna(subset=["CommentDate","SenderId","ChannelUserName"])
    d["SenderId"] = d["SenderId"].astype(str)
    d["topic"] = topic_labels

    lead_df = d[(d["ChannelUserName"] == lead) & (d["topic"] == int(topic_id))].copy()
    follow_df = d[(d["ChannelUserName"] == follow) & (d["topic"] == int(topic_id))].copy()
    if len(lead_df) == 0 or len(follow_df) == 0:
        return pd.DataFrame(columns=["SenderId","matches","first_lead","first_follow"])

    follow_df = follow_df.rename(columns={"CommentDate":"follow_time"})
    lead_df["target_time"] = lead_df["CommentDate"] + pd.Timedelta(hours=int(lag_hours))

    # merge_asof requires global sort by keys
    lead_df = lead_df.sort_values(["target_time","SenderId"]).reset_index(drop=True)
    follow_df = follow_df.sort_values(["follow_time","SenderId"]).reset_index(drop=True)

    # forward = only follow messages AFTER target_time (better “transfer” semantics)
    m = pd.merge_asof(
        lead_df,
        follow_df[["SenderId","follow_time","CommentId"]],
        left_on="target_time",
        right_on="follow_time",
        by="SenderId",
        tolerance=pd.Timedelta(hours=delta_hours),
        direction="forward",
        allow_exact_matches=True
    )

    m = m.dropna(subset=["follow_time"])
    if len(m) == 0:
        return pd.DataFrame(columns=["SenderId","matches","first_lead","first_follow"])

    out = (m.groupby("SenderId", as_index=False)
             .agg(matches=("follow_time","size"),
                  first_lead=("CommentDate","min"),
                  first_follow=("follow_time","min"))
             .sort_values(["matches"], ascending=False))
    return out

# --- основний пайплайн ---
def run_analysis(folder: str, input_path: str | None = None):
    os.makedirs(folder, exist_ok=True)
    try:
        df, data_source_mode = load_data(input_path)

        # Overlaps
        overlaps_df = channel_overlap_metrics(df)
        overlaps_df.to_csv(f"{folder}/channel_overlaps.csv", index=False)
        fig, ax = plt.subplots()
        overlaps_df["jaccard"].plot(kind="bar", ax=ax)
        fig.savefig(f"{folder}/overlaps.png")
        plt.close(fig)

        # U-U graph + brokers
        Guu, user_labels, thread_labels, B_ut = project_user_user_from_user_thread(df)
        comms, node2com = louvain_communities(Guu)
        deg, btw = centralities(Guu)

        idx2user = {i: user_labels[i] for i in range(len(user_labels))}
        rows = []
        chan_counts = df.groupby("SenderId")["ChannelUserName"].nunique()
        thread_counts = df.groupby("SenderId")["thread_id"].nunique()

        for idx in range(len(user_labels)):
            uid = idx2user[idx]
            rows.append({
                "SenderId": uid,
                "channels_n": int(chan_counts.get(uid, 0)),
                "threads_n": int(thread_counts.get(uid, 0)),
                "deg_w": float(deg.get(idx, 0.0)),
                "betweenness_approx": float(btw.get(idx, 0.0)),
                "community_id": int(node2com.get(idx, -1)),
            })

        brokers_df = pd.DataFrame(rows)
        brokers_df = brokers_df[brokers_df["deg_w"] > 0].copy()
        brokers_df["broker_score"] = (
                np.log1p(brokers_df["channels_n"]) *
                np.log1p(brokers_df["threads_n"]) *
                (brokers_df["betweenness_approx"] + 1e-12)
        )
        brokers_df = brokers_df.sort_values(
            ["channels_n", "broker_score", "deg_w"],
            ascending=[False, False, False],
        )

        brokers_df.to_csv(f"{folder}/user_brokers.csv", index=False)

        # Topics + transfers
        analysis_run_id = str(uuid.uuid4())
        topic2, topic_keywords2 = topic_model_nmf_better(df)
        topics_df2 = pd.DataFrame({"topic_id": range(len(topic_keywords2)), "keywords": topic_keywords2})
        topics_df2.to_csv(f"{folder}/topics_better.csv", index=False)
        # Z3 TF-IDF/NMF persistence (checklist Z3's "keywords/topics" line -
        # see analytics_topics.py's module docstring). Best-effort: logs and
        # continues if sql/migrations/0005_topics.sql hasn't been applied.
        analytics_topics.write_topic_assignments_file(
            folder, df, topic2, topic_keywords2,
            analysis_run_id=analysis_run_id,
            created_utc_iso=datetime.now(timezone.utc).isoformat(),
        )
        series, times = build_channel_topic_timeseries(df, topic2)
        transfer_df = find_transfer_events(series, topic_keywords2)
        transfer_df.to_csv(f"{folder}/narrative_transfer_events.csv", index=False)

        # Bridge users
        bridge_rows = []
        for _, ev in transfer_df.head(40).iterrows():
            lead, follow, tpc, lag, corr = ev["lead_channel"], ev["follow_channel"], int(ev["topic_id"]), int(
                ev["lag_hours"]), float(ev["corr"])
            bu = bridge_users_for_event(df, topic2, lead, follow, tpc, lag, delta_hours=12)
            if len(bu) == 0: continue
            bu = bu.head(30).copy()
            bu["lead_channel"] = lead
            bu["follow_channel"] = follow
            bu["topic_id"] = tpc
            bu["lag_hours"] = lag
            bu["corr"] = corr
            bu["topic_keywords"] = topic_keywords2[tpc] if tpc < len(topic_keywords2) else ""
            bridge_rows.append(bu)
        bridge_df = pd.concat(bridge_rows, ignore_index=True) if bridge_rows else pd.DataFrame()
        bridge_df.to_csv(f"{folder}/bridge_users_per_transfer.csv", index=False)

        # Evidence
        evidence_df = extract_transfer_evidence(
            df=df,
            topic_labels=topic2,
            transfer_df=transfer_df,
            bridge_df=bridge_df,
            topic_keywords=topic_keywords2,
            top_events=EVID_TOP_EVENTS,
            top_users=EVID_TOP_USERS,
            delta_hours=DELTA_HOURS_EVID,
            pairs_per_user=PAIRS_PER_USER
        )
        evidence_df.to_csv(f"{folder}/transfer_evidence.csv", index=False)

        # Transfer graph
        if len(transfer_df) > 0:
            agg = (transfer_df.groupby(["lead_channel", "follow_channel"])
                   .agg(corr_max=("corr", "max"),
                        lag_min=("lag_hours", "min"),
                        events=("corr", "size"))
                   .reset_index())

            Gt = nx.DiGraph()
            for _, r in agg.iterrows():
                Gt.add_edge(r["lead_channel"], r["follow_channel"],
                            corr=float(r["corr_max"]),
                            lag=int(r["lag_min"]),
                            events=int(r["events"]))

            pos = nx.spring_layout(Gt, seed=42)
            plt.figure()
            nx.draw_networkx_nodes(Gt, pos, node_size=800)
            nx.draw_networkx_labels(Gt, pos)
            nx.draw_networkx_edges(Gt, pos, arrows=True, arrowstyle="-|>")
            el = {(u, v): f"corr={d['corr']:.2f}\nlag={d['lag']}h\nn={d['events']}"
                  for u, v, d in Gt.edges(data=True)}
            nx.draw_networkx_edge_labels(Gt, pos, edge_labels=el, font_size=8)
            plt.title("Transfer graph (lead → follow) aggregated")
            plt.axis("off")
            plt.tight_layout()
            plt.savefig(f"{folder}/transfer_graph.png")
            plt.close()

        analytics_provenance.write_provenance_manifest(
            folder, df, actor="management-app-trigger", operation="analyze", run_id=analysis_run_id,
            source_mode=data_source_mode,
        )

        with open(f"{folder}/done.txt", "w") as f:
            f.write("finished")
    except Exception as e:
        with open(f"{folder}/error.log", "w") as f:
            f.write(str(e))
        raise


# --- REST endpoints ---
# Z1-RBAC-ish / previously dead code: check_token() existed but was never
# actually applied to any route below (see SECURITY.md's known-gaps list
# before this fix) - it is now a real FastAPI dependency, reading the
# ApiToken header itself instead of relying on a caller to pass it in.
async def check_token(api_token: str | None = Header(default=None, alias="ApiToken")) -> None:
    if api_token is None:
        raise HTTPException(status_code=401, detail="Missing ApiToken header")
    if api_token != API_TOKEN:
        raise HTTPException(status_code=403, detail="Invalid ApiToken")

@app.post("/analyze")
def analyze(background_tasks: BackgroundTasks, input_path: str | None = None,
            _: None = Depends(check_token)):
    # Z1-OFFLINE-DMZ: input_path, when given, is a transfer file written by
    # TelegramParser.ServerPy/analytics_transfer.py (management-app) under
    # the shared ANALYTICS_TRANSFER_ROOT mount - see load_data() above and
    # docker-compose.yml's analytics_net. With no input_path, falls back to
    # querying Postgres directly, as before this feature existed.
    folder_name=str(int(time.time()))
    folder_path=os.path.join(OUTPUT_DIR,folder_name)
    background_tasks.add_task(run_analysis,folder_path,input_path)
    analytics_provenance.log_access("analyze_trigger", folder_name, "success")
    return {"folder":folder_name,"status":"queued"}

@app.get("/results")
def list_latest_results(_: None = Depends(check_token)):
    folders=sorted(os.listdir(OUTPUT_DIR))
    if not folders:
        analytics_provenance.log_access("list_results", None, "error", "no results yet")
        return {"error":"no results yet"}
    latest=folders[-1]; path=os.path.join(OUTPUT_DIR,latest)
    analytics_provenance.log_access("list_results", latest, "success")
    return {"folder":latest,"files":os.listdir(path)}

@app.get("/results/{filename}")
def get_file(filename: str, _: None = Depends(check_token)):
    folders=sorted(os.listdir(OUTPUT_DIR))
    if not folders:
        analytics_provenance.log_access("download_result", filename, "error", "no results yet")
        return {"error":"no results yet"}
    latest=folders[-1]; path=os.path.join(OUTPUT_DIR,latest,filename)
    if os.path.exists(path):
        analytics_provenance.log_access("download_result", f"{latest}/{filename}", "success")
        return FileResponse(path)
    analytics_provenance.log_access("download_result", f"{latest}/{filename}", "error", "file not found")
    return {"error":"file not found"}

if __name__=="__main__":
    import uvicorn
    uvicorn.run(app,host="0.0.0.0",port=8000)
