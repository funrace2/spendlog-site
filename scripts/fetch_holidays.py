"""한국천문연구원 특일 정보 API에서 공휴일을 받아 data/holidays.json을 만든다.

- 작년·올해·내년을 받는다 (FROM_YEAR를 주면 그해부터). 받아오지 못한 해(아직 발표 전, 오류)는
  이전 파일 내용을 그대로 둔다.
- 이름은 앱 달력 표기에 맞춘다 (1월1일 → 신정, 기독탄신일 → 성탄절, 설날·추석 앞뒤 → 연휴).
- 내용이 그대로여도 7일마다 checkedAt을 갱신한다. 공개 저장소는 60일 동안 변경이 없으면
  예약 작업이 꺼지기 때문이다.

사용: KASI_API_KEY=... python3 scripts/fetch_holidays.py data/holidays.json
"""
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

API = "https://apis.data.go.kr/B090041/openapi/service/SpcdeInfoService/getRestDeInfo"
KST = dt.timezone(dt.timedelta(hours=9))

RENAME = {"1월1일": "신정", "기독탄신일": "성탄절"}


def short_name(name: str) -> str:
    """달력 칸이 작아서 긴 이름은 줄인다."""
    name = RENAME.get(name, name)
    if name.startswith("대체공휴일"):
        return "대체공휴일"   # "대체공휴일(삼일절)" → 칸에 들어가게
    if "지방선거" in name:
        return "지방선거"
    if "국회의원" in name:
        return "총선"
    if "대통령" in name:
        return "대선"
    return name


def fetch_year(key: str, year: int) -> list[dict] | None:
    query = urllib.parse.urlencode(
        {"serviceKey": key, "solYear": year, "numOfRows": 100, "_type": "json"})
    try:
        with urllib.request.urlopen(f"{API}?{query}", timeout=30) as res:
            raw = res.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        print(f"{year}: HTTP {e.code} → 건너뜀: {e.read().decode('utf-8', 'replace')[:300]}", file=sys.stderr)
        return None
    except (urllib.error.URLError, TimeoutError) as e:
        print(f"{year}: 연결 실패 {e} → 건너뜀", file=sys.stderr)
        return None
    try:
        body = json.loads(raw)["response"]
    except (json.JSONDecodeError, KeyError):
        print(f"{year}: JSON이 아닌 응답 → 건너뜀: {raw[:200]}", file=sys.stderr)
        return None
    code = body.get("header", {}).get("resultCode")
    if code not in ("00", "0000"):
        print(f"{year}: 오류 {code} {body.get('header')} → 건너뜀", file=sys.stderr)
        return None
    items = body.get("body", {}).get("items") or {}
    items = items.get("item", []) if isinstance(items, dict) else []
    if isinstance(items, dict):
        items = [items]
    days = []
    for it in items:
        if it.get("isHoliday") != "Y":
            continue
        d = str(it["locdate"])
        days.append({"date": f"{d[:4]}-{d[4:6]}-{d[6:]}", "name": short_name(it["dateName"].strip())})
    days.sort(key=lambda x: x["date"])
    mark_long_holidays(days)
    return days or None


def mark_long_holidays(days: list[dict]) -> None:
    """설날·추석은 사흘 모두 같은 이름으로 오므로, 가운데(당일)만 남기고 앞뒤는 '연휴'로."""
    for name in ("설날", "추석"):
        idx = [i for i, d in enumerate(days) if d["name"] == name]
        if len(idx) == 3:
            days[idx[0]]["name"] = days[idx[2]]["name"] = f"{name} 연휴"


def main() -> None:
    path = sys.argv[1]
    # Encoding 키(%2B 같은 글자 포함)를 넣어도 되게 한 번 풀어 둔다. urlencode가 다시 인코딩한다.
    key = urllib.parse.unquote(os.environ["KASI_API_KEY"].strip())
    try:
        with open(path, encoding="utf-8") as f:
            old = json.load(f)
    except FileNotFoundError:
        old = {"years": {}}

    years = dict(old.get("years", {}))
    fetched = 0
    this_year = dt.datetime.now(KST).year
    start = int(os.environ.get("FROM_YEAR") or this_year - 1)
    for year in range(min(start, this_year - 1), this_year + 2):
        got = fetch_year(key, year)
        if got:
            years[str(year)] = got
            fetched += 1
            print(f"{year}: 공휴일 {len(got)}일")
    if fetched == 0:
        sys.exit("한 해도 받지 못함 (키·접근 제한 확인 필요)")

    now = dt.datetime.now(KST).replace(microsecond=0)
    checked = old.get("checkedAt")
    stale = not checked or now - dt.datetime.fromisoformat(checked) > dt.timedelta(days=7)
    changed = years != old.get("years")
    if not changed and not stale:
        print("변경 없음")
        return
    out = {
        "source": "한국천문연구원 특일 정보 (공공데이터포털)",
        "checkedAt": now.isoformat(),
        "years": dict(sorted(years.items())),
    }
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
        f.write("\n")
    print("저장함" + (" (내용 바뀜)" if changed else " (확인 시각만)"))


if __name__ == "__main__":
    main()
