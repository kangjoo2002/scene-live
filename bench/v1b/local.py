"""Reproduce the Mac-only VU diagnostic without writing V1A files."""
import sys
from measure import setup, window, save
sys.path.insert(0,'bench')
import check

p=setup('mac')
before=check.check(p/'control.json')
save(p/'before.json',before)
try:
    for rate in (10,50,100):
        window(p,'B',rate,15,15,50,'warm')
    for pre in (15,50):
        window(p,'B',100,15,pre,50,'diagnostic')
finally:
    after=check.check(p/'control.json')
    save(p/'after.json',after)
    assert after==before
