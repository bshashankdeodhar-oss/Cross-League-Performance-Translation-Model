"""Pydantic models — request/response contracts for the API."""

from pydantic import BaseModel, Field, ConfigDict
from typing import Optional


class PredictRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    player: str = Field(..., min_length=1, max_length=255, examples=["Florian Wirtz"])
    source_league: Optional[str] = Field(None, min_length=1, max_length=100, examples=["Bundesliga"])
    target_league: str = Field(..., min_length=1, max_length=100, examples=["Premier League"])
    target_team: Optional[str] = Field(None, min_length=1, max_length=255, examples=["Manchester City"])
    source_season: Optional[str] = Field(None, pattern=r"^\d{4}-\d{4}$")


class TopFactor(BaseModel):
    feature: str
    value: float
    impact: float


class PredictResponse(BaseModel):
    player: str
    source_league: str
    source_team: Optional[str] = None
    target_league: str
    target_team: Optional[str] = None
    target_team_strength_ratio: Optional[float] = None
    source_lsc: float
    target_lsc: float
    projected_goals_p90: Optional[float]
    projected_assists_p90: Optional[float]
    projected_xg_p90: Optional[float]
    projected_xag_p90: Optional[float]
    projected_prog_passes_p90: Optional[float] = None
    projected_key_passes_p90: Optional[float] = None
    projected_prog_carries_p90: Optional[float] = None
    projected_tackles_won_p90: Optional[float] = None
    projected_interceptions_p90: Optional[float] = None
    projected_clearances_p90: Optional[float] = None
    ci_low_goals: Optional[float]
    ci_high_goals: Optional[float]
    minutes_expectation: Optional[float]
    adaptation_score_pct: Optional[float]
    risk_score_pct: Optional[float]
    top_5_factors: list
    tactical_fit: Optional[dict] = None
    model_release_id: Optional[str] = None
    source_season: Optional[str] = None
    source_minutes: Optional[int] = None
    source_metrics: dict[str, Optional[float]] = Field(default_factory=dict)
    position: Optional[str] = None
    player_url: Optional[str] = None
    validation_scope: Optional[str] = None
    supported_targets: list[str] = []
    warnings: list[str] = []


class TeamSummary(BaseModel):
    team: str
    league: str
    team_strength_ratio: Optional[float] = 1.0


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserLogin(BaseModel):
    username: str
    password: str


class SeasonProfile(BaseModel):
    season: str
    team: str
    position: Optional[str] = None
    age: Optional[float] = None
    goals_p90: Optional[float] = None
    assists_p90: Optional[float] = None
    xg_p90: Optional[float] = None
    prog_passes_p90: Optional[float] = None
    minutes: Optional[float] = None


class PlayerSummary(SeasonProfile):
    player: str
    league: str
    seasons: list[SeasonProfile]
