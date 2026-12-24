"""
FastAPI layer around the Cross-League Performance Translation Model.

Design principle: this file NEVER re-implements ML logic. It only
imports and calls src/predict.py, src/pipeline.py etc. The model
code stays exactly as-is; this is pure plumbing (validation, auth,
routing, error translation).

Run:
  uvicorn api.main:app --reload --port 8000
Docs:
  http://localhost:8000/docs
"""

import os
import logging
import json
import sys
import subprocess
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, HTTPException, Depends, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.utils import load_config, resolve_path
from src.predict import predict_player

from api.schemas import PredictRequest, PredictResponse, Token, PlayerSummary, TeamSummary
from api.auth import authenticate_user, create_access_token, get_current_user, require_admin
from db.session import get_db
from db.models import Player

app = FastAPI(
    title="Cross-League Performance Translation API",
    description="Predicts how a football player's stats translate across leagues.",
    version="1.0.0",
    docs_url=None if os.getenv("APP_ENV") == "production" else "/docs",
    redoc_url=None if os.getenv("APP_ENV") == "production" else "/redoc",
    openapi_url=None if os.getenv("APP_ENV") == "production" else "/openapi.json",
)

# Loosen for local dev; tighten allow_origins before deploying.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[] if os.getenv("APP_ENV") == "production" else [origin.strip() for origin in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if origin.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)

_cfg = load_config()


@app.get("/health")
def health():
    return {"status": "ok"}


# ── Auth ──────────────────────────────────────────────────────────────────

@app.post("/auth/login", response_model=Token)
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    if os.getenv("APP_ENV") == "production":
        from api.throttle import login_throttle
        login_throttle.check(form_data.username)
    role = authenticate_user(form_data.username, form_data.password, db=db)
    if not role:
        raise HTTPException(status_code=401, detail="Incorrect username or password")
    token = create_access_token(form_data.username, role)
    return Token(access_token=token)


# ── Reference data (backed by Postgres) ──────────────────────────────────

@app.get("/leagues")
def list_leagues(
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        db_leagues = db.query(Player.league).distinct().all()
        leagues = [r[0] for r in db_leagues]
        if leagues:
            return {lg: _cfg["league_strength"].get(lg, 1.0) for lg in leagues}
    except Exception:
        pass
    return _cfg["league_strength"]


@app.get("/teams", response_model=list[TeamSummary])
def list_teams(
    league: str | None = None,
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        from db.models import Team, League
        q = db.query(Team, League).join(League, Team.league_id == League.league_id)
        if league:
            q = q.filter(League.league_name == league)
        teams = q.all()
        if teams:
            return [
                TeamSummary(
                    team=t.Team.team_name,
                    league=t.League.league_name,
                    team_strength_ratio=t.Team.team_strength_ratio or 1.0,
                )
                for t in teams
            ]
    except Exception:
        pass

    # Fallback to feature_dataset.csv
    try:
        feat_path = resolve_path(_cfg, "processed_data", "feature_dataset.csv")
        if feat_path.exists():
            df = pd.read_csv(feat_path)
            if "team" in df.columns and "league" in df.columns:
                sub = df
                if league:
                    sub = df[df["league"].str.lower() == league.lower()]
                grouped = (
                    sub.groupby(["team", "league"])["team_strength_ratio"]
                    .mean()
                    .reset_index()
                )
                return [
                    TeamSummary(
                        team=r["team"],
                        league=r["league"],
                        team_strength_ratio=round(float(r["team_strength_ratio"]), 3)
                        if "team_strength_ratio" in r and not pd.isna(r["team_strength_ratio"])
                        else 1.0,
                    )
                    for _, r in grouped.iterrows()
                ]
    except Exception:
        pass

    return []


@app.get("/players", response_model=list[PlayerSummary])
def list_players(
    league: str | None = None,
    search: str | None = Query(None, max_length=255),
    leaders: bool = False,
    limit: int = Query(50, ge=1, le=200),
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    from api.catalog import search_profiles
    from db.models import League
    try:
        results = search_profiles(_cfg, search, league, limit, leaders)
    except FileNotFoundError:
        raise HTTPException(status_code=503, detail="Player profiles are unavailable")
    if not results:
        return []
    # Only offer profiles with a unique reference for the mandatory audit.
    from collections import Counter
    keys = Counter(db.query(Player.player_name, League.league_name)
                   .join(League, Player.league_id == League.league_id)
                   .filter(Player.player_name.in_([r["player"] for r in results])).all())
    return [r for r in results if keys[(r["player"], r["league"])] == 1]


# ── Prediction ────────────────────────────────────────────────────────────

@app.post("/predict", response_model=PredictResponse)
def predict(
    req: PredictRequest,
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    source_league = req.source_league

    # Validate leagues are in our supported set
    valid_leagues = set(_cfg.get("league_strength", {}).keys())
    if valid_leagues:
        for league_name, league_label in [(value, label) for value, label in [(source_league, "Source"), (req.target_league, "Target")] if value]:
            canon = league_name.strip()
            if canon not in valid_leagues and canon.lower() not in {v.lower() for v in valid_leagues}:
                valid_list = ", ".join(f"'{v}'" for v in sorted(valid_leagues))
                raise HTTPException(
                    status_code=400,
                    detail=f"{league_label} league '{league_name}' is not recognized. Valid Big 5 leagues: {valid_list}."
                )

    try:
        result = predict_player(
            req.player,
            source_league,
            req.target_league,
            target_team=req.target_team,
            cfg=_cfg,
            source_season=req.source_season,
        )
    except ValueError as e:
        # Strictly reject invalid players/leagues/teams with human-readable 400 error
        raise HTTPException(status_code=400, detail=str(e))
    except KeyError as e:
        raise HTTPException(status_code=400, detail=f"Invalid configuration key: {e}")
    except FileNotFoundError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except Exception:
        logging.exception("Prediction engine failed")
        raise HTTPException(status_code=500, detail="Prediction engine unavailable")

    # Audit log prediction to TransferPrediction table
    try:
        from db.models import League, TransferPrediction
        src_lg = db.query(League).filter(League.league_name == result.get("source_league", source_league)).first()
        tgt_lg = db.query(League).filter(League.league_name == result.get("target_league", req.target_league)).first()
        player_obj = db.query(Player).filter(
            Player.player_name == result.get("player", req.player),
            Player.league_id == src_lg.league_id).one_or_none() if src_lg else None

        if not (player_obj and src_lg and tgt_lg):
            raise ValueError("Missing reference records for prediction audit")
        if player_obj and src_lg and tgt_lg:
            pred_record = TransferPrediction(
                player_id=player_obj.player_id,
                user_id=user["user_id"],
                club_id=user["club_id"],
                model_release_id=result.get("model_release_id"),
                source_season=result.get("source_season"),
                prediction_payload=json.dumps(result),
                source_league_id=src_lg.league_id,
                target_league_id=tgt_lg.league_id,
                projected_goals_p90=result.get("projected_goals_p90"),
                projected_assists_p90=result.get("projected_assists_p90"),
                projected_xg_p90=result.get("projected_xg_p90"),
                ci_low_goals=result.get("ci_low_goals"),
                ci_high_goals=result.get("ci_high_goals"),
                adaptation_score_pct=result.get("adaptation_score_pct"),
                risk_score_pct=result.get("risk_score_pct"),
            )
            db.add(pred_record)
            db.commit()
    except Exception:
        db.rollback()
        logging.exception("Prediction audit failed")
        raise HTTPException(status_code=503, detail="Prediction could not be recorded; please retry")

    return result


# ── Admin: trigger retrain ────────────────────────────────────────────────

@app.post("/admin/retrain")
def retrain(user: dict = Depends(require_admin)):
    """Kicks off the training phase of the pipeline. Runs synchronously —
    for a real deployment, push this to a background task queue (Celery/RQ)
    instead of blocking the request."""
    if os.getenv("ENABLE_ADMIN_RETRAIN") != "true":
        raise HTTPException(status_code=403, detail="Retraining is disabled on this deployment")
    result = subprocess.run(
        [sys.executable, "-m", "src.pipeline", "--phase", "train"],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        timeout=1800,
    )
    if result.returncode != 0:
        raise HTTPException(status_code=500, detail=f"Retrain failed: {result.stderr[-2000:]}")
    return {"status": "retrain complete", "log_tail": result.stdout[-1000:]}


# ── System Info, Benchmarks & Prediction History ───────────────────────────

@app.get("/system/info")
def system_info(db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    """Provides live system metrics, model accuracy benchmarks, and DB record counts."""
    import json
    metrics_path = PROJECT_ROOT / "evaluation" / "metrics.json"

    metrics = {}
    if metrics_path.exists():
        try:
            with open(metrics_path, "r", encoding="utf-8") as f:
                metrics = json.load(f)
        except Exception:
            pass

    if metrics.get("protocol") != "chronological_player_disjoint_v1":
        metrics = {"status": "unvalidated_legacy_metrics", "serving_model_validated": False}

    player_count = 0
    team_count = 0
    prediction_count = 0
    try:
        from db.models import Player, Team, TransferPrediction
        player_count = db.query(Player).count()
        team_count = db.query(Team).count()
        prediction_count = db.query(TransferPrediction).filter(TransferPrediction.club_id == user["club_id"]).count()
    except Exception:
        pass

    from src.models.release import load_active
    try:
        active = load_active(_cfg)
        serving_release = {"release_id": active['release_id'], **active['report']}
    except FileNotFoundError:
        serving_release = {"status": "unavailable"}
    return {
        "serving_release": serving_release,
        "status": "online",
        "engine": "Qualified transfer HistGradientBoosting (limited pilot)",
        "player_count": player_count,
        "team_count": team_count,
        "prediction_count": prediction_count,
        "metrics": metrics,
        "adaptation_metrics": {"status": "legacy_unvalidated", "serving_model_validated": False},
        "leagues": _cfg.get("league_strength", {})
    }


@app.get("/benchmarks")
def get_benchmarks(limit: int = Query(20, ge=1, le=200), user: dict = Depends(get_current_user)):
    """Returns verified historical cross-league backtest evaluations from evaluation/backtest_report.csv."""
    backtest_path = PROJECT_ROOT / "evaluation" / "backtest_report.csv"
    if backtest_path.exists():
        try:
            df = pd.read_csv(backtest_path)
            sub = df[(df["target"] == "goals_p90") & (df["model"] == "transfer_candidate")].head(limit)
            return [
                {
                    "player": r["player"],
                    "target": r["target"],
                    "actual": round(float(r["actual"]), 3),
                    "predicted": round(float(r["predicted"]), 3),
                    "error": round(float(r["error"]), 3),
                    "model": r["model"]
                }
                for _, r in sub.iterrows()
            ]
        except Exception:
            pass
    return []


@app.get("/transfers/test-set")
def get_test_set_transfers(search: str | None = None, limit: int = Query(100, ge=1, le=200), user: dict = Depends(get_current_user)):
    """
    Returns 2026/2027 season transfers from the empirical test set (transfers_2026_2027_test_set.csv),
    including marquee future transfers like Yan Diomandé (RB Leipzig -> Real Madrid).
    """
    test_path = PROJECT_ROOT / "data_T5" / "transfers_2026_2027_test_set.csv"
    if not test_path.exists():
        return []

    try:
        df = pd.read_csv(test_path)
        if search and search.strip():
            kw = search.strip().lower()
            mask = (
                df["player"].astype(str).str.lower().str.contains(kw)
                | df["moving_from"].astype(str).str.lower().str.contains(kw)
                | df["moving_to"].astype(str).str.lower().str.contains(kw)
            )
            df = df[mask]

        records = []
        for _, r in df.head(limit).iterrows():
            def _flt(val, default=0.0):
                try:
                    v = float(val)
                    return default if pd.isna(v) else round(v, 3)
                except Exception:
                    return default

            records.append({
                "player": str(r.get("player", "")),
                "moving_from": str(r.get("moving_from", "")),
                "moving_to": str(r.get("moving_to", "")),
                "source_league": str(r.get("source_league", "")),
                "target_league": str(r.get("target_league", "")),
                "position": str(r.get("position", "")),
                "age": str(r.get("age", "")).split("-")[0] if pd.notna(r.get("age")) else "22",
                "fee": str(r.get("fee", "Undisclosed")),
                "date": str(r.get("date", "Summer 2026")),
                "season": str(r.get("season", "2026-2027")),
                "goals_p90": _flt(r.get("goals_p90")),
                "assists_p90": _flt(r.get("assists_p90")),
                "xg_p90": _flt(r.get("xg_p90")),
                "prog_passes_p90": _flt(r.get("prog_passes_p90")),
            })
        return records
    except Exception:
        return []


@app.get("/predictions/history")
def prediction_history(limit: int = Query(10, ge=1, le=200), db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    """Fetches recent transfer prediction audits from the database."""
    try:
        from db.models import TransferPrediction, Player, League
        records = (
            db.query(TransferPrediction, Player, League)
            .join(Player, TransferPrediction.player_id == Player.player_id)
            .join(League, TransferPrediction.target_league_id == League.league_id)
            .filter(TransferPrediction.club_id == user["club_id"])
            .order_by(TransferPrediction.created_at.desc(), TransferPrediction.prediction_id.desc())
            .limit(limit)
            .all()
        )
        return [
            {
                "prediction_id": r.TransferPrediction.prediction_id,
                "forecast": saved_forecast(r.TransferPrediction.prediction_payload),
                "model_release_id": r.TransferPrediction.model_release_id,
                "source_season": r.TransferPrediction.source_season,
                "player": r.Player.player_name,
                "target_league": r.League.league_name,
                "projected_goals_p90": r.TransferPrediction.projected_goals_p90,
                "projected_assists_p90": r.TransferPrediction.projected_assists_p90,
                "projected_xg_p90": r.TransferPrediction.projected_xg_p90,
                "ci_low_goals": r.TransferPrediction.ci_low_goals,
                "ci_high_goals": r.TransferPrediction.ci_high_goals,
                "adaptation_score_pct": r.TransferPrediction.adaptation_score_pct,
                "risk_score_pct": r.TransferPrediction.risk_score_pct,
                "created_at": r.TransferPrediction.created_at.isoformat() if r.TransferPrediction.created_at else None
            }
            for r in records
        ]
    except Exception:
        logging.exception("Prediction history unavailable")
        raise HTTPException(status_code=503, detail="Prediction history unavailable")


def saved_forecast(payload):
    """Return only the public prediction contract. Legacy audits can lack a snapshot."""
    if not payload:
        return None
    try:
        return PredictResponse.model_validate_json(payload)
    except ValueError:
        return None

