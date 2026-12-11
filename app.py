import json
import os
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import streamlit as st

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    load_dotenv = None

try:
    from supabase import create_client
except ImportError:
    create_client = None

try:
    from google import genai
except ImportError:
    genai = None


KST = ZoneInfo("Asia/Seoul")
PROFILE_ID = "me"
MODEL_NAME = "gemini-3.5-flash-lite"
WEEKDAYS = ["월", "화", "수", "목", "금", "토", "일"]
PLACES = ["자택", "직장", "운동시설", "야외/등산", "기타"]
SCREENS = [
    "오늘의 코칭",
    "일일 체크인",
    "위치 로그",
    "프로필·목표",
]
SCREEN_TITLES = {
    "오늘의 코칭": "오늘의 AI 코칭",
    "일일 체크인": "일일 루틴 체크인",
    "위치 로그": "위치 로그 수동/테스트 기록",
    "프로필·목표": "나의 프로필 및 4대 목표 설정",
}
FEEDBACK_UP = "도움됨"
FEEDBACK_DOWN = "어려움"

ADVICE_SCHEMA = {
    "type": "object",
    "properties": {
        "health": {"type": "string"},
        "asset": {"type": "string"},
        "happiness": {"type": "string"},
    },
    "required": ["health", "asset", "happiness"],
}

SYSTEM_INSTRUCTION = """너는 한 사람의 생활을 오래 봐 온 현실적인 라이프 코치다.
판단 우선순위는 항상 1) 연령 2) 건강 상태와 특이사항 3) 최근 7일의 수면·컨디션·스트레스·운동·지출·위치 4) 건강·자산·행복·성취 목표 순이다.
연령과 건강에 맞지 않는 고강도 운동, 극단적인 절약, 수면을 줄이는 성취 압박은 제안하지 않는다.
건강 정보가 없으면 보수적으로 조언하고, 정보가 부족하다는 점을 건강 조언 안에 한 문장으로 밝힌다.
진단, 처방, 약 변경은 하지 않는다. 흉통, 실신, 호흡 곤란, 급성 통증이 기록에 보이면 활동을 낮추고 의료진 상담을 먼저 권한다.
각 항목은 오늘이나 이번 주에 바로 할 수 있는 행동으로, 한국어 3~5문장으로 쓴다.
최근 코칭 피드백이 어려움이면 행동을 더 작고 짧게 만든다. 도움됨이면 그 방향을 유지하되 건강 우선순위는 그대로 둔다."""


def today_kst() -> date:
    return datetime.now(KST).date()


def setting(name: str) -> str:
    value = (os.getenv(name) or "").strip()
    if value:
        return value
    try:
        secret = st.secrets.get(name, "")
    except Exception:
        return ""
    return str(secret).strip() if secret else ""


def parse_dt(value) -> datetime | None:
    if not value:
        return None
    text = str(value).replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=KST)
    return parsed.astimezone(KST)


def age_from_birth_year(birth_year, today: date) -> tuple[int | None, str | None]:
    try:
        year = int(birth_year)
    except (TypeError, ValueError):
        return None, None
    if year < 1900 or year > today.year:
        return None, None
    age = today.year - year
    if age < 10:
        group = "10세 미만"
    elif age >= 100:
        group = "100세 이상"
    else:
        group = f"{(age // 10) * 10}대"
    return age, group


def clamp_number(value, low, high, default):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return min(high, max(low, number))


def clamp_int(value, low, high, default):
    return int(round(clamp_number(value, low, high, default)))


def blank_to_none(value) -> str | None:
    text = str(value or "").strip()
    return text or None


def snap_half(value, default=7.0) -> float:
    number = clamp_number(value, 0, 24, default)
    return round(number * 2) / 2


def explain_db_error(exc: Exception) -> str:
    lowered = str(exc).lower()
    if any(token in lowered for token in ["pgrst205", "42p01", "does not exist", "schema cache", "could not find the table"]):
        return "Supabase에서 필요한 테이블을 찾지 못했습니다. README의 SQL을 SQL Editor에서 실행한 뒤 새로고침해 주세요."
    if any(token in lowered for token in ["42501", "row-level security", "permission denied", "401", "403", "invalid api key", "jwt"]):
        return "Supabase 인증에 실패했습니다. SUPABASE_URL과 service_role 키(SUPABASE_KEY)를 확인해 주세요."
    if any(token in lowered for token in ["connection", "timed out", "name or service", "nodename", "11001", "getaddrinfo"]):
        return "Supabase에 연결하지 못했습니다. 인터넷 연결과 SUPABASE_URL을 확인해 주세요."
    return "데이터를 처리하는 중 문제가 생겼습니다. 아래 상세 내용으로 컬럼 이름과 키 권한을 확인해 주세요."


def explain_gemini_error(exc: Exception) -> str:
    lowered = str(exc).lower()
    if any(token in lowered for token in ["api key", "api_key_invalid", "permission", "unauthenticated"]):
        return "Gemini API 키를 확인하지 못했습니다. .env의 GEMINI_API_KEY를 확인해 주세요."
    if any(token in lowered for token in ["quota", "resource_exhausted", "429"]):
        return "Gemini 호출 한도에 도달했습니다. 잠시 뒤에 다시 시도해 주세요."
    if any(token in lowered for token in ["404", "not found", "model"]):
        return "gemini-3.5-flash-lite 모델을 호출하지 못했습니다. 사용 중인 API 키에서 이 모델이 열려 있는지 확인해 주세요."
    if "세 가지 조언" in str(exc):
        return "코칭 응답이 세 항목으로 정리되지 않아 저장하지 않았습니다. 다시 한 번 분석을 눌러 주세요."
    return "코칭을 생성하는 중 문제가 생겼습니다. 잠시 뒤 다시 시도해 주세요."


def show_technical(exc: Exception) -> None:
    with st.expander("기술적 상세"):
        st.code(str(exc)[:2000])


@st.cache_resource
def get_supabase(url: str, key: str):
    return create_client(url, key)


@st.cache_resource
def get_gemini(api_key: str):
    return genai.Client(api_key=api_key)


def run_db(fn, fallback):
    try:
        return fn(), None
    except Exception as exc:
        return fallback, exc


def fetch_profile(client):
    exact = client.table("user_profile").select("*").eq("id", PROFILE_ID).limit(1).execute()
    if exact.data:
        return exact.data[0]
    any_row = client.table("user_profile").select("*").limit(1).execute()
    return any_row.data[0] if any_row.data else None


def fetch_checkins(client, start: date, end: date):
    response = (
        client.table("daily_checkins")
        .select("*")
        .gte("checkin_date", start.isoformat())
        .lte("checkin_date", end.isoformat())
        .order("checkin_date", desc=True)
        .execute()
    )
    return response.data or []


def fetch_locations(client, start_dt: datetime):
    response = (
        client.table("location_logs")
        .select("*")
        .gte("logged_at", start_dt.isoformat())
        .order("logged_at", desc=True)
        .limit(100)
        .execute()
    )
    return response.data or []


def fetch_coaching(client, start_dt: datetime):
    response = (
        client.table("ai_coaching_logs")
        .select("*")
        .gte("created_at", start_dt.isoformat())
        .order("created_at", desc=True)
        .limit(20)
        .execute()
    )
    return response.data or []


def save_profile(client, existing, payload):
    if existing and existing.get("id"):
        response = client.table("user_profile").update(payload).eq("id", existing["id"]).execute()
    else:
        payload = {**payload, "id": PROFILE_ID}
        response = client.table("user_profile").insert(payload).execute()
    if not response.data:
        raise RuntimeError("프로필 저장 응답이 비어 있습니다. 테이블과 키 권한을 확인해 주세요.")
    return response.data[0]


def save_checkin(client, payload):
    response = client.table("daily_checkins").upsert(payload, on_conflict="checkin_date").execute()
    if not response.data:
        raise RuntimeError("체크인 저장 응답이 비어 있습니다. daily_checkins의 checkin_date 고유 제약을 확인해 주세요.")
    return response.data[0]


def save_location(client, payload):
    response = client.table("location_logs").insert(payload).execute()
    if not response.data:
        raise RuntimeError("위치 로그 저장 응답이 비어 있습니다.")
    return response.data[0]


def save_coaching(client, payload):
    response = client.table("ai_coaching_logs").insert(payload).execute()
    if not response.data:
        raise RuntimeError("코칭 저장 응답이 비어 있습니다. ai_coaching_logs 테이블을 확인해 주세요.")
    return response.data[0]


def save_feedback(client, log_id, value: str):
    response = (
        client.table("ai_coaching_logs")
        .update({"user_feedback": value})
        .eq("id", log_id)
        .execute()
    )
    if not response.data:
        raise RuntimeError("피드백을 갱신하지 못했습니다. 방금 저장한 코칭이 있는지 확인해 주세요.")
    return response.data[0]


def checkin_line(row: dict) -> str:
    exercised = "운동함" if row.get("exercised") else "운동 안 함"
    note = row.get("exercise_note") or ""
    exercise = f"{exercised}({note})" if note else exercised
    spending = row.get("spending_amount")
    spending_text = "지출 기록 없음" if spending is None else f"지출 {int(float(spending))}원"
    memo = row.get("spending_memo") or ""
    if memo:
        spending_text = f"{spending_text}, 메모: {memo}"
    return (
        f"{row.get('checkin_date')}: 수면 {row.get('sleep_hours')}시간, "
        f"컨디션 {row.get('condition_score')}/5, 스트레스 {row.get('stress_score')}/5, "
        f"{exercise}, {spending_text}, "
        f"행복: {row.get('happy_moment') or '없음'}, 성취: {row.get('achievement') or '없음'}"
    )


def location_line(row: dict) -> str:
    logged = parse_dt(row.get("logged_at"))
    when = logged.strftime("%m/%d %H:%M") if logged else "시각 없음"
    return f"{when} {row.get('place_type')} {row.get('duration_minutes')}분"


def place_totals(rows: list[dict]) -> str:
    totals: dict[str, int] = {}
    for row in rows:
        place = str(row.get("place_type") or "기타")
        try:
            minutes = int(row.get("duration_minutes") or 0)
        except (TypeError, ValueError):
            minutes = 0
        totals[place] = totals.get(place, 0) + minutes
    if not totals:
        return "기록 없음"
    return ", ".join(f"{place} {minutes}분" for place, minutes in totals.items())


def average(rows: list[dict], key: str):
    numbers = []
    for row in rows:
        try:
            if row.get(key) is not None:
                numbers.append(float(row[key]))
        except (TypeError, ValueError):
            continue
    if not numbers:
        return None
    return sum(numbers) / len(numbers)


def feedback_summary(rows: list[dict]) -> str:
    if not rows:
        return "최근 7일 코칭 피드백 없음"
    up = sum(1 for row in rows if row.get("user_feedback") == FEEDBACK_UP)
    down = sum(1 for row in rows if row.get("user_feedback") == FEEDBACK_DOWN)
    latest = next((row.get("user_feedback") for row in rows if row.get("user_feedback")), None)
    latest_text = latest or "아직 피드백 없음"
    return f"도움됨 {up}회, 어려움 {down}회. 피드백이 있는 가장 최근 값: {latest_text}"


def build_prompt(today: date, profile: dict, age: int, age_group: str, checkins: list[dict], locations: list[dict], logs: list[dict]) -> str:
    health = profile.get("health_status") or "입력 없음. 보수적으로 조언할 것."
    goals = [
        f"건강 목표: {profile.get('goal_health') or '없음'}",
        f"자산 목표: {profile.get('goal_asset') or '없음'}",
        f"행복 목표: {profile.get('goal_happiness') or '없음'}",
        f"성취 목표: {profile.get('goal_achievement') or '없음'}",
    ]
    if checkins:
        sleep = average(checkins, "sleep_hours")
        condition = average(checkins, "condition_score")
        stress = average(checkins, "stress_score")
        spent_values = []
        for row in checkins:
            if row.get("spending_amount") is not None:
                try:
                    spent_values.append(float(row["spending_amount"]))
                except (TypeError, ValueError):
                    continue
        parts = [f"기록 {len(checkins)}일"]
        if sleep is not None:
            parts.append(f"평균 수면 {sleep:.1f}시간")
        if condition is not None:
            parts.append(f"평균 컨디션 {condition:.1f}")
        if stress is not None:
            parts.append(f"평균 스트레스 {stress:.1f}")
        parts.append(f"지출 합계 {int(sum(spent_values))}원" if spent_values else "지출 합계 없음")
        summary = ", ".join(parts)
        daily = "\n".join(checkin_line(row) for row in sorted(checkins, key=lambda item: str(item.get("checkin_date"))))
    else:
        summary = "최근 7일 체크인 없음"
        daily = "없음"
    if locations:
        location_summary = place_totals(locations)
        location_daily = "\n".join(location_line(row) for row in reversed(locations))
    else:
        location_summary = "최근 7일 위치 로그 없음"
        location_daily = "없음"
    weekday = WEEKDAYS[today.weekday()]
    return f"""기준일: {today.isoformat()} ({weekday}요일, 한국 시간)
연령: {age}세, {age_group}. 출생연도만으로 계산했으므로 생일 전이면 만 나이와 한 살 다를 수 있다.
건강 상태 및 특이사항: {health}

4대 목표
{chr(10).join(goals)}

최근 7일 체크인 요약: {summary}
{daily}

최근 7일 위치 요약: {location_summary}
{location_daily}

최근 코칭 피드백: {feedback_summary(logs)}

나이와 건강 상태를 최우선으로, 건강 관리 조언과 자산 관리 포인트, 행복 및 성취감 향상 행동 지침을 각각 구체적으로 작성해 줘."""


def request_coaching(api_key: str, prompt: str) -> dict:
    client = get_gemini(api_key)
    response = client.models.generate_content(
        model=MODEL_NAME,
        contents=prompt,
        config={
            "temperature": 0.6,
            "max_output_tokens": 4096,
            "response_mime_type": "application/json",
            "response_json_schema": ADVICE_SCHEMA,
            "system_instruction": SYSTEM_INSTRUCTION,
        },
    )
    parsed = getattr(response, "parsed", None)
    if hasattr(parsed, "model_dump"):
        parsed = parsed.model_dump()
    if isinstance(parsed, str):
        parsed = json.loads(parsed)
    if not isinstance(parsed, dict):
        raw_text = (getattr(response, "text", None) or "").strip()
        if not raw_text:
            raise ValueError("모델 응답이 비어 있습니다.")
        parsed = json.loads(raw_text)
    advice = {
        "advice_health": str(parsed.get("health") or "").strip(),
        "advice_asset": str(parsed.get("asset") or "").strip(),
        "advice_happiness": str(parsed.get("happiness") or "").strip(),
    }
    if not all(advice.values()):
        raise ValueError("응답에 세 가지 조언이 모두 있지 않습니다.")
    advice["raw_response"] = getattr(response, "text", None) or json.dumps(parsed, ensure_ascii=False)
    return advice


def snapshot(today: date, profile: dict, age, age_group, checkins, locations, logs) -> dict:
    def slim_checkin(row):
        return {
            "checkin_date": str(row.get("checkin_date")),
            "sleep_hours": row.get("sleep_hours"),
            "condition_score": row.get("condition_score"),
            "stress_score": row.get("stress_score"),
            "exercised": row.get("exercised"),
            "exercise_note": row.get("exercise_note"),
            "spending_amount": row.get("spending_amount"),
            "spending_memo": row.get("spending_memo"),
            "happy_moment": row.get("happy_moment"),
            "achievement": row.get("achievement"),
        }

    def slim_location(row):
        return {
            "logged_at": row.get("logged_at"),
            "place_type": row.get("place_type"),
            "duration_minutes": row.get("duration_minutes"),
        }

    return {
        "as_of": today.isoformat(),
        "model": MODEL_NAME,
        "age": age,
        "age_group": age_group,
        "birth_year": profile.get("birth_year"),
        "health_status": profile.get("health_status"),
        "goals": {
            "health": profile.get("goal_health"),
            "asset": profile.get("goal_asset"),
            "happiness": profile.get("goal_happiness"),
            "achievement": profile.get("goal_achievement"),
        },
        "checkins": [slim_checkin(row) for row in checkins],
        "locations": [slim_location(row) for row in locations],
        "recent_feedback": feedback_summary(logs),
    }


def inject_css() -> None:
    st.markdown(
        """
        <style>
          @import url("https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/static/pretendard.min.css");
          html, body, [class*="css"] {
            font-family: "Pretendard", "Segoe UI", sans-serif;
          }
          .stApp {
            background: #f3efe7;
          }
          .block-container {
            max-width: 480px;
            padding-top: 1.1rem;
            padding-left: 1rem;
            padding-right: 1rem;
            padding-bottom: 4.5rem;
          }
          .app-kicker {
            margin: 0;
            color: #6f7d72;
            font-size: 0.78rem;
            letter-spacing: 0.08em;
            font-weight: 700;
          }
          .app-title {
            margin: 0.1rem 0 0;
            color: #1d2a24;
            font-size: 1.85rem;
            line-height: 1.25;
            font-weight: 750;
          }
          .app-date {
            margin: 0.25rem 0 0.9rem;
            color: #5f6b64;
            font-size: 0.98rem;
          }
          div[data-testid="stRadio"] div[role="radiogroup"] {
            display: grid !important;
            grid-template-columns: 1fr 1fr;
            gap: 0.45rem;
            background: transparent;
          }
          div[data-testid="stRadio"] label {
            background: #fffdf9;
            border: 1px solid #e4ddd2;
            border-radius: 14px;
            min-height: 46px;
            padding: 0.35rem 0.5rem !important;
            justify-content: center;
          }
          div[data-testid="stRadio"] label:has(input:checked) {
            background: #1f6f4a !important;
            border-color: #1f6f4a !important;
          }
          div[data-testid="stRadio"] label:has(input:checked) p,
          div[data-testid="stRadio"] label:has(input:checked) span {
            color: #ffffff !important;
            font-weight: 700;
          }
          div[data-testid="stRadio"] label p {
            font-size: 0.92rem;
          }
          button[data-testid="stBaseButton-primary"],
          button[data-testid="stBaseButton-secondary"] {
            border-radius: 12px;
            min-height: 46px;
            font-weight: 700;
          }
          button[data-testid="stBaseButton-primary"] {
            background: #1f6f4a !important;
            border-color: #1f6f4a !important;
            color: #ffffff !important;
          }
          div[data-testid="stVerticalBlockBorderWrapper"] {
            background: #fffdf9;
            border-color: #e6dfd4 !important;
            border-radius: 16px;
          }
          footer {display: none;}
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_header(today: date) -> None:
    weekday = WEEKDAYS[today.weekday()]
    st.markdown(
        f"""
        <p class="app-kicker">개인 맞춤 코치</p>
        <h1 class="app-title">오늘 하루</h1>
        <p class="app-date">{today.year}년 {today.month}월 {today.day}일 {weekday}요일</p>
        """,
        unsafe_allow_html=True,
    )


def render_advice(log: dict) -> None:
    sections = [
        ("① 건강 관리 조언", log.get("advice_health")),
        ("② 자산 관리 포인트", log.get("advice_asset")),
        ("③ 행복 및 성취감 향상 행동 지침", log.get("advice_happiness")),
    ]
    for title, body in sections:
        with st.container(border=True):
            st.markdown(f"**{title}**")
            st.write(body or "이 항목은 비어 있습니다.")
    created = parse_dt(log.get("created_at"))
    if created:
        st.caption(f"생성 시각 {created.strftime('%H:%M')} · {MODEL_NAME}")
    st.caption("생활 코칭이며 의료 진단이 아닙니다. 통증이 심하거나 갑자기 숨이 차면 운동을 멈추고 의료진과 상의해 주세요.")


def render_coaching_screen(client, today, profile, profile_err, checkins, checkin_err, locations, location_err, logs, coaching_err, api_key):
    st.markdown(f"### {SCREEN_TITLES['오늘의 코칭']}")
    age, age_group = age_from_birth_year((profile or {}).get("birth_year"), today)
    data_ready = not any([profile_err, checkin_err, location_err, coaching_err])
    has_birth_year = age is not None

    with st.container(border=True):
        if has_birth_year:
            st.markdown(f"**{age}세 · {age_group}**")
            st.caption("출생연도 기준입니다. 생일이 아직 안 지났으면 만 나이와 한 살 다를 수 있습니다.")
        else:
            st.markdown("**나이가 아직 없습니다**")
            st.caption("프로필에 출생연도를 저장하면 연령대를 계산합니다.")
        health = (profile or {}).get("health_status")
        st.write(health.strip() if isinstance(health, str) and health.strip() else "건강 상태가 아직 없습니다.")
        c1, c2 = st.columns(2)
        c1.metric("7일 체크인", "—" if checkin_err else f"{len(checkins)}일")
        c2.metric("7일 위치", "—" if location_err else f"{len(locations)}건")

    if not data_ready:
        st.info("데이터를 안전하게 불러온 뒤에 분석을 받을 수 있습니다. 위의 안내를 먼저 해결해 주세요.")
    elif not has_birth_year:
        st.info("프로필·목표 화면에서 출생연도를 저장해 주세요. 나이를 최우선으로 반영하려면 이 값이 필요합니다.")
    elif not (profile or {}).get("health_status"):
        st.warning("건강 상태가 비어 있습니다. 일반적인 안전 기준으로 조언하며, 특이사항을 적으면 더 맞춰집니다.")
    elif not checkins and not locations:
        st.info("최근 7일 체크인과 위치 로그가 아직 없습니다. 오늘은 프로필과 목표를 중심으로 조언합니다.")

    disabled = not (data_ready and has_birth_year)
    if st.button("오늘의 맞춤형 방향성 분석받기", type="primary", width="stretch", disabled=disabled):
        with st.spinner("나이와 건강 상태를 먼저 보고 오늘을 정리하고 있습니다."):
            try:
                prompt = build_prompt(today, profile, age, age_group, checkins, locations, logs)
                advice = request_coaching(api_key, prompt)
                saved = save_coaching(
                    client,
                    {
                        "age": age,
                        "age_group": age_group,
                        "advice_health": advice["advice_health"],
                        "advice_asset": advice["advice_asset"],
                        "advice_happiness": advice["advice_happiness"],
                        "raw_response": advice["raw_response"],
                        "context_snapshot": snapshot(today, profile, age, age_group, checkins, locations, logs),
                    },
                )
                st.session_state["flash"] = "오늘의 코칭을 저장했습니다."
                st.session_state["latest_coaching_id"] = saved.get("id")
                st.rerun()
            except Exception as exc:
                text = str(exc).lower()
                if any(token in text for token in ["저장", "테이블", "pgrst", "row-level", "jwt", "permission"]):
                    st.error(explain_db_error(exc))
                else:
                    st.error(explain_gemini_error(exc))
                show_technical(exc)

    today_log = next((row for row in logs if (parsed := parse_dt(row.get("created_at"))) and parsed.date() == today), None)
    if coaching_err:
        return
    if not today_log:
        st.info("오늘은 아직 코칭이 없습니다. 버튼을 누르면 이 아래에 조언이 남고, 기록에도 저장됩니다.")
        return

    render_advice(today_log)
    st.markdown("**이 조언이 오늘 실천하기에 어땠나요?**")
    feedback = today_log.get("user_feedback")
    left, right = st.columns(2)
    if left.button(
        "도움됨 👍",
        width="stretch",
        type="primary" if feedback == FEEDBACK_UP else "secondary",
        key="feedback_up",
    ):
        try:
            save_feedback(client, today_log["id"], FEEDBACK_UP)
            st.session_state["flash"] = "도움됨으로 기록했습니다."
            st.rerun()
        except Exception as exc:
            st.error(explain_db_error(exc))
            show_technical(exc)
    if right.button(
        "어려움 👎",
        width="stretch",
        type="primary" if feedback == FEEDBACK_DOWN else "secondary",
        key="feedback_down",
    ):
        try:
            save_feedback(client, today_log["id"], FEEDBACK_DOWN)
            st.session_state["flash"] = "어려움으로 기록했습니다."
            st.rerun()
        except Exception as exc:
            st.error(explain_db_error(exc))
            show_technical(exc)
    if feedback in (FEEDBACK_UP, FEEDBACK_DOWN):
        st.caption(f"현재 피드백: {feedback}. 다시 누르면 값이 바뀝니다.")

    with st.expander("분석에 쓰인 최근 7일"):
        if checkins:
            for row in checkins:
                st.write(checkin_line(row))
        else:
            st.write("체크인 기록이 없습니다.")
        st.write(f"위치 합계: {place_totals(locations)}")


def render_checkin_screen(client, today: date, checkins: list[dict], checkin_err):
    st.markdown(f"### {SCREEN_TITLES['일일 체크인']}")
    st.caption(f"기준 날짜는 한국 시간 {today.isoformat()}입니다. 저장하면 같은 날짜 기록을 갱신합니다.")
    today_row = next((row for row in checkins if str(row.get("checkin_date")) == today.isoformat()), None)
    if checkin_err:
        st.info("오늘 기록을 불러오지 못했습니다. 저장도 같은 연결 문제가 풀린 뒤에 시도해 주세요.")
    elif today_row:
        st.success("오늘 기록이 있습니다. 고친 뒤 저장하면 덮어씁니다.")
    else:
        st.info("오늘 저장된 체크인이 아직 없습니다. 아래를 채우고 저장해 주세요.")

    source = today_row or {}
    with st.form("daily_checkin"):
        sleep = st.number_input(
            "수면 시간",
            min_value=0.0,
            max_value=24.0,
            step=0.5,
            format="%.1f",
            value=snap_half(source.get("sleep_hours"), 7),
            key=f"sleep_{today.isoformat()}",
        )
        condition = st.slider(
            "컨디션 점수",
            1,
            5,
            clamp_int(source.get("condition_score"), 1, 5, 3),
            help="1은 매우 나쁨, 5는 매우 좋음",
            key=f"condition_{today.isoformat()}",
        )
        stress = st.slider(
            "스트레스 지수",
            1,
            5,
            clamp_int(source.get("stress_score"), 1, 5, 3),
            help="1은 낮음, 5는 높음",
            key=f"stress_{today.isoformat()}",
        )
        exercised = st.checkbox(
            "오늘 운동함",
            value=bool(source.get("exercised")),
            key=f"exercised_{today.isoformat()}",
        )
        exercise_note = st.text_input(
            "운동 내용",
            value=source.get("exercise_note") or "",
            placeholder="예: 동네 걷기 25분",
            key=f"exercise_note_{today.isoformat()}",
        )
        spending = st.number_input(
            "당일 주요 지출액 (원)",
            min_value=0,
            step=1,
            value=clamp_int(source.get("spending_amount"), 0, 10**12, 0),
            key=f"spending_{today.isoformat()}",
        )
        spending_memo = st.text_input(
            "지출 메모",
            value=source.get("spending_memo") or "",
            placeholder="예: 점심, 교통",
            key=f"spending_memo_{today.isoformat()}",
        )
        happy = st.text_area(
            "행복했던 일",
            value=source.get("happy_moment") or "",
            height=88,
            placeholder="짧게 적어도 됩니다.",
            key=f"happy_{today.isoformat()}",
        )
        achievement = st.text_area(
            "성취한 일",
            value=source.get("achievement") or "",
            height=88,
            placeholder="작게 끝낸 일도 성취입니다.",
            key=f"achievement_{today.isoformat()}",
        )
        submitted = st.form_submit_button("오늘 기록 저장", type="primary", width="stretch")

    if submitted:
        if checkin_err:
            st.error("체크인 테이블을 확인하지 못한 상태라 저장하지 않았습니다.")
            return
        payload = {
            "checkin_date": today.isoformat(),
            "sleep_hours": float(sleep),
            "condition_score": int(condition),
            "stress_score": int(stress),
            "exercised": bool(exercised),
            "exercise_note": blank_to_none(exercise_note) if exercised else None,
            "spending_amount": int(spending),
            "spending_memo": blank_to_none(spending_memo),
            "happy_moment": blank_to_none(happy),
            "achievement": blank_to_none(achievement),
            "updated_at": datetime.now(KST).isoformat(),
        }
        try:
            save_checkin(client, payload)
            st.session_state["flash"] = "오늘 체크인을 저장했습니다."
            st.rerun()
        except Exception as exc:
            st.error(explain_db_error(exc))
            show_technical(exc)


def render_location_screen(client, locations: list[dict], location_err):
    st.markdown(f"### {SCREEN_TITLES['위치 로그']}")
    st.caption("단축어나 루틴을 연결하기 전에, 장소와 체류 시간이 어떻게 쌓이는지 확인하는 화면입니다.")
    with st.form("location_log"):
        place = st.selectbox("현재 장소", PLACES, key="place_type")
        minutes = st.number_input("체류 시간 (분)", min_value=1, max_value=1440, step=1, value=60, key="duration_minutes")
        submitted = st.form_submit_button("위치 기록 저장", type="primary", width="stretch")
    if submitted:
        if location_err:
            st.error("위치 로그 테이블을 확인하지 못한 상태라 저장하지 않았습니다.")
        elif place not in PLACES:
            st.error("장소 구분을 다시 선택해 주세요.")
        else:
            try:
                save_location(
                    client,
                    {
                        "logged_at": datetime.now(KST).isoformat(),
                        "place_type": place,
                        "duration_minutes": int(minutes),
                    },
                )
                st.session_state["flash"] = "위치 로그를 저장했습니다."
                st.rerun()
            except Exception as exc:
                st.error(explain_db_error(exc))
                show_technical(exc)

    st.markdown("**최근 이동 이력**")
    if location_err:
        st.info("최근 이력을 불러오지 못했습니다. 연결이 되면 이 자리에 표가 나타납니다.")
        return
    if not locations:
        st.info("아직 위치 기록이 없습니다. 위에서 장소와 체류 시간을 저장해 보세요.")
        return
    table = []
    for row in locations[:20]:
        logged = parse_dt(row.get("logged_at"))
        table.append(
            {
                "시각": logged.strftime("%m/%d %H:%M") if logged else "-",
                "장소": row.get("place_type") or "-",
                "체류(분)": row.get("duration_minutes"),
            }
        )
    st.dataframe(
        table,
        hide_index=True,
        width="stretch",
        height=min(420, 56 + 36 * len(table)),
        column_config={
            "시각": st.column_config.TextColumn("시각", width="small"),
            "장소": st.column_config.TextColumn("장소", width="medium"),
            "체류(분)": st.column_config.NumberColumn("체류(분)", width="small"),
        },
    )


def render_profile_screen(client, profile, profile_err, today: date):
    st.markdown(f"### {SCREEN_TITLES['프로필·목표']}")
    st.caption("여기 있는 나이 계산용 출생연도와 건강 상태가 코칭의 첫 기준입니다.")
    if profile_err:
        st.info("저장된 프로필을 불러오지 못했습니다. 아래 내용을 저장하려면 연결을 먼저 해결해 주세요.")
    elif not profile:
        st.info("아직 저장된 프로필이 없습니다. 출생연도와 건강 상태부터 적어도 코칭을 시작할 수 있습니다.")
    else:
        st.success("저장된 프로필을 불러왔습니다. 수정 후 저장하면 같은 프로필을 갱신합니다.")

    source = profile or {}
    saved_year = source.get("birth_year")
    default_year = clamp_int(saved_year, 1900, today.year, 1990)
    with st.form("profile_form"):
        birth_year = st.number_input(
            "출생연도",
            min_value=1900,
            max_value=today.year,
            step=1,
            value=default_year,
            key="birth_year",
        )
        health = st.text_area(
            "건강 상태 및 특이사항",
            value=source.get("health_status") or "",
            height=110,
            placeholder="예: 허리 디스크 진단, 혈압약 복용, 무릎 통증 없음",
            key="health_status",
        )
        goal_health = st.text_area("건강 목표", value=source.get("goal_health") or "", height=80, key="goal_health")
        goal_asset = st.text_area("자산 목표", value=source.get("goal_asset") or "", height=80, key="goal_asset")
        goal_happiness = st.text_area("행복 목표", value=source.get("goal_happiness") or "", height=80, key="goal_happiness")
        goal_achievement = st.text_area("성취 목표", value=source.get("goal_achievement") or "", height=80, key="goal_achievement")
        submitted = st.form_submit_button("프로필 저장", type="primary", width="stretch")

    if submitted:
        if profile_err:
            st.error("프로필 테이블을 확인하지 못한 상태라 저장하지 않았습니다.")
            return
        year = int(birth_year)
        if year < 1900 or year > today.year:
            st.error("출생연도는 1900년부터 올해까지로 입력해 주세요.")
            return
        payload = {
            "birth_year": year,
            "health_status": blank_to_none(health),
            "goal_health": blank_to_none(goal_health),
            "goal_asset": blank_to_none(goal_asset),
            "goal_happiness": blank_to_none(goal_happiness),
            "goal_achievement": blank_to_none(goal_achievement),
            "updated_at": datetime.now(KST).isoformat(),
        }
        try:
            save_profile(client, profile, payload)
            st.session_state["flash"] = "프로필과 4대 목표를 저장했습니다."
            st.rerun()
        except Exception as exc:
            st.error(explain_db_error(exc))
            show_technical(exc)


def main() -> None:
    st.set_page_config(page_title="오늘 하루", page_icon="🌿", layout="centered", initial_sidebar_state="collapsed")
    inject_css()
    today = today_kst()
    render_header(today)
    flash = st.session_state.pop("flash", None)
    if flash:
        st.success(flash)

    missing_packages = []
    if load_dotenv is None:
        missing_packages.append("python-dotenv")
    if create_client is None:
        missing_packages.append("supabase")
    if genai is None:
        missing_packages.append("google-genai")
    if missing_packages:
        st.error("필요한 패키지가 없습니다: " + ", ".join(missing_packages))
        st.info("가상환경을 켠 터미널에서 pip install -r requirements.txt 를 실행한 뒤 앱을 다시 켜 주세요.")
        st.stop()

    supabase_url = setting("SUPABASE_URL").rstrip("/")
    supabase_key = setting("SUPABASE_KEY")
    gemini_key = setting("GEMINI_API_KEY")
    missing_env = [
        name
        for name, value in [
            ("SUPABASE_URL", supabase_url),
            ("SUPABASE_KEY", supabase_key),
            ("GEMINI_API_KEY", gemini_key),
        ]
        if not value
    ]
    if missing_env:
        st.error("환경 변수가 없습니다: " + ", ".join(missing_env))
        st.info("PowerShell에서 Copy-Item .env.example .env 를 실행하고 세 값을 채운 뒤, 앱을 다시 실행해 주세요.")
        st.stop()

    try:
        client = get_supabase(supabase_url, supabase_key)
    except Exception as exc:
        st.error("Supabase 클라이언트를 시작하지 못했습니다. SUPABASE_URL 형식을 확인해 주세요.")
        show_technical(exc)
        st.stop()

    window_start = today - timedelta(days=6)
    start_dt = datetime.combine(window_start, time.min, tzinfo=KST)
    profile, profile_err = run_db(lambda: fetch_profile(client), None)
    checkins, checkin_err = run_db(lambda: fetch_checkins(client, window_start, today), [])
    locations, location_err = run_db(lambda: fetch_locations(client, start_dt), [])
    logs, coaching_err = run_db(lambda: fetch_coaching(client, start_dt), [])

    errors = [err for err in (profile_err, checkin_err, location_err, coaching_err) if err]
    if errors:
        st.warning(explain_db_error(errors[0]))
        show_technical(errors[0])

    screen = st.radio("화면", SCREENS, horizontal=True, label_visibility="collapsed", key="screen")
    if screen == "오늘의 코칭":
        render_coaching_screen(
            client, today, profile, profile_err, checkins, checkin_err, locations, location_err, logs, coaching_err, gemini_key
        )
    elif screen == "일일 체크인":
        render_checkin_screen(client, today, checkins, checkin_err)
    elif screen == "위치 로그":
        render_location_screen(client, locations, location_err)
    else:
        render_profile_screen(client, profile, profile_err, today)


main()
