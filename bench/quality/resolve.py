"""Compare venue pairs, retaining raw identities and coordinates for review."""
import csv
import json
import math
import re
import unicodedata
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from itertools import combinations
from pathlib import Path
from typing import NamedTuple

root = Path(__file__).parent
cache = Path(".local/quality")


def compact(text):
    return "".join(unicodedata.normalize("NFKC", text).casefold().split())


def normalize(name):
    return re.sub(r"제(?=\d+전시실$)", "", compact(name))


class Place(NamedTuple):
    name: str
    address: str
    lon: float
    lat: float


def distance(a, b):
    x, y, u, v = map(math.radians, (a.lon, a.lat, b.lon, b.lat))
    h = math.sin((v-y)/2)**2 + math.cos(y)*math.cos(v)*math.sin((u-x)/2)**2
    return 12742000 * math.asin(math.sqrt(min(h, 1)))


def candidates(places):
    # A latitude sweep also finds nearby venues across address boundaries.
    ordered = sorted(places, key=lambda p: (p.lat,p.lon,p.name,p.address))
    streets = defaultdict(list)
    for i, a in enumerate(ordered):
        address = compact(a.address)
        if address:
            for b in streets[address]:
                yield a,b
            streets[address].append(a)
        for j in range(i-1,-1,-1):
            b = ordered[j]
            if a.lat-b.lat > math.degrees(100/6371000):
                break
            if address and address == compact(b.address):
                continue
            if distance(a,b) <= 100:
                yield a,b


def compare(a,b):
    meters = distance(a,b)
    left,right = normalize(a.name),normalize(b.name)
    x,y = sorted([left,right])
    ratio = SequenceMatcher(None,x,y,autojunk=False).ratio()
    same_address = bool(compact(a.address)) and compact(a.address)==compact(b.address)
    match = bool(left) and same_address and meters<=100 and left==right
    return {"coordinate": meters==0, "similarity": meters<=100 and ratio>=.85,
            "conservative": match},meters,ratio


def evaluate(by_label):
    with (root/"pairs.csv").open(encoding="utf-8") as src:
        pairs = list(csv.DictReader(src))
    totals = defaultdict(Counter)
    for pair in pairs:
        left,right = [by_label[pair["address"],pair[k]] for k in ("left","right")]
        if not left or not right:
            raise ValueError(f"Missing evaluation case: {pair}")
        # Compare labels across their observed locations, once per pair.
        predictions = [compare(a,b)[0] for a in left for b in right]
        for method in predictions[0]:
            positive = any(p[method] for p in predictions)
            correct = positive == bool(int(pair["same"]))
            totals[method][("T" if correct else "F")+("P" if positive else "N")] += 1
            pair[method] = int(positive)
    with (cache/"evaluated.csv").open("w",encoding="utf-8",newline="") as out:
        writer = csv.DictWriter(out,fieldnames=pairs[0],lineterminator="\n")
        writer.writeheader()
        writer.writerows(pairs)
    for method,counts in totals.items():
        print(method, {k:counts[k] for k in ["TP","FP","FN","TN"]})


def run():
    with (cache/"events.csv").open(encoding="utf-8",newline="") as src:
        rows = list(csv.reader(src))
    places = {Place(n,a,float(x),float(y)) for _,n,a,x,y,_ in rows if x and y and n}
    labels = defaultdict(set)
    for p in places:
        labels[p.address,p.name].add(p)
    counts = Counter()
    with (cache/"candidates.csv").open("w",encoding="utf-8",newline="") as out:
        writer = csv.writer(out)
        writer.writerow(["name1","addr1","lon1","lat1","name2","addr2","lon2","lat2","meters","ratio","decision"])
        for a,b in candidates(places):
            rules,meters,ratio = compare(a,b)
            decision = "match" if rules["conservative"] else "review" if ratio>=.85 else "separate"
            counts[decision]+=1
            writer.writerow([*a,*b,round(meters,2),round(ratio,3),decision])
    print("observations",len(places),"candidates",sum(counts.values()),dict(counts))
    evaluate(labels)
    export_examples(rows)


def export_examples(rows):
    """Bind reviewed identities to exact source occurrences. Never guess new coordinates."""
    locations = defaultdict(set)
    for title,venue,addr,x,y,day in rows:
        if x and y:
            locations[day,title,venue].add((addr,float(x),float(y)))
    with (root/"reviewed.csv").open(encoding="utf-8") as src:
        reviewed = list(csv.DictReader(src))
    groups = defaultdict(list)
    for row in reviewed:
        key = row["day"],row["show"],row["venue"]
        found = locations[key]
        if len(found)!=1:
            raise ValueError(f"Missing or ambiguous occurrence: {key}")
        groups[row["city"],row["title"],*next(iter(found))].append(row)
    cases = []
    for (city,title,address,x,y),group in groups.items():
        if len({r["place_id"] for r in group}) < 2:
            raise ValueError(f"Recheck shared point: {city}")
        shared = len({r["site_id"] for r in group})==1
        pins = [dict(id=r["place_id"],label=r["venue"],show=r["show"],day=r["day"]) for r in group]
        cases.append(dict(city=city,title=title,address=address,point=[x,y],
                          decision="shared" if shared else "withhold",
                          reason=group[0]["reason"],source=group[0]["source"],pins=pins))
        print(city,[p["id"] for p in pins],cases[-1]["decision"])
    (cache/"venues.json").write_text(json.dumps(cases,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


if __name__ == "__main__":
    run()
