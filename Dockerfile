FROM python:3.12-slim
WORKDIR /app
COPY wer ./wer
COPY data ./data
ENV PORT=8089
EXPOSE 8089
HEALTHCHECK CMD python -c "import urllib.request;urllib.request.urlopen('http://localhost:8089/health')" || exit 1
CMD ["python", "-m", "wer.server"]
