# The hosted edition of PennyTrack as one image (ADR 0038).
#
# Build it for linux/amd64, the only kind the host accepts. compose.yaml does
# that on a developer's computer. The base image is named by its fingerprint,
# so every build starts from the same files. Raise it on purpose.
FROM python:3.13.18-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f AS build
WORKDIR /build
COPY requirements-hosted.txt .
# Only ready-made packages whose fingerprints match. Nothing is compiled here.
RUN python -m pip install --no-cache-dir --disable-pip-version-check \
    --root-user-action=ignore --require-hashes --only-binary :all: \
    --target /app/packages -r requirements-hosted.txt \
    && rm -rf /app/packages/bin
COPY src /app/src
RUN python -m compileall -q --invalidation-mode unchecked-hash /app

# The operator's migration tool, for the throwaway database on a developer's
# computer only (compose.yaml). It is a separate image: the website's image
# below takes nothing from here (ADR 0037).
FROM build AS migrate
COPY requirements-operator.txt .
RUN python -m pip install --no-cache-dir --disable-pip-version-check \
    --root-user-action=ignore --require-hashes --only-binary :all: \
    --target /app/operator -r requirements-operator.txt
COPY migrations /app/migrations
COPY scripts/migrate_database.py scripts/invitations.py scripts/deleted_accounts.py /app/scripts/
ENV PYTHONPATH=/app/src:/app/packages:/app/operator PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
USER 10001:10001
CMD ["python", "scripts/migrate_database.py", "forward", "--yes"]

FROM python:3.13.18-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f
# An ordinary user without a home folder or a password. The files below belong
# to root, so the website cannot change its own code.
RUN groupadd --gid 10001 pennytrack \
    && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin pennytrack
# Python prepares its own library now, and the website's files above, so the
# website starts faster after it slept.
RUN python -m compileall -q --invalidation-mode unchecked-hash \
    -x "/(test|idlelib|tkinter|lib2to3|site-packages)/" /usr/local/lib/python3.13
COPY --from=build /app /app
COPY LICENSE /app/LICENSE
ENV PYTHONPATH=/app/src:/app/packages PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "pennytrack_hosted"]
