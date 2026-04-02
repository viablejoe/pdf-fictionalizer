#!/usr/bin/env bash
# deid_droplet.sh — backend for the DME de-identification Automator droplet.
#
# Called by Automator with one or more PDF paths as arguments (files dropped
# onto the app icon). Opens a Terminal window for each document so the operator
# can run the interactive PHI review and confirmation flow.
#
# See SETUP.md → "Mac app (drag-and-drop)" for Automator setup instructions.

set -uo pipefail

TOOL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TOOL="$TOOL_DIR/dme_deidentify.py"

# ── Sanity check ─────────────────────────────────────────────────────────────
if [[ ! -f "$TOOL" ]]; then
    osascript -e "display alert \"De-id tool not found\" \
        message \"dme_deidentify.py was not found in:\n$TOOL_DIR\n\nCheck that the Automator app is pointing at the right folder.\" \
        as critical"
    exit 1
fi

# ── Process each dropped file ─────────────────────────────────────────────────
for PDF in "$@"; do
    # Skip anything that is not a PDF (e.g. .DS_Store dragged along with files)
    case "${PDF##*.}" in
        pdf|PDF) ;;
        *) continue ;;
    esac

    if [[ ! -f "$PDF" ]]; then
        osascript -e "display notification \"Not found: $(basename "$PDF")\" \
            with title \"De-id: skipped\""
        continue
    fi

    OUT="${PDF%.*}_deid.pdf"

    # Write a temp launcher script.
    # This sidesteps nested quoting between bash → AppleScript → bash:
    # the only string crossing the AppleScript boundary is the simple
    # /tmp/deid_XXXXXX.sh path (no spaces, no special characters).
    TMP=$(mktemp /tmp/deid_XXXXXX.sh)

    {
        printf '#!/usr/bin/env bash\n'
        printf 'cd %q || exit 1\n'             "$TOOL_DIR"
        printf 'echo ""\n'
        printf 'echo "  Document : %s"\n'       "$(basename "$PDF")"
        printf 'echo "  Output   : %s"\n'       "$(basename "$OUT")"
        printf 'echo ""\n'
        printf 'python3 dme_deidentify.py %q %q --manifest\n' "$PDF" "$OUT"
        printf 'STATUS=$?\n'
        printf 'echo ""\n'
        printf 'if [ "$STATUS" -eq 0 ]; then\n'
        printf '    echo "✓  Saved to:"\n'
        printf '    echo "   %s"\n'             "$OUT"
        printf '    osascript -e %q\n' \
            "display notification \"$(basename "$OUT")\" with title \"De-id complete ✓\""
        printf 'else\n'
        printf '    echo "✗  Something went wrong — review the errors above."\n'
        printf '    osascript -e %q\n' \
            "display notification \"$(basename "$PDF") — check Terminal\" with title \"De-id failed ✗\""
        printf 'fi\n'
        printf 'echo ""\n'
        printf 'echo "Press any key to close this window."\n'
        printf 'read -rsk 1\n'
        printf 'rm -f %q\n' "$TMP"
    } > "$TMP"
    chmod +x "$TMP"

    # Open Terminal and run the launcher. Pass values via AppleScript argv
    # rather than embedding them in the script string to avoid quote escaping.
    osascript - "$TMP" "De-id: $(basename "$PDF")" <<'APPLESCRIPT'
on run argv
    set launcherPath to item 1 of argv
    set windowTitle  to item 2 of argv
    tell application "Terminal"
        activate
        set w to do script launcherPath
        delay 0.25
        set custom title of tab 1 of front window to windowTitle
    end tell
end run
APPLESCRIPT

done
