#!/bin/bash
# Double-click to scan the folder this file is sitting in
# (if the tool is on its own in a folder, it asks which folder to scan).
# Read-only - nothing is moved, changed or deleted.
# This copy HIDES folder and file names in the report (shows IDs instead).
cd "$(dirname "$0")" || exit 1
export FOLDER_INVENTORY_LAUNCHER="$(basename "$0")"
clear

if [ ! -f "./folder_inventory.py" ]; then
  echo
  echo "  The file \"folder_inventory.py\" must be in the same folder as this launcher."
  echo "  Copy both files (and keep them together), then try again."
elif python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' >/dev/null 2>&1; then
  python3 "./folder_inventory.py" "$@" --hide-names
else
  echo
  echo "  This tool needs Python 3, a free program. One-time setup:"
  echo
  echo "    - If a box popped up asking to install \"command line developer tools\","
  echo "      click Install, wait for it to finish, then double-click this launcher again."
  echo "    - Otherwise your browser will open python.org: click \"Download Python\","
  echo "      open the downloaded file, click through the installer,"
  echo "      then double-click this launcher again."
  open "https://www.python.org/downloads/macos/"
fi

echo
read -n 1 -s -r -p "  Press any key to close this window..."
echo
