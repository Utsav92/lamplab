#!/usr/bin/env python3
"""Tell the lamp that work finished:  tools/notify.py "tests passed" [--source "Claude Code"] [--failed]"""
import argparse, json, urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("title"); ap.add_argument("--source", default="Claude Code"); ap.add_argument("--failed", action="store_true")
ap.add_argument("--id", type=int); ap.add_argument("--port", type=int, default=8799)
a = ap.parse_args()
body = {"kind": "agent", "source": a.source, "title": a.title, "status": "failed" if a.failed else "done", "id": a.id}
urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:%d/event" % a.port, json.dumps(body).encode(),
                                              {"Content-Type": "application/json"}), timeout=5)
