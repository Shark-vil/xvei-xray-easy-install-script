FROM ghcr.io/xtls/xray-core:26.11.9@sha256:9812e382e229e9ed63fd179bf1a4e3fe244c12ff3ae4fd8128745d79c87575ab AS xray
FROM golang:1.25-alpine3.23 AS awg-build
RUN apk add --no-cache git build-base linux-headers
WORKDIR /src
RUN git init go && git -C go fetch --depth=1 https://github.com/amnezia-vpn/amneziawg-go.git 08fe3d33bbb116be09a6183d02609311b8b0c9e8 \
    && git -C go checkout --detach FETCH_HEAD \
    && cd go && go mod download && go mod verify && CGO_ENABLED=0 go build -trimpath -o /out/amneziawg-go .
RUN git init tools && git -C tools fetch --depth=1 https://github.com/amnezia-vpn/amneziawg-tools.git ee0f0a9aa34ff0a0da4b3433b9512781cfe02843 \
    && git -C tools checkout --detach FETCH_HEAD \
    && make -C tools/src && cp tools/src/wg /out/awg

FROM alpine:3.23 AS wstunnel-build
ARG TARGETARCH
RUN apk add --no-cache curl ca-certificates \
    && case "$TARGETARCH" in \
        amd64) arch=amd64; digest=512edf4e7bb64fc133522220123514868fae75b5bae4124b53e396787276aa23 ;; \
        arm64) arch=arm64; digest=148895f957a68be39e2b65d28c5f2065b9c58c4a0cfd48c560b2b3267f398464 ;; \
        *) echo "Unsupported WSS server architecture: $TARGETARCH" >&2; exit 1 ;; \
    esac \
    && archive="wstunnel_11.1.0_linux_${arch}.tar.gz" \
    && curl --fail --silent --show-error --location --retry 3 "https://github.com/erebe/wstunnel/releases/download/v11.1.0/$archive" -o /tmp/wstunnel.tar.gz \
    && echo "$digest  /tmp/wstunnel.tar.gz" | sha256sum -c - \
    && tar -xzf /tmp/wstunnel.tar.gz -C /tmp wstunnel \
    && chmod 0755 /tmp/wstunnel

FROM alpine:3.23 AS vpn-base
RUN apk add --no-cache iproute2 iptables
COPY start.sh /usr/local/bin/xvei-vpn
ENTRYPOINT ["/bin/sh", "/usr/local/bin/xvei-vpn"]

FROM vpn-base AS amneziawg
COPY --from=awg-build /out/ /usr/local/bin/

FROM vpn-base AS wireguard
RUN apk add --no-cache wireguard-go

FROM wireguard AS wireguard-wss
RUN apk add --no-cache ca-certificates
COPY --from=wstunnel-build /tmp/wstunnel /usr/local/bin/wstunnel

FROM amneziawg AS amneziawg-proxy
RUN apk add --no-cache ca-certificates socat
COPY --from=xray /usr/local/bin/xray /usr/local/bin/xray

FROM wireguard AS wireguard-proxy
RUN apk add --no-cache ca-certificates socat
COPY --from=xray /usr/local/bin/xray /usr/local/bin/xray

FROM wireguard-wss AS wireguard-wss-proxy
RUN apk add --no-cache socat
COPY --from=xray /usr/local/bin/xray /usr/local/bin/xray
