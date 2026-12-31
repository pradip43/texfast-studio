FROM python:3.12-slim

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
      git \
      latexmk \
      poppler-utils \
      texlive-latex-base \
      texlive-latex-recommended \
      texlive-latex-extra \
      texlive-fonts-recommended \
      texlive-science \
      texlive-xetex \
      texlive-luatex \
      texlive-bibtex-extra \
      biber \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY . /app
EXPOSE 8765
CMD ["python3", "app.py", "--host", "0.0.0.0", "--port", "8765", "--projects-dir", "/data/projects"]
