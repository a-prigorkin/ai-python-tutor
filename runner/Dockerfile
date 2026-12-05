FROM python:3.13-slim@sha256:09a17cad02668ae61ece136b4fd36ac3849e14f670ebedb637ea3e15580525bc
COPY worker.py /worker.py
USER 65534:65534
WORKDIR /tmp
ENTRYPOINT ["python", "-I", "-u", "/worker.py"]
