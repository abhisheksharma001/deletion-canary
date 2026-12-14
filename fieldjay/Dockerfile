# Fieldjay (fieldjay-coding) built from one pinned commit. Stage 1 needs the internet (git clone + crates.io); the test runs do not.
# The rust image is the one-per-Debian-release tag, pinned by digest (read from the registry on 2026-12-14). Stage 2 is the same base as the other tools.
FROM rust:1.95-trixie@sha256:f49565f188ee00bc2a18dd418183f2c5f23ef7d6e691890517ed341a598f67c3 AS build
ARG FIELDJAY_COMMIT=ed75828237b7acc0a612586099498d4d3398730d
RUN git clone --quiet https://github.com/abhisheksharma001/memory-kingdom.git /src \
 && cd /src && git checkout --quiet "$FIELDJAY_COMMIT" \
 && test "$(git rev-parse HEAD)" = "$FIELDJAY_COMMIT"
WORKDIR /src/engine
RUN cargo build --release --locked --bin fieldjay-coding

FROM python:3.12-slim
ARG FIELDJAY_COMMIT=ed75828237b7acc0a612586099498d4d3398730d
COPY --from=build /src/engine/target/release/fieldjay-coding /usr/local/bin/fieldjay-coding
# smoke check that the binary runs on this base (HOME is a scratch folder; `growth` only reads) + a record of what was built
RUN HOME=/tmp fieldjay-coding growth \
 && { echo "memory-kingdom commit $FIELDJAY_COMMIT"; sha256sum /usr/local/bin/fieldjay-coding; } > /fieldjay-build.txt
WORKDIR /work
