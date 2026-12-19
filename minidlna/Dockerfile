FROM alpine:3.24.1
RUN apk add --no-cache minidlna=1.3.3-r3
COPY run.sh /run.sh
RUN chmod a+x /run.sh
CMD ["sh", "/run.sh"]
