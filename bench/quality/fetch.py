"""Download only the public fields used in the audit. Run from the project root."""
import csv
import json
import subprocess
from pathlib import Path
from urllib.parse import urlencode

cache = Path(".local/quality")
cache.mkdir(parents=True, exist_ok=True)
portal = "https://www.data.go.kr/download/"
areas = "https://raw.githubusercontent.com/southkorea/southkorea-maps/master/kostat/2013/json/skorea_municipalities_geo_simple.json"


def get(url):
    return json.loads(subprocess.check_output(
        ["curl", "-fsSL", "--compressed", "--retry", "2", "--max-time", "45", url]))


def fetch():
    header = get(portal + "columList.json?pk=15013106&ext=JSON")
    table = header["tableVO"]
    count = int(header["totalCount"])
    fields = ["EVENT_NM", "OPAR", "RDNMADR", "LONGITUDE", "LATITUDE", "EVENT_START_DATE"]
    records = []
    for page in range(1, (count + 9999) // 10000 + 1):
        params = dict(publicDataPk=15013106, colNmList=table["colNmList"], totalCount=count,
                      svcTableNm=table["svcTableNm"], perPage=10000, page=page)
        rows = get(portal + "standard.json?" + urlencode(params, doseq=True))
        for row in rows:
            if not set(fields).issubset(row):
                raise ValueError("Unexpected source columns")
            records.append([str(row[k] if row[k] is not None else "").replace('"', '').strip()
                            for k in fields])
    if not count or count != len(records):
        raise ValueError("Incomplete snapshot")
    boundaries = get(areas)
    with (cache / "events.csv").open("w", encoding="utf-8", newline="") as out:
        csv.writer(out).writerows(records)
    (cache / "areas.json").write_text(json.dumps(boundaries, ensure_ascii=False), encoding="utf-8")
    print(count, "events,", len(boundaries["features"]), "districts")


if __name__ == "__main__":
    fetch()
