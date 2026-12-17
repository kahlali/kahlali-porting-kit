# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Hsin-Hsien Lee
#
# kahlali-port-builder: turns a Python project (cel-app.toml) into an APK with Chaquopy.
# Build context = repository root. Let kahlali-build build it (it passes the versions and labels the image with a hash of
# its inputs; an image without that label is rebuilt on the next run).
#
# This image contains Ubuntu packages (OpenJDK 17, Python 3.10) and Gradle, installed when you build it.
# It does NOT contain the Android SDK: that is downloaded from Google on first use into the /cache volume,
# SHA-256-checked, and you accept Google's licenses yourself (see README).
# Proxy: kahlali-build passes HTTP(S)_PROXY / NO_PROXY as build args; Docker treats these as predefined ARGs
# (apt-get and curl below use them, and they are not stored in the image history).
ARG BASE_IMAGE=ubuntu:22.04
FROM ${BASE_IMAGE}

ARG GRADLE_VERSION=9.4.1
ARG GRADLE_SHA256=2ab2958f2a1e51120c326cad6f385153bb11ee93b3c216c5fccebfdfbb7ec6cb
ARG BUILD_PYTHON_VERSION=3.10

ENV DEBIAN_FRONTEND=noninteractive LANG=C.UTF-8
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      openjdk-17-jdk-headless python3 python3-tomli ca-certificates curl unzip \
 && rm -rf /var/lib/apt/lists/*

RUN curl -fsSL -o /tmp/gradle.zip "https://services.gradle.org/distributions/gradle-${GRADLE_VERSION}-bin.zip" \
 && echo "${GRADLE_SHA256}  /tmp/gradle.zip" | sha256sum -c - \
 && unzip -q /tmp/gradle.zip -d /opt \
 && ln -s "/opt/gradle-${GRADLE_VERSION}/bin/gradle" /usr/local/bin/gradle \
 && rm /tmp/gradle.zip

# Chaquopy needs "python<major.minor>" on PATH as the build interpreter (same minor as the app).
RUN command -v "python${BUILD_PYTHON_VERSION}"

# Keep each COPY on one line without flags: tools/builder-inputs.sh reads these lines (kahlali-build rebuilds the image
# when one of these files changes).
COPY builder/cel_build.py builder/cel_proxy.py builder/versions.env brand.toml tools/brand.py /opt/kahlali/
COPY template /opt/kahlali/template
LABEL org.opencontainers.image.title="kahlali-port-builder" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.description="Build an Android APK from a Linux Python app for Kahlali (Chaquopy). Android SDK not included; downloaded on first use."
WORKDIR /src
ENTRYPOINT ["python3", "/opt/kahlali/cel_build.py"]
CMD ["build"]
