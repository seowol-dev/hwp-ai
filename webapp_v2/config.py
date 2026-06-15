"""전역 설정·프로필·규칙·토큰 사용량 영속화.

config.json  — 온보딩 여부, 사용자 프로필, 에이전트 설정(모델/노력/어투/전역규칙/API키)
usage.jsonl  — 턴별 토큰/비용 사용 기록(대시보드 집계용)
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"
USAGE_PATH = BASE_DIR / "usage.jsonl"

MODELS = [
    {"id": "default", "label": "기본(구독 모델)"},
    {"id": "claude-opus-4-8", "label": "Opus 4.8 (최고 성능)"},
    {"id": "claude-sonnet-4-6", "label": "Sonnet 4.6 (균형)"},
    {"id": "claude-haiku-4-5-20251001", "label": "Haiku 4.5 (빠름)"},
]
EFFORTS = ["low", "medium", "high", "xhigh", "max"]

DEFAULT_CONFIG = {
    "onboarded": False,
    "profile": {
        "name": "",
        "nationality": "대한민국",
        "age": "",
        "gender": "",
        "language": "한국어",
        "occupation": "",
    },
    "settings": {
        "model": "default",
        "effort": "medium",
        "tone": "정중하고 전문적인",
        "global_rules": "",
        "api_key": "",
    },
}


def _read_json(path: Path, default):
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            pass
    return default


def load_config() -> dict:
    cfg = _read_json(CONFIG_PATH, {})
    # 기본값 병합(누락 키 보강)
    merged = json.loads(json.dumps(DEFAULT_CONFIG))
    merged.update({k: v for k, v in cfg.items() if k not in ("profile", "settings")})
    merged["profile"].update(cfg.get("profile", {}))
    merged["settings"].update(cfg.get("settings", {}))
    return merged


def save_config(cfg: dict) -> dict:
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return cfg


def update_profile(profile: dict) -> dict:
    cfg = load_config()
    cfg["profile"].update(profile or {})
    return save_config(cfg)


def update_settings(settings: dict) -> dict:
    cfg = load_config()
    cfg["settings"].update(settings or {})
    return save_config(cfg)


def record_visit() -> dict:
    """방문 횟수를 기록하고 {count, returning, last(이전 방문 시각)} 반환."""
    cfg = load_config()
    visits = cfg.get("visits", {"count": 0, "last": ""})
    prev_last = visits.get("last", "")
    visits["count"] = int(visits.get("count", 0)) + 1
    visits["last"] = datetime.now().isoformat(timespec="seconds")
    cfg["visits"] = visits
    save_config(cfg)
    return {"count": visits["count"], "returning": visits["count"] > 1, "last": prev_last}


def complete_onboarding(profile: dict, settings: dict) -> dict:
    cfg = load_config()
    cfg["profile"].update(profile or {})
    cfg["settings"].update(settings or {})
    cfg["onboarded"] = True
    return save_config(cfg)


def public_config() -> dict:
    """프론트로 보낼 설정(API 키는 보유 여부만 노출)."""
    cfg = load_config()
    settings = dict(cfg["settings"])
    settings["api_key_set"] = bool(settings.pop("api_key", ""))
    return {
        "onboarded": cfg["onboarded"],
        "profile": cfg["profile"],
        "settings": settings,
        "models": MODELS,
        "efforts": EFFORTS,
    }


# --------------------------------------------------------------------------- #
# 토큰 사용량
# --------------------------------------------------------------------------- #
def record_usage(*, session_id: str, model: str, usage: dict | None, cost_usd: float | None) -> None:
    usage = usage or {}
    entry = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "session": session_id,
        "model": model or "",
        "input_tokens": int(usage.get("input_tokens", 0) or 0),
        "output_tokens": int(usage.get("output_tokens", 0) or 0),
        "cache_creation_tokens": int(usage.get("cache_creation_input_tokens", 0) or 0),
        "cache_read_tokens": int(usage.get("cache_read_input_tokens", 0) or 0),
        "cost_usd": round(float(cost_usd or 0.0), 6),
    }
    with open(USAGE_PATH, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _read_usage() -> list[dict]:
    if not USAGE_PATH.exists():
        return []
    out = []
    for line in USAGE_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except Exception:  # noqa: BLE001
                pass
    return out


_FX = {"date": "", "rate": 1380.0}


def usd_krw_rate() -> float:
    """USD→KRW 환율(하루 1회 캐시, 실패 시 기본값)."""
    today = date.today().isoformat()
    if _FX["date"] == today:
        return _FX["rate"]
    rate = _FX["rate"]
    try:
        import urllib.request

        with urllib.request.urlopen("https://open.er-api.com/v6/latest/USD", timeout=4) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        rate = float(data["rates"]["KRW"]) or rate
    except Exception:  # noqa: BLE001
        pass
    _FX.update(date=today, rate=rate)
    return rate


def dashboard_data() -> dict:
    """대시보드용 집계: 전체 합계 + 최근 7일 일별 시리즈(캐시 토큰·비용 포함)."""
    entries = _read_usage()

    def _sum(key):
        return sum(int(e.get(key, 0) or 0) for e in entries)

    total_in = _sum("input_tokens")
    total_out = _sum("output_tokens")
    total_cc = _sum("cache_creation_tokens")
    total_cr = _sum("cache_read_tokens")
    total_cost = round(sum(float(e.get("cost_usd", 0.0) or 0.0) for e in entries), 6)
    cache = total_cc + total_cr

    today = date.today()
    days = [today - timedelta(days=i) for i in range(6, -1, -1)]
    by_day = {d.isoformat(): {"input": 0, "output": 0, "cache": 0, "cost": 0.0, "turns": 0} for d in days}
    for e in entries:
        day = (e.get("ts", "") or "")[:10]
        if day in by_day:
            b = by_day[day]
            b["input"] += int(e.get("input_tokens", 0) or 0)
            b["output"] += int(e.get("output_tokens", 0) or 0)
            b["cache"] += int(e.get("cache_creation_tokens", 0) or 0) + int(e.get("cache_read_tokens", 0) or 0)
            b["cost"] += float(e.get("cost_usd", 0.0) or 0.0)
            b["turns"] += 1

    weekly = []
    for d in days:
        b = by_day[d.isoformat()]
        weekly.append({
            "date": d.isoformat(), "label": d.strftime("%m/%d"),
            "input": b["input"], "output": b["output"], "cache": b["cache"],
            "total": b["input"] + b["output"] + b["cache"],
            "cost": round(b["cost"], 6), "turns": b["turns"],
        })

    return {
        "totals": {
            "input_tokens": total_in,
            "output_tokens": total_out,
            "cache_tokens": cache,
            "total_tokens": total_in + total_out + cache,
            "cost_usd": total_cost,
            "turns": len(entries),
        },
        "weekly": weekly,
    }
