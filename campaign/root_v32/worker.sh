#!/bin/bash
set -euo pipefail
mkdir -p results
trap 'rc=$?; printf "%s\n" "$rc" > results/exit_code' EXIT
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
export PYTHONNOUSERSITE=1 PYTHONUNBUFFERED=1
export X509_CERT_DIR=/cvmfs/grid.cern.ch/etc/grid-security/certificates
export SSL_CERT_DIR="$X509_CERT_DIR"
export PYTHONPATH="$PWD/deps:$PWD/source/examples:$PWD/source/autoreco:/cvmfs/sft-flash.infn.it/package/python3.9/site-packages:/cvmfs/sft-flash.infn.it/package/midas/python:/cvmfs/sft-flash.infn.it/FLASH/lib/fllib"
mkdir source deps
tar -xzf source.tar.gz -C source
tar -xzf deps.tar.gz -C deps
if ! command -v gfal-copy >/dev/null; then
    source /etc/profile.d/modules.sh
    module use /cvmfs/sft-flash.infn.it/modules/modulefiles/x86_64-el9
    module load gfal/1.9.0
fi
chirp=$(command -v condor_chirp || true)
if [[ -z "$chirp" ]]; then
    for candidate in /usr/libexec/condor/condor_chirp /usr/libexec/condor_chirp /usr/lib/condor/libexec/condor_chirp; do
        if [[ -x "$candidate" ]]; then chirp="$candidate"; break; fi
    done
fi
if [[ -z "$chirp" && -n ${_CONDOR_CHIRP_CONFIG:-} && -n ${_CONDOR_SCRATCH_DIR:-} ]]; then
    chirp=/usr/bin/condor_chirp
fi
/usr/bin/python3.9 source/campaign/root_v32/worker.py "$chirp" "$1"
