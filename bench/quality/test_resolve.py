import csv
import unittest
from itertools import combinations
from resolve import Place, candidates, compare, compact, distance, cache


class ResolveTest(unittest.TestCase):
    def test_halls(self):
        hall = Place("문화회관 대공연장", "서울시 중구 길 1", 127, 37)
        for label in ("문화회관 소공연장", "문화회관 대공연장 로비"):
            self.assertFalse(compare(hall,hall._replace(name=label))[0]["conservative"])
        self.assertTrue(compare(hall,hall._replace(name="문화회관대공연장",address="서울시 중구 길1"))[0]["conservative"])
        self.assertFalse(compare(hall,hall._replace(lon=128))[0]["conservative"])

    def test_no_transitive_merge(self):
        a = Place("백조홀", "축제장길 66", 128, 36)
        b,c = a._replace(lat=36.0007),a._replace(lat=36.0014)
        self.assertTrue(compare(a,b)[0]["conservative"])
        self.assertTrue(compare(b,c)[0]["conservative"])
        self.assertFalse(compare(a,c)[0]["conservative"])

    def test_distinct_coordinates_and_unknown_address(self):
        a = Place("소극장", "", 127, 37)
        b = a._replace(lon=127.0001)
        self.assertEqual(len(list(candidates([a,b]))),1)
        self.assertFalse(compare(a,b)[0]["conservative"])

    @unittest.skipUnless((cache/"events.csv").exists(),"run fetch.py first")
    def test_sweep_vs_all_pairs(self):
        with (cache/"events.csv").open(encoding="utf-8",newline="") as src:
            places = {Place(n,a,float(x),float(y)) for _,n,a,x,y,_ in csv.reader(src) if x and y and n}
        addresses = {p:compact(p.address) for p in places}
        expected = {frozenset((a,b)) for a,b in combinations(places,2)
                    if (addresses[a] and addresses[a]==addresses[b]) or distance(a,b)<=100}
        actual = [frozenset(pair) for pair in candidates(places)]
        self.assertEqual(expected,set(actual))
        self.assertEqual(len(actual),len(expected))


if __name__=="__main__":
    unittest.main()
