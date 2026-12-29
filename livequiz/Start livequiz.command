#!/bin/bash

cd "$(dirname "$0")/.." || exit 1
/usr/bin/python3 livequiz/server.py --port 0 --open
status=$?

if [ "$status" -ne 0 ]; then
    echo
    read -r -p "Druk op Enter om dit venster te sluiten."
fi

exit "$status"
