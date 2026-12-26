"""Offline audit in a disposable PostGIS instance. No service DB or published ports."""
import csv
import hashlib
import io
import json
from pathlib import Path
import subprocess
import time
from statistics import median

from mapview import export

root = Path(__file__).parent
cache = Path(".local/quality")
provinces = dict(zip("서울특별시 부산광역시 대구광역시 인천광역시 광주광역시 대전광역시 울산광역시 세종특별자치시 경기도 강원도 충청북도 충청남도 전라북도 전라남도 경상북도 경상남도 제주특별자치도".split(),
                     "11 21 22 23 24 25 26 29 31 32 33 34 35 36 37 38 39".split()))
provinces.update({"전북특별자치도": "35", "강원특별자치도": "32"})


def district(addr, keys):
    words = addr.split()
    if not words:
        return ""
    province = provinces.get(words[0])
    if province == "29":
        return keys.get(("29","세종시"), "")
    for n in (3, 2):
        code = keys.get((province, "".join(words[1:n])))
        if code:
            return code
    return ""


def copy(table, rows):
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows(rows)
    return f"COPY {table} FROM STDIN CSV;\n" + out.getvalue() + "\\.\n"


def audit(container):
    def sql(src):
        return subprocess.check_output(["docker", "exec", "-i", container, "psql", "-XqAt",
                                        "-v", "ON_ERROR_STOP=1", "-U", "postgres"],
                                       input=src, text=True).strip().splitlines()
    for _ in range(80):
        if subprocess.run(["docker","exec",container,"pg_isready","-h","127.0.0.1","-U","postgres"],
                          stdout=subprocess.DEVNULL).returncode == 0:
            break
        time.sleep(.25)
    else:
        raise TimeoutError("DB unavailable")
    features = json.loads((cache/"areas.json").read_text())["features"]
    keys = {(p["code"][:2],p["name"]):p["code"] for p in (a["properties"] for a in features)}
    with (cache/"events.csv").open(newline="") as src:
        rows = [r+[district(r[2], keys)] for r in csv.reader(src)]
    setup = """CREATE EXTENSION IF NOT EXISTS postgis;
    CREATE TABLE raw(code text, body text);
    CREATE TABLE events(title text, venue text, addr text, lon float8, lat float8, day date, district text);
    """
    sql(setup + copy("raw",[(a["properties"]["code"],json.dumps(a["geometry"])) for a in features])
        + copy("events",rows) + (root/"check.sql").read_text())
    methods = {
        "box": "SELECT count(*) FROM valid WHERE NOT (lon BETWEEN 124 AND 132 AND lat BETWEEN 33 AND 39)",
        "district": "SELECT count(*) FROM valid JOIN districts USING(district) WHERE NOT ST_Covers(geom,pt)",
        "distinct": """WITH tested AS MATERIALIZED (
          SELECT district,lon,lat,ST_Covers(geom,ST_SetSRID(ST_MakePoint(lon,lat),4326)) AS ok
          FROM (SELECT DISTINCT district,lon,lat FROM valid) p JOIN districts USING(district))
          SELECT count(*) FROM valid JOIN tested USING(district,lon,lat) WHERE NOT ok"""
    }
    times = {k:[] for k in methods}
    for i in range(8):
        for k in (list(methods) if i%2 else reversed(methods)):
            plan = sql("EXPLAIN (ANALYZE,FORMAT JSON,TIMING OFF) "+methods[k])
            if i: times[k].append(json.loads("".join(plan))[0]["Execution Time"])
    counts = {k:int(sql(q)[0]) for k,q in methods.items()}
    assert counts["district"] == counts["distinct"]
    # Calibration controls are separate from all downloaded records.
    # Compare points guaranteed to be inside a polygon with points shifted to another district.
    controls = sql("""WITH samples AS (
        SELECT district,geom,ST_PointOnSurface(geom) AS pt FROM districts
    ), shifted AS (
        SELECT geom, pt, ST_Translate(pt,1,1) AS moved FROM samples
    ) SELECT count(*),count(*) FILTER (WHERE NOT ST_Covers(geom,pt)),
        count(*) FILTER (WHERE NOT ST_Covers(geom,moved)),
        count(*) FILTER (WHERE NOT(ST_X(moved) BETWEEN 124 AND 132 AND ST_Y(moved) BETWEEN 33 AND 39))
        FROM shifted""")
    print("synthetic: districts, rejected inside, rejected shift, box rejected shift", controls[0])
    print("events, missing, unmatched, outside, history alerts, review union, eligible")
    print(sql("""SELECT count(*),count(*) FILTER(WHERE pt IS NULL),
         count(*) FILTER(WHERE pt IS NOT NULL AND inside IS NULL),
         count(*) FILTER(WHERE NOT inside),count(*) FILTER(WHERE moved),
         count(*) FILTER(WHERE NOT inside OR moved),
         count(*) FILTER(WHERE inside AND NOT moved) FROM checks""")[0])
    # Keep the review queue local. Unknown districts are never classified as clean.
    report = sql("""COPY (
        SELECT title,venue,day,addr,lon,lat,district,inside,moved,
               CASE WHEN pt IS NULL THEN 'missing'
                    WHEN inside IS NULL THEN 'unmatched'
                    WHEN NOT inside OR moved THEN 'review'
                    ELSE 'pass' END AS decision
        FROM checks ORDER BY day,venue,title
    ) TO STDOUT WITH CSV HEADER""")
    (cache/"review.csv").write_text("\n".join(report)+"\n",encoding="utf-8")
    print("unique checks",sql("SELECT count(*) FROM (SELECT DISTINCT district,lon,lat FROM valid JOIN districts USING(district)) q")[0])
    print("method, flagged rows, median SQL ms, runs")
    for k,t in times.items(): print(k, counts[k], median(t), t)
    print("Uiseong: lon,lat,rows,box,district,history")
    cases=sql("""SELECT lon,lat,count(*),bool_and(lon BETWEEN 124 AND 132 AND lat BETWEEN 33 AND 39),
                bool_and(inside),bool_or(moved) FROM checks
                WHERE venue='의성문화회관' AND addr='경상북도 의성군 의성읍 충효로 88'
                GROUP BY lon,lat ORDER BY lon""")
    print(*cases,sep="\n")
    (cache/"cases.txt").write_text("\n".join(cases))
    export(cache,features,cases)
    for file in ["events.csv","areas.json"]:
        print(file, hashlib.sha256((cache/file).read_bytes()).hexdigest())


if __name__ == "__main__":
    db = subprocess.check_output(["docker","run","--rm","-d","--network=none",
         "-e","POSTGRES_HOST_AUTH_METHOD=trust","scene-native-db:17.12-3.6.4"],text=True).strip()
    try:
        audit(db)
    finally:
        subprocess.run(["docker","stop","-t","2",db],check=True,stdout=subprocess.DEVNULL)
