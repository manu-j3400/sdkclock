#!/usr/bin/env bash
# Runs pqcfit and sdkclock for the "Firmware CRA check" GitHub Action.
# Inputs come from the environment (set by action.yml); see action.yml for meanings.
set -u
path="${FCC_PATH:-.}"
out="${FCC_OUT:?}"
mkdir -p "$out"
summary="${GITHUB_STEP_SUMMARY:-/dev/null}"

# 1. Post-quantum crypto inventory (pqcfit)
pq_args=("$path" --cbom "$out/cbom.cdx.json" --sarif "$out/pqcfit.sarif" --md "$out/pqcfit.md"
         --json "$out/pqcfit.json" --fail-on "${FCC_PQC_FAIL_ON:-never}")
[ -n "${FCC_CHIP:-}" ] && pq_args+=(--chip "$FCC_CHIP")
[ -n "${FCC_LINK:-}" ] && pq_args+=(--link "$FCC_LINK")
pqcfit "${pq_args[@]}" > "$out/pqcfit.log" 2>&1
pq_exit=$?

# 2. SDK end of life vs the promised support period (sdkclock), only if a market date is given
sdk_exit=0
if [ -n "${FCC_MARKET:-}" ]; then
  sdkclock "$path" --market "$FCC_MARKET" --years "${FCC_YEARS:-5}" > "$out/sdkclock.md" 2> "$out/sdkclock.log"
  sdk_exit=$?
  sdkclock "$path" --market "$FCC_MARKET" --years "${FCC_YEARS:-5}" --format json > "$out/sdkclock.json" 2>> "$out/sdkclock.log"
fi

# 3. SBOMs for PlatformIO environments
sbom_count=0
if [ "${FCC_SBOM:-true}" = "true" ]; then
  if sdkclock sbom "$path" --list > "$out/environments.txt" 2>/dev/null && [ -s "$out/environments.txt" ]; then
    mkdir -p "$out/sbom"  # a directory, so one environment still gives env.cdx.json
    sdkclock sbom "$path" -o "$out/sbom" 2> "$out/sbom.log"
    sbom_count=$(find "$out/sbom" -name '*.cdx.json' 2>/dev/null | wc -l | tr -d ' ')
  fi
fi

# Job summary
{
  echo "# Firmware CRA check"
  echo
  if [ -s "$out/pqcfit.md" ]; then echo "## Quantum-vulnerable cryptography (pqcfit)"; echo; sed -e '1{/^# /d}' -e 's/^#/##/' "$out/pqcfit.md"; echo; fi
  if [ -s "$out/sdkclock.md" ]; then echo "## SDK end of life vs support period (sdkclock)"; echo; sed -e '1{/^# /d}' -e 's/^#/##/' "$out/sdkclock.md"; echo; fi
  if [ "$sbom_count" -gt 0 ]; then
    echo "## SBOMs"; echo
    echo "Wrote $sbom_count CycloneDX 1.6 SBOMs, one per PlatformIO environment, in the \`firmware-cra-check\` artifact."
    echo "Upload them to OWASP Dependency-Track 5.1+ to be alerted when a component is actively exploited."
    echo
  fi
} >> "$summary"

{
  echo "pqcfit-exit=$pq_exit"
  echo "sdkclock-exit=$sdk_exit"
  echo "sbom-count=$sbom_count"
} >> "${GITHUB_OUTPUT:-/dev/null}"

fail=0
if [ "$pq_exit" -ne 0 ]; then
  if [ "$pq_exit" -eq 1 ]; then echo "::error::pqcfit: migration blocked or quantum-broken crypto found (fail-on-pqc=${FCC_PQC_FAIL_ON})"; else echo "::error::pqcfit failed (exit $pq_exit); see pqcfit.log in the artifact"; cat "$out/pqcfit.log"; fi
  fail=1
fi
if [ "$sdk_exit" -eq 1 ] && [ "${FCC_SDK_FAIL:-false}" = "true" ]; then
  echo "::error::sdkclock: an SDK is end of life or ends before the support period"; fail=1
elif [ "$sdk_exit" -gt 1 ]; then
  echo "::error::sdkclock failed (exit $sdk_exit)"; cat "$out/sdkclock.log"; fail=1
fi
exit $fail
