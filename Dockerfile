FROM python:3.12-alpine
WORKDIR /lab
COPY lab.py diameter.py index.html ./
USER 65534
ENV PYTHONDONTWRITEBYTECODE=1
CMD ["python","lab.py","mme"]
