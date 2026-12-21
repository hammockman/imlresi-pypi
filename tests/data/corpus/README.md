# Test corpus: not field data

These files are test fixtures. **Don't load them into a database as
measurements, and don't send them to ResiAPI.**

They were made from real traces and `.Resi` files. The measured values,
settings and dates are real, but file names, tree ids, comments, coordinates
and instrument serials were replaced, because this repository is public. Any
result from them would be a duplicate of a real trace under a made-up name.

**Serials `PD400-90xx` and `PD500-90xx` aren't real instruments.** They have
no calibration, so ResiAPI refuses them (`Unknown instrument "PD400-9001"`).
That's intended: don't add one.

If you collect traces by searching disks, skip `tests/data/corpus`, or better,
skip those serials, which also catches copies kept elsewhere.

- `traces/`: single traces in each IML format, some with a reference parse
  (`.expected.json`) or an annotation (`.annotation.json`)
- `resi/`: `.Resi` files with the traces they were made from
- `manifest.json`: what each case covers, and what was replaced

`tools/build_corpus.py` builds the corpus, and `tests/test_corpus.py` is the
main test that uses it.
