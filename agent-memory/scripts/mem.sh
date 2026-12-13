#!/usr/bin/env bash
# Agent Memory client for the Inkstub chain; see mem.py for usage.
exec python3 "$(dirname "$0")/mem.py" "$@"
