#!/usr/bin/env bash
set -Eeuo pipefail

: "${GITHUB_ENV:?GITHUB_ENV is missing}"

# Resolve the credential at request time so each step can supply its current token.
# An empty helper resets inherited helpers; quit prevents a missing token from
# falling back to another GitHub credential or an interactive login.
helper='!f() { if test "$1" = get; then if test -n "${VOEDGER_GIT_TOKEN:-}"; then printf "username=x-access-token\npassword=%s\n" "$VOEDGER_GIT_TOKEN"; else printf "quit=true\n"; fi; fi; }; f'
for url in https://github.com/voedger/voedger https://github.com/voedger/voedger.git; do
    git config --global --replace-all "credential.$url.helper" ""
    git config --global --add "credential.$url.helper" "$helper"
    git config --global "credential.$url.useHttpPath" true
done

prefix=github.com/voedger/voedger
for setting in GOPRIVATE GONOPROXY GONOSUMDB; do
    patterns=$(go env "$setting")
    if [ "$setting" = GOPRIVATE ]; then
        patterns=${patterns:-github.com/untillpro/*}
    elif [ -z "$patterns" ]; then
        # An unset override inherits the updated GOPRIVATE in subsequent steps.
        continue
    fi
    case ",$patterns," in
        *",$prefix,"*) ;;
        *) patterns="${patterns:+$patterns,}$prefix" ;;
    esac
    printf '%s=%s\n' "$setting" "$patterns" >> "$GITHUB_ENV"
done
printf 'GIT_TERMINAL_PROMPT=0\n' >> "$GITHUB_ENV"
