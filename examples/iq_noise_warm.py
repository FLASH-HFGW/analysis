"""Versioned predecessor noise models, compatibility checks and archival provenance."""
from datetime import datetime, timezone
import hashlib
import json
import os
import re
from pathlib import Path
import tempfile

import numpy as np

from iq_burst_filter import MODES, ImpulseFilter

VERSION = 1
ESTIMATOR = dict(window="hann", overlap_fraction=0.5, detrend="constant", average="mean",
                 grid="two-sided unshifted FFT", units="V^2/Hz", dtype="<f4",
                 inverse_psd_floor_fraction=1e-4, gain="unit impulse amplitude",
                 normalization="complex RMS")
TEMPLATE = "causal-exponential-ringdown-truncated-8tau-v1"
STATIONARITY_LIMIT = 1.20


def cleaned(section):
    return {k: v for k,v in section.items() if not k.endswith("/key") and k != "hasChanged"}


def fingerprint(meta, odb, coordinates, models):
    """Use recorded state and setpoints. Missing required chain fields fail closed."""
    eq = odb["Equipment"]
    params = odb["Experiment"]["Run Parameters"]
    adc = eq["NetBox"]["Settings"]
    lo = cleaned(eq["LocalOscill"]["Variables"])
    switch = cleaned(eq["CryoSwitch"]["Variables"])
    for key in ("freq RS", "freq Teled Ch1", "freq Teled Ch2",
                "freq Pump", "power Pump", "onoff Pump", "Ref Oscill Pump"):
        lo[key]
    for key in ("RT1_status", "CR1_status", "CR2_status"):
        switch[key]
    centers = {mode: coordinates["modes"][mode]["center_digital_IQ_hz"] for mode in MODES}
    if any(centers[m] != models[m][0] for m in MODES):
        raise ValueError("template IF differs from archived coordinates")
    optional = {}
    for name, section in eq.items():
        for group in ("Settings", "Variables"):
            for key, value in cleaned(section.get(group, {})).items():
                if "fet" in name.lower() or any(term in key.lower() for term in ("gain", "filter", "fet")):
                    optional[f"{name}/{group}/{key}"] = value
    optional.update({k:v for k,v in cleaned(params).items()
                     if any(term in k.lower() for term in ("gain", "filter", "fet"))})
    if not params["With_TWPA"] and not any("fet" in k.lower() for k in optional):
        raise ValueError("active non-TWPA chain has no recorded FET configuration")
    return dict(layout=meta["midas_layout"], channels=int(meta["channels_present"]),
                fs_hz=float(meta["fs_hz"]), iq=meta["iq_convention"],
                pairs=json.loads(meta["pairs_json"]), centers=centers,
                adc_ranges=adc["Channel_range_mV"], enabled_channels=adc["Channels_enabled"],
                lo=lo, cryo_switch=switch, with_lo=params["With_LO"], with_twpa=params["With_TWPA"],
                sa_attenuation=eq["SA"]["Variables"]["Input_Atten"], optional_settings=optional,
                template=TEMPLATE, parameters=models, estimator=ESTIMATOR)


def chain_state(root, models):
    from iq_acquisition_metadata import extract_coordinates
    from midas.file_reader import Odb
    meta = dict(root["metadata"].attrs)
    coords = json.loads(root["calibration"].attrs["nominal_coordinates_json"])
    docs = [Odb(root[f"odb/{which}/0"][:].tobytes()).data for which in ("BOR", "EOR")]
    end_coordinates = extract_coordinates(docs[1], iq_sign=-1)
    first, last = (fingerprint(meta, doc, vec, models)
                   for doc, vec in zip(docs, (coords, end_coordinates)))
    return first, last, int(coords["BOR_timestamp_unix"])


def digest(document):
    encoded = json.dumps(document, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode()).hexdigest()


def band_stationarity(root, mode, center):
    edges = root["spectra/window_bin_edges_hz"][:]
    selected = np.flatnonzero(abs((edges[:-1]+edges[1:])/2-center) <= 80e3)
    if not len(selected):
        raise ValueError("no local noise-power integration bins")
    bands = root["spectra/"+mode+"/window_psd"][:, selected[0]:selected[-1]+1]
    powers = bands @ np.diff(edges)[selected]
    q05, median, q95 = np.quantile(powers, [.05,.5,.95])
    return dict(windows=len(powers), p05_v2=float(q05), p50_v2=float(median),
                p95_v2=float(q95), ratio_95_05=float(q95/q05))


def record(root, model_file, models, diagnostic, accepted_state, raw_adler32):
    first, last, timestamp = accepted_state
    modes = {}
    for mode in MODES:
        segment = min(s for s,m in diagnostic if m == mode)
        start, length, model = diagnostic[segment, mode]
        modes[mode] = dict(segment=segment, training_start=start, training_samples=length,
                           bins=len(model.psd), df_hz=first["fs_hz"]/len(model.psd),
                           psd=model.psd.astype("<f4").tolist(), sigma_v=model.sigma,
                           training_peak_rms=model.training_peak_rms,
                           stationarity=band_stationarity(root, mode, models[mode][0]))
    body = dict(version=VERSION, source_run=int(root["metadata"].attrs["run_number"]),
                acquisition_unix=timestamp, created_utc=datetime.now(timezone.utc).isoformat(),
                chain_stable=first == last, raw_adler32=raw_adler32, fingerprint=first, modes=modes)
    envelope = dict(model=body, sha256=digest(body))
    with tempfile.NamedTemporaryFile(mode="w", dir=model_file.parent, delete=False) as file:
        path = Path(file.name)
        try:
            json.dump(envelope, file, allow_nan=False, separators=(",", ":"))
            file.flush()
            os.link(path, model_file)
        finally:
            path.unlink()
    return envelope["sha256"]


def load_predecessor(model_file, target_run, state, models):
    """Returns models and a reason string. Invalid records never escape as active models."""
    try:
        if model_file.stat().st_size > 4_000_000:
            raise ValueError("model exceeds the record size limit")
        envelope = json.loads(model_file.read_text())
        body = envelope["model"]
        if body["version"] != VERSION or envelope["sha256"] != digest(body):
            raise ValueError("model version or SHA-256 integrity mismatch")
        if not 0 < target_run-body["source_run"] or not 0 < state[2]-body["acquisition_unix"] <= 21600:
            raise ValueError("model is not an earlier acquisition within six hours")
        if not body["chain_stable"] or state[0] != state[1]:
            raise ValueError("receiver configuration differs between BOR and EOR")
        if body["fingerprint"] != state[0]:
            fields = sorted(k for k in state[0] if body["fingerprint"].get(k) != state[0][k])
            raise ValueError("receiver or model configuration changed: "+", ".join(fields))
        fs = state[0]["fs_hz"]
        output = {}
        for mode in MODES:
            stored = body["modes"][mode]
            quality = stored["stationarity"]
            if (quality["windows"] < 10 or not 1 <= quality["ratio_95_05"] <= STATIONARITY_LIMIT
                or not 0 <= stored["training_peak_rms"] <= 7
                or stored["training_samples"] < 2*stored["bins"]
                or stored["df_hz"] != fs/stored["bins"]
                or len(stored["psd"]) != stored["bins"]):
                raise ValueError(f"{mode} has invalid grid or quality diagnostics")
            model = ImpulseFilter(None, fs, *models[mode], psd=np.array(stored["psd"], dtype="<f4"))
            if not np.isfinite(model.sigma) or model.sigma <= 0 or not np.isclose(model.sigma, stored["sigma_v"], rtol=2e-7, atol=0.):
                raise ValueError(f"{mode} has invalid normalization")
            output[mode] = model
        return output, dict(status="inherited", source_run=body["source_run"],
                            sha256=envelope["sha256"], source_acquisition_unix=body["acquisition_unix"],
                            source_created_utc=body["created_utc"])
    except (OSError, ValueError, TypeError, KeyError) as exc:
        return {}, dict(status="newly estimated", rejection=str(exc))


def discover_predecessor(directory, target_run, state, models):
    attempted = []
    paths = []
    for path in directory.glob("run*-noise.json"):
        match = re.fullmatch(r"run(\d+)-noise.json", path.name)
        if match and int(match[1]) < target_run:
            paths.append((int(match[1]), path))
    for _, path in sorted(paths, reverse=True):
        chosen, info = load_predecessor(path, target_run, state, models)
        if chosen:
            return chosen, dict(info, rejected_predecessors=attempted)
        attempted.append(dict(file=path.name, reason=info["rejection"]))
    return {}, dict(status="newly estimated", rejection="no compatible predecessor",
                    rejected_predecessors=attempted)
