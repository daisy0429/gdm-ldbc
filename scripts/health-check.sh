#!/bin/bash
set -e

# health-check.sh — GDM health check preflight script
# Checks: /ready, /live, /metrics HTTP endpoints + Bolt port connectivity

GDM_HOST=${GDM_HOST:-10.86.11.245}
GDM_PORT_HTTP=${GDM_PORT_HTTP:-9095}
GDM_PORT_BOLT=${GDM_PORT_BOLT:-7690}

ERRORS=0

echo "=== GDM Health Check ==="
echo "Host: $GDM_HOST"
echo "HTTP Port: $GDM_PORT_HTTP"
echo "Bolt Port: $GDM_PORT_BOLT"

# Check /ready
echo -n "Checking /ready ... "
if curl -fsS "http://${GDM_HOST}:${GDM_PORT_HTTP}/ready" > /dev/null 2>&1; then
    echo "OK"
else
    echo "FAIL"
    ERRORS=$((ERRORS + 1))
fi

# Check /live
echo -n "Checking /live ... "
if curl -fsS "http://${GDM_HOST}:${GDM_PORT_HTTP}/live" > /dev/null 2>&1; then
    echo "OK"
else
    echo "FAIL"
    ERRORS=$((ERRORS + 1))
fi

# Check /metrics
echo -n "Checking /metrics ... "
if curl -fsS "http://${GDM_HOST}:${GDM_PORT_HTTP}/metrics" | head -1 > /dev/null 2>&1; then
    echo "OK"
else
    echo "FAIL"
    ERRORS=$((ERRORS + 1))
fi

# Check Bolt port
echo -n "Checking Bolt port ${GDM_PORT_BOLT} ... "
if nc -z "$GDM_HOST" "$GDM_PORT_BOLT" > /dev/null 2>&1; then
    echo "OK"
else
    echo "FAIL"
    ERRORS=$((ERRORS + 1))
fi

if [ $ERRORS -gt 0 ]; then
    echo ""
    echo "Health check FAILED with $ERRORS error(s)"
    exit 1
fi

echo ""
echo "All health checks PASSED"
exit 0
