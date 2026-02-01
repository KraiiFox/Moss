#!/bin/bash
export PYTHONPATH=$PYTHONPATH:/app/share/moss
exec python3 /app/share/moss/main.py "$@"
