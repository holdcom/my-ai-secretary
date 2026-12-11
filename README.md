# 개인 맞춤형 라이프 코치

스마트폰 브라우저에 맞춰 둔 Streamlit 웹 앱입니다. Supabase에 프로필, 일일 체크인, 위치 로그, AI 코칭을 저장하고 Google Gemini(`gemini-2.5-flash`)로 오늘의 방향성을 받습니다.

코칭은 출생연도로 계산한 나이와 건강 상태를 먼저 보고, 그다음 최근 7일 기록과 건강·자산·행복·성취 목표를 반영합니다.

## 준비물

- Python 3.10 이상. `python`을 쳤을 때 Microsoft Store만 열리면 [Python 3.12](https://www.python.org/downloads/)를 설치하고 새 터미널을 엽니다. 설치 중 **Add python.exe to PATH**를 켜 둡니다.
- Supabase 프로젝트
- Google AI Studio의 Gemini API 키

## 설치와 실행

PowerShell에서 프로젝트 폴더로 이동한 뒤 아래 순서대로 실행합니다.

```powershell
cd C:\Users\user\Desktop\my-ai-secretary
python --version
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
streamlit run app.py
```

실행 정책 때문에 `Activate.ps1`이 막히면, 그 창에서만 아래를 실행한 다음 다시 활성화합니다.

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

`python`이 없으면 `py -3`으로 같은 명령을 실행합니다. 가상환경을 켠 뒤에는 터미널 앞에 `(.venv)`가 보여야 합니다.

앱을 끄려면 실행 중인 터미널에서 `Ctrl+C`를 누릅니다.

## 환경 변수

`.env.example`을 복사한 `.env`에 세 값을 넣습니다. 앱은 `python-dotenv`로 이 파일을 읽고, 값이 없으면 Streamlit secrets도 확인합니다.

| 이름 | 설명 |
| --- | --- |
| `SUPABASE_URL` | `https://프로젝트ID.supabase.co` |
| `SUPABASE_KEY` | 서버 전용 `service_role` 키 |
| `GEMINI_API_KEY` | Google AI Studio API 키 |

`.env`는 비밀번호 파일입니다. 채팅, 깃, 스크린샷에 올리지 마세요. `service_role` 키는 RLS를 우회하므로 이 PC의 Streamlit 프로세스 안에서만 사용합니다.

## Supabase 테이블

Supabase 대시보드의 **SQL Editor**에서 아래를 한 번 실행합니다. 개인 프로젝트용이며, 테이블은 `public`에 만들고 RLS를 켭니다. 정책은 열어 두지 않습니다. 앱이 `service_role` 키로 서버에서만 접근하는 구성입니다.

```sql
create table if not exists user_profile (
  id text primary key,
  birth_year int check (birth_year between 1900 and 2100),
  health_status text,
  goal_health text,
  goal_asset text,
  goal_happiness text,
  goal_achievement text,
  updated_at timestamptz not null default now(),
  constraint user_profile_singleton check (id = 'me')
);

create table if not exists daily_checkins (
  id bigint generated always as identity primary key,
  checkin_date date not null unique,
  sleep_hours numeric(4,1) check (sleep_hours is null or sleep_hours between 0 and 24),
  condition_score smallint check (condition_score between 1 and 5),
  stress_score smallint check (stress_score between 1 and 5),
  exercised boolean not null default false,
  exercise_note text,
  spending_amount numeric(12,0) check (spending_amount is null or spending_amount >= 0),
  spending_memo text,
  happy_moment text,
  achievement text,
  updated_at timestamptz not null default now()
);

create table if not exists location_logs (
  id bigint generated always as identity primary key,
  logged_at timestamptz not null default now(),
  place_type text not null check (place_type in ('자택', '직장', '운동시설', '야외/등산', '기타')),
  duration_minutes int not null check (duration_minutes between 1 and 1440)
);

create table if not exists ai_coaching_logs (
  id bigint generated always as identity primary key,
  created_at timestamptz not null default now(),
  age int,
  age_group text,
  advice_health text,
  advice_asset text,
  advice_happiness text,
  raw_response text,
  user_feedback text check (user_feedback in ('도움됨', '어려움')),
  context_snapshot jsonb
);

create index if not exists daily_checkins_date_idx on daily_checkins (checkin_date desc);
create index if not exists location_logs_logged_at_idx on location_logs (logged_at desc);
create index if not exists ai_coaching_logs_created_at_idx on ai_coaching_logs (created_at desc);

alter table user_profile enable row level security;
alter table daily_checkins enable row level security;
alter table location_logs enable row level security;
alter table ai_coaching_logs enable row level security;

grant select, insert, update, delete on user_profile, daily_checkins, location_logs, ai_coaching_logs to service_role;
grant usage, select on all sequences in schema public to service_role;
```

테이블이 아직 없거나 행이 없어도 앱은 멈추지 않고 안내 문구를 보여 줍니다. 프로필을 저장하기 전에는 코칭 버튼이 기다립니다.

## 화면

네 화면은 휴대폰에서 2열 버튼으로 전환됩니다. 저장 후에도 그 화면에 머무릅니다.

1. **오늘의 AI 코칭**  
   프로필의 출생연도로 나이와 연령대를 계산하고, 건강 상태, 4대 목표, 최근 7일 `daily_checkins`와 `location_logs`를 읽습니다. **오늘의 맞춤형 방향성 분석받기**를 누르면 `gemini-2.5-flash`가 ① 건강 관리 조언 ② 자산 관리 포인트 ③ 행복 및 성취감 향상 행동 지침을 만들고 `ai_coaching_logs`에 저장합니다. 조언 아래 **도움됨** / **어려움**은 `user_feedback` 컬럼을 갱신합니다.

2. **일일 루틴 체크인**  
   한국 시간 오늘 날짜를 기준으로 수면, 컨디션, 스트레스, 운동 여부와 내용, 지출액과 메모, 행복했던 일, 성취한 일을 저장합니다. 같은 날짜는 새로 쌓이지 않고 덮어씁니다.

3. **위치 로그 수동/테스트 기록**  
   자택, 직장, 운동시설, 야외/등산, 기타와 체류 시간(분)을 `location_logs`에 넣고 최근 이력을 표로 보여 줍니다. 단축어나 루틴을 연결하기 전에 이 화면으로 저장 형식을 확인할 수 있습니다.

4. **나의 프로필 및 4대 목표 설정**  
   출생연도, 건강 상태 및 특이사항, 건강·자산·행복·성취 목표를 저장하고 나중에 수정합니다. 프로필 행은 `id = me` 한 줄입니다.

나이는 `올해 - 출생연도`입니다. 생일 전날에는 만 나이보다 한 살 많게 나올 수 있습니다.

## 휴대폰에서 보기

PC와 휴대폰이 같은 Wi-Fi에 있을 때:

```powershell
streamlit run app.py --server.address 0.0.0.0 --server.port 8501
```

휴대폰 브라우저에서 `http://PC의내부IP:8501`로 엽니다. Windows 방화벽이 8501 포트를 물어보면 사설 네트워크만 허용하면 됩니다. 이 주소는 같은 망의 다른 기기에서도 열리므로, 집 밖 공개 배포용 설정이 아닙니다.

나중에 단축어에서 위치만 직접 남기려면 `service_role` 키를 단축어에 넣지 않는 편이 안전합니다. 그때는 별도 비밀 엔드포인트를 두는 쪽이 좋습니다. 형식만 확인할 때의 저장 예시는 아래와 같습니다.

```powershell
$headers = @{
  apikey = $env:SUPABASE_KEY
  Authorization = "Bearer $($env:SUPABASE_KEY)"
  "Content-Type" = "application/json"
  Prefer = "return=representation"
}
Invoke-RestMethod `
  -Method Post `
  -Uri "$env:SUPABASE_URL/rest/v1/location_logs" `
  -Headers $headers `
  -Body '{"place_type":"자택","duration_minutes":30}'
```

## 자주 막히는 곳

- **환경 변수가 없습니다**: `.env` 파일 이름과 세 변수 이름을 확인한 뒤 앱을 다시 실행합니다. 값 양쪽에 따옴표는 필요 없습니다.
- **테이블을 찾지 못했습니다**: 위 SQL을 SQL Editor에서 실행합니다. 빈 테이블은 오류가 아니고, "아직 기록이 없습니다"로 표시됩니다.
- **인증에 실패했습니다**: URL이 프로젝트 주소인지, 키가 `service_role`인지 확인합니다. `anon` 키는 RLS 때문에 읽기와 쓰기가 거부될 수 있습니다.
- **Gemini 키 또는 한도 오류**: AI Studio에서 키와 `gemini-2.5-flash` 사용 가능 여부를 확인합니다. 코칭 문장은 세 항목이 모두 있을 때만 저장합니다.
- **패키지를 찾을 수 없습니다**: 가상환경이 켜진 창에서 `pip install -r requirements.txt`를 다시 실행합니다.

이 코칭은 생활 정리용입니다. 진단이나 약 변경을 대신하지 않습니다.
