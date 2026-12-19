# FlowScan (self-hosted)

Files
- index.html: the dashboard. Reads data.json.
- fetch_data.py: builds data.json (end-of-day prices + options chains -> GEX, levels, flow proxy, IV z-score).
- .github/workflows/update-data.yml: runs fetch_data.py every weekday after the close and commits data.json.
- data.json: a DEMO file so the page works before the first real run. It is overwritten automatically.

Run locally
  pip install yfinance
  python fetch_data.py            # or: python fetch_data.py --demo
  python -m http.server 8000      # then open http://localhost:8000

Notes
- Data comes from Yahoo Finance through the unofficial yfinance library: free, but it can break or throttle, and Yahoo's terms apply. For personal use only.
- GEX, flow and IV use the nearest monthly expiry only. Flow is a call-minus-put dollar-volume proxy, not institutional sweep data.
- To change the symbol list, edit ETFS / SECS / STOCKS in fetch_data.py (and the matching lists near the top of index.html's script).
