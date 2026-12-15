#!/bin/bash
set -euo pipefail
mkdir -p results
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
export X509_CERT_DIR=/cvmfs/grid.cern.ch/etc/grid-security/certificates
export SSL_CERT_DIR="$X509_CERT_DIR"
mkdir -p source deps
tar -xzf source.tar.gz -C source
tar -xzf deps.tar.gz -C deps
export PYTHONPATH="$PWD/deps:$PWD/source/examples:$PWD/source/campaign/root_v32:$PWD/source/autoreco:$PWD/source:/cvmfs/mazzitel-personalrepo.infn.it/package/python3.9/site-packages:/cvmfs/mazzitel-personalrepo.infn.it/package/midas/python:/cvmfs/mazzitel-personalrepo.infn.it/FLASH/lib/flli"
if ! command -v gfal-copy >/dev/null 2>&1; then
  source /etc/profile.d/modules.sh
  module use /cvmfs/mazzitel-personalrepo.infn.it/modules/modulefiles/x86_64-el9
  module load gfal/1.9.0
fi
exec /usr/bin/python3.9 source/campaign/root_v32/stage2_worker.py "$1"
