bump: patch
ship: yes
kind: fixed

The meshset evaluation's summary now counts reading independence (issue #2326). A run's denominated readings could stand in the record as several readings while carrying one draw's evidence — the production reviewer as configured is deterministic, and the #2176 diagnosis's three readings per entry proved to be one review recorded three times, with nothing in the runner noticing. The aggregate in `tools/meshset/run.py` now takes a reading's identity from its review's answers and explanation, byte for byte: rows sharing an identity are one reading recorded more than once, the bar's fractions (the catch line, the suspicion majority, the unparseable share) are taken over the distinct count, and each entry's record carries its nominal count beside its distinct count, names the set non-independent, and stands its duplicate groups, with the non-independent entries named at the summary's head. A set whose readings are all distinct scores exactly as before.
