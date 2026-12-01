# Version en ligne de la démo (Cloud Run) : une démo par visiteur, mode Pi désactivé.
# Les résultats attendus (evaluation/) et les tests ne sont pas copiés dans l'image.
FROM python:3.12-slim

WORKDIR /app
COPY app.py ./
COPY cellule ./cellule
COPY web ./web
COPY donnees ./donnees
COPY schemas ./schemas
COPY docs/schema-corpo-achats-finance.png ./docs/

ENV PYTHONUNBUFFERED=1 \
    CELLULE_PUBLIC=1 \
    CELLULE_SESSIONS=/tmp/cellule-sessions

RUN useradd --create-home cellule
USER cellule

CMD ["python", "app.py", "--public"]
