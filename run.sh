#!/bin/sh
cd "$(dirname "$0")" && exec .venv/bin/python app/server.py "$@"
