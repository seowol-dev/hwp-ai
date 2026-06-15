"""접속 인사말 생성 — LLM 토큰을 쓰지 않고 시간·방문기록·날씨 기반 딕셔너리로 조합.

날씨는 무료/무키 API(ip-api + open-meteo)로 best-effort 조회하며, 실패하면 생략한다.
"""

from __future__ import annotations

import json
import urllib.request
from datetime import datetime

_WCODE = {
    0: "맑음", 1: "대체로 맑음", 2: "구름 조금", 3: "흐림",
    45: "안개", 48: "짙은 안개", 51: "가랑비", 53: "이슬비", 55: "이슬비",
    61: "비", 63: "비", 65: "강한 비", 66: "어는 비", 67: "어는 비",
    71: "눈", 73: "눈", 75: "폭설", 77: "싸락눈",
    80: "소나기", 81: "소나기", 82: "강한 소나기",
    85: "눈", 86: "눈", 95: "뇌우", 96: "우박 뇌우", 99: "우박 뇌우",
}

# 시간대별 분위기 한마디(여러 개 중 골라 — 겹치지 않게 다양하게)
_TIME_MSG = {
    "dawn": [  # 0~5시
        "늦은 밤까지 작업하시네요. 힘들면 쉬어가도 좋아요.",
        "이 시간까지 고생이 많아요. 무리하지 말고 천천히 해요.",
        "새벽 공기가 차요. 따뜻한 차 한 잔 어때요?",
        "고요한 새벽이네요. 집중엔 좋지만 건강도 챙겨요.",
        "아직 안 주무셨군요. 딱 필요한 만큼만 하고 쉬어요.",
        "밤샘은 무리예요. 중요한 것부터 끝내고 눈 붙여요.",
    ],
    "morning": [  # 5~11시
        "좋은 아침이에요. 가볍게 시작해볼까요?",
        "상쾌한 아침이에요. 천천히 시작해요.",
        "오늘도 좋은 하루 되길 바라요. 함께 시작해요.",
        "아침 햇살처럼 산뜻하게 출발해봐요.",
        "커피 한 모금 하고, 차근차근 시작해요.",
        "이른 시간부터 부지런하시네요. 응원할게요.",
    ],
    "afternoon": [  # 11~17시
        "오후도 힘내요. 제가 옆에서 도울게요.",
        "한숨 돌리고, 다시 시작해볼까요?",
        "점심은 챙기셨어요? 든든하게 하고 이어가요.",
        "나른한 오후, 가볍게 몸 풀고 다시 집중해요.",
        "오후의 절반, 잘 해내고 계세요. 계속 가볼까요?",
        "졸린 시간이죠. 잠깐 스트레칭하고 이어가요.",
    ],
    "evening": [  # 17~22시
        "오늘 하루도 수고했어요.",
        "저녁이네요. 편하게 마무리해요.",
        "하루를 잘 보내셨길 바라요. 남은 일 도와드릴게요.",
        "노을 지는 시간이에요. 차분하게 정리해볼까요?",
        "저녁 식사는 하셨어요? 무리하지 말고 해요.",
        "오늘의 마지막 스퍼트, 같이 끝내봐요.",
    ],
    "night": [  # 22~24시
        "늦은 시간이네요. 천천히 해도 괜찮아요.",
        "밤이 깊었어요. 무리하지 마세요.",
        "고요한 밤, 마무리만 가볍게 하고 쉬어요.",
        "하루 마무리하는 시간이네요. 차분하게 정리해요.",
        "오늘도 고생 많았어요. 조금만 더 하고 푹 쉬어요.",
    ],
}
# 날씨 분위기 한마디
_WEATHER_MSG = {
    "rain": [
        "빗소리 들으며 천천히 작업해봐요.",
        "비 오는 날엔 차분하게 집중하기 좋죠.",
        "창밖엔 비가 오네요. 따뜻한 음료 한 잔 어때요?",
        "우산은 챙기셨어요? 오늘은 실내에서 집중해봐요.",
    ],
    "snow": [
        "창밖에 눈이 오네요. 따뜻하게 작업해요.",
        "눈 오는 날, 포근하게 시작해요.",
        "하얀 눈처럼 깔끔하게 마무리해봐요.",
    ],
    "fog": ["안개 낀 날엔 한 가지에 집중하기 좋아요.", "뿌연 날이지만 머릿속은 또렷하게 가봐요."],
    "cloudy": ["흐린 날엔 차분하게 몰입하기 좋죠.", "구름 낀 하늘처럼 잔잔하게 시작해요."],
    "hot": ["날이 덥네요. 시원한 곳에서 수분 챙기며 해요.", "더운 날이에요. 무리하지 말고 천천히 가요."],
    "cold": ["쌀쌀하네요. 따뜻하게 하고 시작해요.", "추운 날이에요. 손 녹이고 차근차근 해봐요."],
    "clear": ["날이 맑네요. 기분 좋게 시작해요.", "화창한 날이에요. 가뿐하게 출발해봐요.", "하늘이 좋네요. 산뜻하게 시작해요."],
}


def _http_json(url: str, timeout: float = 3.0):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "claude-hwp"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:  # noqa: BLE001
        return None


def _weather():
    geo = _http_json("http://ip-api.com/json/?fields=city,lat,lon")
    if not geo or geo.get("lat") is None:
        return None
    w = _http_json(
        f"https://api.open-meteo.com/v1/forecast?latitude={geo['lat']}"
        f"&longitude={geo['lon']}&current=temperature_2m,weather_code"
    )
    cur = (w or {}).get("current")
    if not cur:
        return None
    return {
        "city": geo.get("city", ""),
        "temp": round(cur.get("temperature_2m", 0)),
        "desc": _WCODE.get(cur.get("weather_code"), ""),
    }


def _period(hour: int) -> str:
    if 0 <= hour < 5:
        return "dawn"
    if 5 <= hour < 11:
        return "morning"
    if 11 <= hour < 17:
        return "afternoon"
    if 17 <= hour < 22:
        return "evening"
    return "night"


def _weather_mood(weather: dict | None) -> str | None:
    if not weather:
        return None
    desc, temp = weather.get("desc", ""), weather.get("temp", 0)
    if any(k in desc for k in ("비", "소나기", "뇌우", "이슬비", "가랑비", "우박")):
        return "rain"
    if any(k in desc for k in ("눈", "폭설", "싸락")):
        return "snow"
    if "안개" in desc:
        return "fog"
    if desc == "흐림":
        return "cloudy"
    if temp >= 30:
        return "hot"
    if temp <= 2:
        return "cold"
    if "맑" in desc:
        return "clear"
    return None


def build_greeting(profile: dict, visit: dict, *, with_weather: bool = True) -> dict:
    now = datetime.now()
    period = _period(now.hour)
    name = (profile or {}).get("name") or ""
    weather = _weather() if with_weather else None
    mood = _weather_mood(weather)
    count = int(visit.get("count", 1) or 1)

    # 새벽엔 '쉬어가요', 비/눈엔 날씨 한마디, 그 외엔 시간대 멘트(낮엔 날씨가 있으면 날씨)
    if period == "dawn":
        pool = _TIME_MSG["dawn"]
    elif mood in ("rain", "snow"):
        pool = _WEATHER_MSG[mood]
    elif period in ("morning", "afternoon", "evening") and mood:
        pool = _WEATHER_MSG.get(mood, _TIME_MSG[period])
    else:
        pool = _TIME_MSG[period]
    line = pool[count % len(pool)]

    text = f"{name}님, {line}" if name else line
    return {
        "text": text,
        "period": period,
        "weather": weather,
        "returning": visit.get("returning", False),
        "visit_count": count,
    }
