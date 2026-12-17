#!/usr/bin/env bash
# Source: . reporting/vna_environment.sh [development|production|PATH]
# Keep the caller's shell options unchanged when sourced interactively.
# Executable launchers set their own strict-mode options.
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  echo "source this script: . reporting/vna_environment.sh [development|production|PATH]" >&2; exit 2
fi
selector="${1:-${VNA_CVMFS_REPOSITORY:-development}}"
case "$selector" in
  development) VNA_CVMFS_REPOSITORY=/cvmfs/mazzitel-personalrepo.infn.it;;
  production) VNA_CVMFS_REPOSITORY=/cvmfs/sft-flash.infn.it;;
  /*) VNA_CVMFS_REPOSITORY="$selector";;
  *) echo "unknown CVMFS repository: $selector" >&2; return 2;;
esac
VNA_PYTHON="${VNA_PYTHON:-/usr/bin/python3}"
VNA_SITE_PACKAGES="$VNA_CVMFS_REPOSITORY/package/python3.9/site-packages"
VNA_MIDAS_PYTHON="$VNA_CVMFS_REPOSITORY/package/midas/python"
[[ -x "$VNA_PYTHON" ]] || { echo "missing Python: $VNA_PYTHON" >&2; return 1; }
[[ -d "$VNA_SITE_PACKAGES" && -d "$VNA_MIDAS_PYTHON" ]] || { echo "incomplete CVMFS repository: $VNA_CVMFS_REPOSITORY" >&2; return 1; }
export VNA_CVMFS_REPOSITORY VNA_PYTHON VNA_SITE_PACKAGES VNA_MIDAS_PYTHON PYTHONNOUSERSITE=1
# Replace, rather than extend, PYTHONPATH so a prior repository or /tmp tree
# cannot be mixed into this environment.
export PYTHONPATH="$VNA_SITE_PACKAGES:$VNA_MIDAS_PYTHON"
echo "VNA CVMFS repository: $VNA_CVMFS_REPOSITORY"
echo "VNA Python: $VNA_PYTHON"
"$VNA_PYTHON" "$(dirname "${BASH_SOURCE[0]}")/vna_preflight.py" "$@"
