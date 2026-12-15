#!/bin/bash
# Shared environment for the LNF SLURM workers. Source this file.
if [[ -z ${HFGW_REPO_ROOT:-} ]]; then
    HFGW_REPO_ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
fi
export HFGW_REPO_ROOT
if [[ -n ${HFGW_CVMFS_ROOT:-} ]]; then
    CVMFS_ROOT=$HFGW_CVMFS_ROOT
elif [[ -d /cvmfs/sft-flash.infn.it/modules/modulefiles/x86_64-el9 ]]; then
    CVMFS_ROOT=/cvmfs/sft-flash.infn.it
else
    CVMFS_ROOT=/cvmfs/mazzitel-personalrepo.infn.it
fi
MODULE_DIR="$CVMFS_ROOT/modules/modulefiles/x86_64-el9"
[[ -d "$MODULE_DIR" ]] || { echo "CVMFS modules unavailable: $MODULE_DIR" >&2; return 11; }
if ! command -v module >/dev/null 2>&1; then
    [[ ! -f /etc/profile.d/modules.sh ]] || source /etc/profile.d/modules.sh
fi
command -v module >/dev/null 2>&1 || { echo 'Environment Modules is unavailable' >&2; return 11; }
module use "$MODULE_DIR"
module load gfal/1.9.0
PACKAGE_PATH="$CVMFS_ROOT/package/python3.9/site-packages"
# Third-party development dependencies remain on the authoritative personal CVMFS paths.
# Repository-local imports are derived from the worktree root and are kept separate.
HFGW_CVMFS_PYTHONPATH="/cvmfs/mazzitel-personalrepo.infn.it/package/python3.9/site-packages:/cvmfs/mazzitel-personalrepo.infn.it/package/midas/python:/cvmfs/mazzitel-personalrepo.infn.it/FLASH/lib/flli"
export PYTHONPATH="$HFGW_REPO_ROOT/examples:$HFGW_REPO_ROOT/autoreco:$HFGW_CVMFS_PYTHONPATH"
export X509_CERT_DIR=/cvmfs/grid.cern.ch/etc/grid-security/certificates
export SSL_CERT_DIR="$X509_CERT_DIR"
export PYTHONDONTWRITEBYTECODE=1
echo "CVMFS environment: $CVMFS_ROOT"
