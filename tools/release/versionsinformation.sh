#!/bin/bash
# Välj bara den aktuella versionen och de gemensamma uppdateringsråden.
set -euo pipefail
awk -v heading="## $1" '
    /^## / {
        version = ($0 == heading)
        if (version) count++
        show = version || ($0 == "## Uppdatera")
    }
    version && !/^## / && /[^[:space:]]/ { content = 1 }
    show { print }
    END {
        if (count != 1 || !content) {
            print "Skriv versionsinformation under en enda rubrik " heading > "/dev/stderr"
            exit 1
        }
    }
' tools/release/versionsinformation.md
