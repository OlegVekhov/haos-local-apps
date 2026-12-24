FROM alpine:3.24.1
RUN apk add --no-cache tzdata jq vdirsyncer=0.20.0-r2 py3-aiohttp-oauthlib=0.1.0-r1
COPY reply.py /reply.py
COPY guard.py /guard.py
COPY run.sh /run.sh
RUN chmod a+x /run.sh
CMD ["sh", "/run.sh"]
