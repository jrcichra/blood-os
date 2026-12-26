#!/bin/sh
# The TLS 1.2 interop check: it drives the kernel's client (test/tls12_e2e_driver.blood,
# built once and run against real servers over real TCP) and judges what comes back.
#
#   sh test/tls12_e2e.sh
#
# The matrix:
#   * openssl s_server, every offered suite against its matching certificate kind
#     (RSA suites with the RSA leaf, ECDSA suites with the ECDSA leaf), 1.2 only —
#     the handshake must open and the answer must arrive;
#   * the same server with the expired, wrong-host and rogue-CA leaves — every one
#     must be refused, with the reason naming the fault;
#   * gnutls-serv with both certificate kinds — the handshake must open and the
#     marker bytes must come through its --http mode;
#   * a tampering relay: a flipped key-exchange signature, a flipped certificate
#     record and a cut connection — each must be refused or reported as the end
#     of the transport, never trusted.
#
# Every server log is checked for decryption errors too: a case only passes when
# the server agrees the exchange was clean.
cd "$(dirname "$0")/.." || exit 1
BLOOD=${BLOOD:-$(command -v blood)}
[ -n "$BLOOD" ] && [ -x "$BLOOD" ] || { echo "tls12_e2e: no blood"; exit 1; }
command -v openssl >/dev/null || { echo "SKIPPED: tls12_e2e: no openssl command in the box"; exit 77; }
command -v python3 >/dev/null || { echo "SKIPPED: tls12_e2e: no python3 in the box"; exit 77; }
HAVE_GNUTLS=0
command -v gnutls-serv >/dev/null && HAVE_GNUTLS=1

ROOT=$(pwd)
PKI=$ROOT/build/tls12-e2e-pki
OUT=$ROOT/build/tls12-e2e-out.txt
fails=0
n=0

python3 test/tls12_vectors.py >/dev/null || { echo "tls12_e2e: vector generation failed"; exit 1; }
mkdir -p "$PKI/www"
printf '<html><body>BLOODOS-TLS12-E2E-OK marker page</body></html>\n' > "$PKI/www/marker.html"

: > "$OUT"
"$BLOOD" build bloodos.tls12.main -o "$ROOT/build/tls12_e2e" >/dev/null 2>&1 || { echo "tls12_e2e: harness build failed"; exit 1; }
HARNESS=$ROOT/build/tls12_e2e

PORT=18200
next_port() { PORT=$((PORT + 1)); }

wait_port() {
    i=0
    while [ $i -lt 60 ]; do
        if python3 -c "import socket; s=socket.create_connection(('127.0.0.1',$1),1); s.close()" 2>/dev/null; then
            return 0
        fi
        i=$((i + 1))
        sleep 0.1
    done
    return 1
}

LOG=$PKI/e2e-server.log
PIDF=$PKI/e2e-server.pid

start_ossl() { # start_ossl CERT KEY CIPHER
    (cd "$PKI/www" && exec openssl s_server -accept $PORT -cert "$PKI/$1" -key "$PKI/$2" \
        -www -tls1_2 -cipher "$3" > "$LOG" 2>&1) &
    echo $! > "$PIDF"
    wait_port $PORT
}

start_ossl_verify() { # start_ossl_verify CERT KEY CIPHER — the server asks for a client certificate
    (cd "$PKI/www" && exec openssl s_server -accept $PORT -cert "$PKI/$1" -key "$PKI/$2" \
        -www -tls1_2 -verify 1 -cipher "$3" > "$LOG" 2>&1) &
    echo $! > "$PIDF"
    wait_port $PORT
}

start_gnutls() { # start_gnutls CERT KEY
    gnutls-serv --port $PORT --x509certfile "$PKI/$1" --x509keyfile "$PKI/$2" \
        --priority "NORMAL:-VERS-ALL:+VERS-TLS1.2" \
        --http --httpdata "$PKI/www/marker.html" > "$LOG" 2>&1 &
    echo $! > "$PIDF"
    wait_port $PORT
}

wait_mitm() {
    i=0
    while [ $i -lt 60 ]; do
        if grep -q "listening" "$PKI/e2e-mitm.log" 2>/dev/null; then
            return 0
        fi
        i=$((i + 1))
        sleep 0.1
    done
    return 1
}

start_mitm() { # start_mitm MODE SERVER_PORT
    python3 test/tls12_mitm.py $PORT $2 "$1" > "$PKI/e2e-mitm.log" 2>&1 &
    echo $! > "$PIDF"
    wait_mitm
}

stop_server() {
    kill "$(cat "$PIDF")" 2>/dev/null
    wait "$(cat "$PIDF")" 2>/dev/null
    rm -f "${PIDF:?}"
}

run_harness() { # run_harness [HOST] [MODE]
    timeout 30 "$HARNESS" $PORT "${1:-test.example}" "${2:-http}" > "$OUT" 2>&1
}

note() { echo "tls12_e2e: $*"; }

want() { # want NAME SUBSTR — the harness output must contain SUBSTR
    n=$((n + 1))
    if grep -qF "$2" "$OUT"; then
        return 0
    fi
    echo "tls12_e2e: FAIL $1: no '$2' in the answer:"
    sed 's/^/    /' "$OUT" | head -6
    fails=$((fails + 1))
    return 1
}

want_not() { # want_not NAME SUBSTR — must NOT contain SUBSTR
    n=$((n + 1))
    if grep -qF "$2" "$OUT"; then
        echo "tls12_e2e: FAIL $1: found '$2' but it must not be there"
        fails=$((fails + 1))
        return 1
    fi
    return 0
}

server_clean() { # server_clean NAME — the server log must show no decryption error
    n=$((n + 1))
    if grep -qi "decryption failed\|bad record mac\|invalid decryption\|cipher operation failed" "$LOG"; then
        echo "tls12_e2e: FAIL $1: the server logged a decryption failure"
        fails=$((fails + 1))
        return 1
    fi
    return 0
}

# --- 1. openssl s_server: every suite against its certificate kind ------------
for row in \
    "ECDHE-ECDSA-AES128-GCM-SHA256 leaf-ec.crt leaf-ec.key ecdsa128" \
    "ECDHE-RSA-AES128-GCM-SHA256 leaf-rsa.crt leaf-rsa.key rsa128" \
    "ECDHE-ECDSA-AES256-GCM-SHA384 leaf-ec.crt leaf-ec.key ecdsa384" \
    "ECDHE-RSA-AES256-GCM-SHA384 leaf-rsa.crt leaf-rsa.key rsa384"; do
    set -- $row
    next_port
    note "openssl $1 with $2"
    if start_ossl "$2" "$3" "$1"; then
        run_harness
        want "openssl-$4" "HANDSHAKE-OK"
        want "openssl-$4-status" "200"
        stop_server
        server_clean "openssl-$4"
    else
        note "openssl $1 did not come up on $PORT"
        fails=$((fails + 1))
    fi
done

# --- 1b. openssl s_server -verify 1: the empty client certificate stands -----
next_port
note "openssl -verify 1 asks for a client certificate"
if start_ossl_verify leaf-rsa.crt leaf-rsa.key ECDHE-RSA-AES128-GCM-SHA256; then
    run_harness
    want "verify1" "HANDSHAKE-OK"
    stop_server
    server_clean "verify1"
else
    note "openssl -verify 1 did not come up on $PORT"
    fails=$((fails + 1))
fi

# --- 2. openssl s_server: the refusals ----------------------------------------
refuse_case() { # refuse_case NAME CERT KEY CIPHER SUBSTR
    next_port
    note "openssl refusal: $1"
    if start_ossl "$2" "$3" "$4"; then
        run_harness
        want "refuse-$1" "REFUSED"
        want "refuse-$1-reason" "$5"
        stop_server
    else
        note "openssl $1 did not come up on $PORT"
        fails=$((fails + 1))
    fi
}
refuse_case wronghost leaf-wronghost.crt leaf-ec.key ECDHE-ECDSA-AES128-GCM-SHA256 NameMismatch
refuse_case expired leaf-expired.crt leaf-ec.key ECDHE-ECDSA-AES128-GCM-SHA256 Expired
refuse_case rogue rogue-leaf.crt rogue-leaf.key ECDHE-RSA-AES128-GCM-SHA256 UnknownIssuer

# --- 3. gnutls-serv: both certificate kinds -----------------------------------
if [ "$HAVE_GNUTLS" -eq 0 ]; then
    note "the gnutls section does not run: no gnutls-serv in the box"
else
for row in "leaf-rsa.crt leaf-rsa.key gnutls-rsa" "leaf-ec.crt leaf-ec.key gnutls-ecdsa"; do
    set -- $row
    next_port
    note "gnutls with $1"
    if start_gnutls "$1" "$2"; then
        run_harness
        want "$3" "HANDSHAKE-OK"
        want "$3-marker" "BODY-MARKER-OK"
        stop_server
        server_clean "$3"
    else
        note "gnutls $3 did not come up on $PORT"
        fails=$((fails + 1))
    fi
done
fi

# --- 4. the tampering relay ----------------------------------------------------
mitm_case() { # mitm_case NAME MODE EXPECT_FN
    next_port
    MITM_PORT=$PORT
    next_port
    OSSL_PORT=$PORT
    note "mitm: $1"
    if start_ossl leaf-rsa.crt leaf-rsa.key ECDHE-RSA-AES128-GCM-SHA256; then
        SRVPID=$(cat "$PIDF")
        PORT=$MITM_PORT
        if start_mitm "$2" $OSSL_PORT; then
            run_harness
            "$3"
            kill "$(cat "$PIDF")" 2>/dev/null
            wait "$(cat "$PIDF")" 2>/dev/null
            rm -f "${PIDF:?}"
        else
            note "mitm $2 did not come up"
            fails=$((fails + 1))
        fi
        kill $SRVPID 2>/dev/null
        wait $SRVPID 2>/dev/null
    else
        note "mitm $1: the server did not come up"
        fails=$((fails + 1))
    fi
}

want_refused() { want "mitm-$1" "REFUSED"; }
want_cut() {
    n=$((n + 1))
    if grep -qE "TRANSPORT-ENDED|REFUSED" "$OUT"; then
        return 0
    fi
    echo "tls12_e2e: FAIL mitm-cut: the cut was not reported:"
    sed 's/^/    /' "$OUT" | head -6
    fails=$((fails + 1))
}
mitm_case "flipped key exchange signature" sigflip want_refused
mitm_case "flipped certificate record" recflip want_refused
mitm_case "cut connection" cut want_cut

# --- the verdict ---------------------------------------------------------------
if [ $fails -gt 0 ]; then
    note "$fails of $n checks failed"
    exit 1
fi
if [ "$HAVE_GNUTLS" -eq 0 ]; then
    note "SKIPPED: no gnutls-serv in the box, the gnutls section did not run"
    exit 77
fi
note "$n checks passed"
exit 0