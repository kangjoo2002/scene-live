"""Produce an offline district map and a small shareable point layer."""
import json
from math import asinh, radians, tan


def project(lon, lat):
    return (50+(lon-124)*70, 30+4010*(asinh(tan(radians(42)))-asinh(tan(radians(lat)))))


def export(cache, features, cases):
    paths=[]
    for area in features:
        g=area["geometry"]
        polygons=[g["coordinates"]] if g["type"]=="Polygon" else g["coordinates"]
        color="#a7d5fb" if area["properties"]["name"]=="의성군" else "#e1e8ed"
        for polygon in polygons:
            d="".join("M"+" ".join("%.1f,%.1f"%project(*p) for p in ring)+"Z" for ring in polygon)
            paths.append(f'<path fill="{color}" stroke="white" stroke-width=".55" fill-rule="evenodd" d="{d}"/>')
    geo=[]
    for row in cases:
        lon,lat,n,box,inside,history=row.split("|")
        point=[float(lon),float(lat)]
        x,y=project(*point)
        state="미확인" if not inside else ("경계 내" if inside=="t" else "경계 밖")
        color={"경계 내":"#00775f","경계 밖":"#c6402d","미확인":"#626262"}[state]
        label=f"{state} · {n}건"
        paths.append(f'<g class="point"><title>{lon}, {lat}</title><circle cx="{x}" cy="{y}" r="8" fill="{color}" stroke="white" stroke-width="2"/><text x="{x+15}" y="{y+5}" fill="{color}">{label}</text></g>')
        geo.append(dict(type="Feature",geometry=dict(type="Point",coordinates=point),
                        properties={"marker-color":color,"행사 수":int(n),"의성군 경계":state,
                                    "이력 경고":history=="t","사각형 안":box=="t"}))
    (cache/"uiseong.geojson").write_text(json.dumps(dict(type="FeatureCollection",features=geo),
                                         ensure_ascii=False,indent=2)+"\n")
    (cache/"map.html").write_text("""<!doctype html><html lang="ko"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>의성문화회관 좌표 검수</title>
    <style>body{font:16px system-ui;color:#182a3c;max-width:900px;margin:24px auto;padding:0 16px}
    svg{background:#f5f8fb;width:100%;max-height:70vh;font:bold 18px system-ui}
    text{paint-order:stroke;stroke:#f5f8fb;stroke-width:4px}small{color:#4c6276}</style>
    <h1>같은 주소에 기록된 좌표</h1>
    <p>의성문화회관 · 경상북도 의성군 의성읍 충효로 88</p>
    <svg viewBox="0 0 900 850" aria-label="의성군 경계 포함 여부에 따른 좌표별 행사 수">"""
    +"".join(paths)+"""</svg><small>전국공연행사정보표준데이터 · 통계청 2013 시군구 간략 경계
    (southkorea-maps) · 경계 내 포함 여부만 나타내며 실제 건물 위치는 별도 확인이 필요합니다.</small></html>""")
