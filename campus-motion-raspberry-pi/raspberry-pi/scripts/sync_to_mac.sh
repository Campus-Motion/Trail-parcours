#!/bin/bash
set -euo pipefail
SOURCE="/home/pi/campusmotion/fit_files/"
DESTINATION="bogdankulyk@MacBook-Pro-de-Bogdan.local:/Users/bogdankulyk/CampusMotion/fit_files/"
rsync -ac --protocol=29 \
    --rsync-path=/usr/bin/rsync \
    --timeout=20 \
    -e "ssh -i /home/pi/.ssh/campusmotion_mac -o BatchMode=yes -o ConnectTimeout=10" \
    "$SOURCE" "$DESTINATION"
