#!/bin/sh
echo 524288 > /proc/sys/fs/inotify/max_user_watches
cat > /tmp/minidlna.conf <<EOF
media_dir=/media
friendly_name=Chudan
port=8200
EOF

exec minidlnad -d -f /tmp/minidlna.conf