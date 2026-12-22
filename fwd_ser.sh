stty -F /dev/pts/10 raw -echo
ssh -T pi@10.7.0.6 \
     'socat -d -d PTY,raw,echo=0,wait-slave,link=/tmp/mk404,mode=0600 STDIO' \
     < /dev/pts/10 > /dev/pts/10