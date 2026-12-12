# Avito.ma listing parser

Collect public listings from Avito.ma and export them as JSON Lines. The parser
deduplicates listings by ID, skips cards with the premium crown badge, and
reports how many of the observed listings fall within the selected time window.

## Install

Python 3.10+ and Google Chrome are required for live collection. Chrome is
optional when processing saved pages.

```sh
python3 -m pip install -r requirements.txt
```

## Run

```sh
python3 parser.py --pages 2 --hours 24
python3 parser.py --pages 2 --hours 24 --seller private
```

Use `--seller private` to apply the site's private seller filter.
Run `python3 parser.py --help` for all options.

## Process saved pages

The optional extension in `chrome/` captures cards from public search pages.
Load that folder as an unpacked extension from `chrome://extensions`, open the
Avito.ma search results, choose the number of pages, and start collection.
The extension saves one HTML file per page. You can also use pages saved
directly from the browser.

```sh
python3 parser.py --html page-1.html page-2.html
```

For private listings, apply the private seller filter before saving and include
`--seller private` in the command. Extension snapshots preserve capture time.
For plain HTML files, the parser uses the file modification time when interpreting
relative dates.

## Output

- `data/ads.jsonl` contains listings with the title, URL, price, location, and
  public seller name where available.
- `data/stats.json` contains page counts, seller classifications, and time-window
  counts in UTC. The counts describe the observed sample.

If Avito.ma denies access to a later page, the parser keeps the collected
listings, records the error, and exits with a nonzero status. If it cannot
read any pages, only the status file is updated. Check that file before
using an earlier listing export.
