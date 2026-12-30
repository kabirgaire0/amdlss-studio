FROM python:3.13-slim-trixie AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    FRAMELIFT_PORT=8766
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 1000 studio \
    && useradd --uid 1000 --gid studio --create-home studio \
    && install -d -o studio -g studio /app/.local /app/exports /inputs
WORKDIR /app
COPY server.py media.py radeon.py ./
COPY public/index.html public/style.css public/studio.js public/mark.svg public/alpine.png ./public/
USER studio

FROM base AS test
COPY test/test_studio.py ./test/
RUN python -m unittest discover -s test -v

FROM base AS studio
EXPOSE 8766
HEALTHCHECK --interval=15s --timeout=4s --start-period=15s --retries=3 \
  CMD ["python", "-c", "import os,http.client; c=http.client.HTTPConnection('127.0.0.1',int(os.environ['FRAMELIFT_PORT']),timeout=3); c.request('GET','/api/health'); raise SystemExit(c.getresponse().status!=200)"]
CMD ["python", "server.py", "--container"]
