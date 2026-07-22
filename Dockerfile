FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY pyproject.toml ./
RUN python -c "import subprocess,sys,tomllib; d=tomllib.load(open('pyproject.toml','rb'))['project']['dependencies']; subprocess.check_call([sys.executable,'-m','pip','install',*d])"
COPY recording_agent ./recording_agent
RUN pip install --no-deps .
RUN useradd --uid 1000 --create-home appuser
COPY config.toml ./config.toml
USER appuser
CMD ["recording-agent","--config","/app/config.toml"]
