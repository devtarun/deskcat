# What tools/linux.py builds deskcat for Linux in. A program runs on systems as old as the one it was built on, or newer,
# so this is an old Ubuntu, with a new Python and Ubuntu's own Tk.
FROM ubuntu:22.04
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    build-essential ca-certificates curl pkg-config binutils tk-dev zlib1g-dev libffi-dev libssl-dev && rm -rf /var/lib/apt/lists/*
ARG PYTHON=3.14.11
ARG SUM=f5ef0f2eee3292c1f4bc08318f5325fa1fbb050d1f1182ec44f261492281a1c4
RUN curl -fsSL "https://www.python.org/ftp/python/$PYTHON/Python-$PYTHON.tgz" -o /tmp/python.tgz && echo "$SUM  /tmp/python.tgz" | sha256sum -c \
    && mkdir /tmp/python && tar xzf /tmp/python.tgz -C /tmp/python --strip-components 1 && cd /tmp/python \
    && ./configure --enable-shared --prefix=/opt/python LDFLAGS=-Wl,-rpath,/opt/python/lib > /dev/null && make -j"$(nproc)" > /dev/null 2>&1 \
    && make install > /dev/null && rm -rf /tmp/python* && /opt/python/bin/python3 -c "import tkinter, ctypes, zlib, ssl"
RUN /opt/python/bin/python3 -m pip install --no-cache-dir --root-user-action ignore pyinstaller==6.22.3
