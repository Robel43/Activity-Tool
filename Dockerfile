FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 ACTIVITY_DATA=/data
ARG INSTALL_LOCAL_AI=0
ENV HF_HOME=/data/models/huggingface XDG_CACHE_HOME=/data/models/cache TORCH_HOME=/data/models/torch
WORKDIR /app
COPY requirements-local-ai.txt .
RUN if [ "$INSTALL_LOCAL_AI" = "1" ]; then apt-get update && apt-get install -y --no-install-recommends espeak-ng && rm -rf /var/lib/apt/lists/* && pip install --no-cache-dir -r requirements-local-ai.txt && python -m spacy download en_core_web_sm; fi
COPY requirements-local-ai-compat.txt .
RUN if [ "$INSTALL_LOCAL_AI" = "1" ]; then pip install --no-cache-dir -r requirements-local-ai-compat.txt; fi
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && groupadd --gid 1000 studio \
    && useradd --uid 1000 --gid studio --create-home studio \
    && mkdir -p /data && chown studio:studio /data
COPY --chown=studio:studio *.py ./
COPY --chown=studio:studio web ./web
COPY --chown=studio:studio templates ./templates
COPY --chown=studio:studio companion ./companion
COPY --chown=studio:studio tools ./tools
RUN python tools/fetch_axe.py
USER studio
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/healthz', timeout=3).close()"
CMD ["python", "server.py", "--host", "0.0.0.0", "--port", "8765"]
