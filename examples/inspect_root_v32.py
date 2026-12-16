#!/usr/bin/env python3
"""Read-only ROOT v3.2 scientific inventory, inspection and HTML report."""
import argparse
import base64
import hashlib
import html
import json
import os
from pathlib import Path
import resource
import sys
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import numpy as np
import uproot

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
except Exception:
    plt = None

MODES = ("TM010", "TM011", "TM012")
NATIVE_ANOMALIES = {
    f"{mode}/Anomalies/{kind}"
    for mode in MODES for kind in ("episodes", "population")
}
CHUNK = 65536


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(8 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def jsonable(value):
    if isinstance(value, np.generic):
        return jsonable(value.item())
    if isinstance(value, np.ndarray):
        return [jsonable(x) for x in value.tolist()]
    if isinstance(value, dict):
        return {str(k): jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(x) for x in value]
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if isinstance(value, float) and not np.isfinite(value):
        return None
    return value


def text_object(root, name):
    try:
        return str(root[name])
    except (KeyError, TypeError):
        return None


def tree_inventory(tree):
    result = {"kind": "TTree", "entries": int(tree.num_entries), "branches": {}}
    for name in tree.keys():
        branch = tree[name]
        dtype = getattr(branch.interpretation, "numpy_dtype", None)
        result["branches"][name] = {
            "dtype": str(dtype) if dtype is not None else str(branch.interpretation),
            "shape": list(dtype.shape) if dtype is not None and dtype.shape else [],
            "unit": None,
        }
    return result



def _json_bytes_tree(root, name):
    if name not in root:
        return None
    data = root[name]["value"].array(library="np")
    return json.loads(bytes(np.asarray(data, dtype=np.uint8)).rstrip(b"\0").decode("utf-8"))


def _add_metadata(rows, parameter, obj, field, value, units, source, status, note=""):
    rows.append({"parameter": parameter, "root_object": obj, "field": field,
                 "value": jsonable(value), "units": units, "source": source,
                 "status": status, "note": note})


def metadata_audit(root):
    """Extract metadata only from compact ROOT objects; never consult RAW/external files."""
    rows = []
    bor = _json_bytes_tree(root, "ODB/BOR/0") or {}
    eor = _json_bytes_tree(root, "ODB/EOR/0") or {}
    calibration = {}
    if "Calibration/Attributes" in root:
        calibration = json.loads(text_object(root, "Calibration/Attributes") or "{}")
    selected = {}
    try:
        selected = json.loads(calibration.get("odb_fields_json", "{}"))
    except (TypeError, json.JSONDecodeError):
        selected = {}
    coordinates = {}
    try:
        coordinates = json.loads(calibration.get("nominal_coordinates_json", "{}"))
    except (TypeError, json.JSONDecodeError):
        coordinates = {}

    def field(stage, path):
        value = selected.get(stage, {}).get(path)
        if value is not None:
            return value
        payload = bor if stage == "BOR" else eor
        current = payload
        for part in path.strip("/").split("/"):
            if not isinstance(current, dict) or part not in current:
                return None
            current = current[part]
        return current

    for stage, payload in (("BOR", bor), ("EOR", eor)):
        runinfo = payload.get("Runinfo", {})
        for key, label in (("Start time", "run_start"), ("Stop time", "run_end")):
            value = runinfo.get(key)
            if value is not None:
                _add_metadata(rows, label if stage == "BOR" else label + "_" + stage.lower(),
                              f"ODB/{stage}/0", f"/Runinfo/{key}", value, "MIDAS header string",
                              stage, "verified", "Stored in the ODB snapshot.")
        for key, label in (("Start time binary", "run_start_unix"), ("Stop time binary", "run_end_unix")):
            value = runinfo.get(key)
            if isinstance(value, str) and value.startswith("0x"):
                try:
                    value = int(value, 16)
                except ValueError:
                    pass
            if value not in (None, 0):
                parameter = label if stage == "BOR" else label + "_" + stage.lower()
                _add_metadata(rows, parameter, f"ODB/{stage}/0", f"/Runinfo/{key}", value, "Unix seconds",
                              stage, "verified", "Epoch value from the stored MIDAS header.")
                moment = datetime.fromtimestamp(value, timezone.utc)
                _add_metadata(rows, parameter + "_utc", f"ODB/{stage}/0", f"/Runinfo/{key}",
                              moment.isoformat(), "UTC", stage, "verified", "Converted from stored Unix seconds.")
                _add_metadata(rows, parameter + "_europe_rome", f"ODB/{stage}/0", f"/Runinfo/{key}",
                              moment.astimezone(ZoneInfo("Europe/Rome")).isoformat(),
                              "Europe/Rome", stage, "verified", "Converted from stored Unix seconds.")
        for path, label, units in (
            ("/Equipment/LocalOscill/Variables/freq RS", "RF/LO primary frequency", "Hz"),
            ("/Equipment/LocalOscill/Variables/freq Teled Ch1", "secondary LO Ch1", "Hz"),
            ("/Equipment/LocalOscill/Variables/freq Teled Ch2", "secondary LO Ch2", "Hz"),
            ("/Equipment/LocalOscill/Variables/freq Pump", "TWPA/pump frequency", "Hz"),
            ("/Equipment/LocalOscill/Variables/power Pump", "TWPA/pump power", "dBm"),
            ("/Equipment/LocalOscill/Variables/power RS", "RF/LO source power", "dBm"),
            ("/Equipment/LocalOscill/Variables/onoff Pump", "TWPA/pump enabled", "boolean"),
            ("/Experiment/Run Parameters/With_TWPA", "TWPA configured", "boolean"),
            ("/Experiment/Run Parameters/With_LO", "LO configured", "boolean"),
        ):
            value = field(stage, path)
            if value is not None:
                _add_metadata(rows, label + " (" + stage + ")", "Calibration/Attributes",
                              "odb_fields_json." + stage + "." + path, value, units, stage,
                              "verified", "Selected BOR/EOR ODB snapshot.")
    vna_paths = (
        ("/Equipment/VNA/vnaCalib/freq_mode1", "TM010", "Hz"),
        ("/Equipment/VNA/vnaCalib/freq_mode2", "TM011", "Hz"),
        ("/Equipment/VNA/vnaCalib/freq_mode3", "TM012", "Hz"),
    )
    for path, mode, units in vna_paths:
        value = field("BOR", path) or field("EOR", path)
        if value is not None:
            _add_metadata(rows, mode + " resonance frequency", "Calibration/Attributes",
                          "odb_fields_json.BOR." + path, value, units, "BOR ODB configuration",
                          "nominal", "VNA calibration coordinate recorded at BOR; not an in-run drift measurement.")
    fit_text = field("BOR", "/Equipment/VNA/Fit/Result") or field("EOR", "/Equipment/VNA/Fit/Result")
    fit_mode = field("BOR", "/Equipment/VNA/Fit/Mode") or field("EOR", "/Equipment/VNA/Fit/Mode")
    if fit_text:
        try:
            fit = json.loads(fit_text)
            params = {item.get("name"): item for item in fit.get("parameters", [])}
            q0 = params.get("Q0", {}).get("value")
            beta1 = params.get("beta1", {}).get("value")
            beta2 = params.get("beta2", {}).get("value")
            derived_ql = (q0 / (1.0 + beta1 + beta2)
                          if q0 is not None and beta1 is not None and beta2 is not None else None)
            _add_metadata(rows, "VNA fit result (" + str(fit_mode) + ")", "Calibration/Attributes",
                          "odb_fields_json.BOR./Equipment/VNA/Fit/Result",
                          {"ok": fit.get("ok"), "valid": fit.get("valid"),
                           "f0_hz": params.get("f0", {}).get("value"),
                           "f0_error_hz": params.get("f0", {}).get("error"),
                           "Q0": q0, "Q0_error": params.get("Q0", {}).get("error"),
                           "beta1": beta1, "beta1_error": params.get("beta1", {}).get("error"),
                           "beta2": beta2, "beta2_error": params.get("beta2", {}).get("error"),
                           "loaded_q": fit.get("loaded_q"),
                           "QL_derived": derived_ql,
                           "tau_amplitude_s_derived": (derived_ql / (np.pi * params["f0"]["value"])
                                                       if derived_ql and params.get("f0", {}).get("value") else None),
                           "reduced_chi2": fit.get("reduced_chi2")},
                          "Hz, dimensionless, seconds", "embedded BOR ODB fit", "verified_embedded_fit",
                          "Q0 is reported separately. Conditional QL uses the fit-code convention QL=Q0/(1+beta1+beta2); it is derived, not stored, and is not applied to production.")
        except (TypeError, json.JSONDecodeError):
            pass
    for mode, value in coordinates.get("modes", {}).items():
        _add_metadata(rows, mode + " frequency-chain coordinates", "Calibration/Attributes",
                      "nominal_coordinates_json.modes." + mode,
                      value, "Hz", "stored coordinate metadata", "derived_supported",
                      "IF is derived from stored nominal RF, primary LO and secondary mixer chain; RF reference remains nominal.")
    for name in ("Timing/digitizer_events", "Timing/windows"):
        if name in root:
            tree = root[name]
            data = tree.arrays(library="np")
            if name.endswith("digitizer_events"):
                _add_metadata(rows, "received sample timing", name, "header_unix_s/received_index/samples",
                              {"first_header_unix_s": int(data["header_unix_s"][0]),
                               "last_header_unix_s": int(data["header_unix_s"][-1]),
                               "first_received_index": int(data["received_index"][0]),
                               "last_received_index": int(data["received_index"][-1]),
                               "total_samples": int(np.sum(data["samples"]))},
                              "seconds, samples", "digitizer event headers", "verified",
                              "Received-sample timing is distinct from BOR/EOR wall-clock timing.")
            else:
                _add_metadata(rows, "analysis window timing", name, "received_s/utc_unix_s",
                              {"windows": int(tree.num_entries),
                               "first_received_s": float(data["received_s"][0]),
                               "last_received_s": float(data["received_s"][-1]),
                               "utc_unix_s_finite": int(np.isfinite(data["utc_unix_s"]).sum())},
                              "seconds", "derived timing windows", "verified_partial",
                              "UTC window timestamps are NaN; UTC anchoring is explicitly unanchored.")
    for name in root.classnames(cycle=False):
        if name.startswith("Thermometers/") and name.endswith("/Attributes"):
            try:
                attrs = json.loads(text_object(root, name) or "{}")
                channels = json.loads(attrs["channels_json"])["channels"]
                base = name.rsplit("/", 1)[0]
                values = root[base + "/values"]["value"].array(library="np")
                events = root[base + "/events"].arrays(library="np")
                for channel in channels:
                    unit = channel.get("unit", "")
                    description = channel.get("description", "")
                    if unit in ("K", "mK") or "temperature" in description.lower():
                        idx = int(channel["index"])
                        _add_metadata(rows, "thermometer " + channel["column"], base + "/values",
                                      "value[channel=%d]" % idx,
                                      {"first": float(values[0, idx]), "last": float(values[-1, idx]),
                                       "first_time_unix": int(events["time_unix"][0]),
                                       "last_time_unix": int(events["time_unix"][-1])},
                                      unit, "MIDAS INPT thermometer stream", "verified_measurement",
                                      description)
            except (KeyError, json.JSONDecodeError, ValueError):
                continue
    for parameter, obj, field_name, value, units, source, status, note in (
        ("VNA diagnostics status", "BurstV32/vna_diagnostics", "status", json.loads(text_object(root, "BurstV32/vna_diagnostics") or "{}").get("status"), "", "producer diagnostic", "verified", "Run-level diagnostic status."),
        ("VNA diagnostics reason", "BurstV32/vna_diagnostics", "reason", json.loads(text_object(root, "BurstV32/vna_diagnostics") or "{}").get("reason"), "", "producer diagnostic", "verified", "This does not erase the embedded ODB fit record."),
    ):
        _add_metadata(rows, parameter, obj, field_name, value, units, source, status, note)
    return rows

def inventory(root):
    objects = {}
    for name, kind in root.classnames(cycle=False).items():
        if kind == "TTree":
            objects[name] = tree_inventory(root[name])
        elif kind == "TObjString":
            value = text_object(root, name)
            objects[name] = {"kind": kind, "value": value}
        else:
            objects[name] = {"kind": kind}
    return objects


def read_array(root, name, fields=None, start=0, stop=None):
    tree = root[name]
    stop = tree.num_entries if stop is None else min(stop, tree.num_entries)
    return tree.arrays(fields, entry_start=start, entry_stop=stop, library="np")


def statistics(root, mode):
    name = f"{mode}/Statistics/windows"
    if name not in root:
        return {"available": False}
    tree = root[name]
    fields = list(tree.keys())
    values = {field: [] for field in fields}
    for data in tree.iterate(fields, library="np", step_size=CHUNK):
        for field in fields:
            values[field].append(np.asarray(data[field]))
    values = {field: np.concatenate(parts) if parts else np.empty(0)
              for field, parts in values.items()}
    mean_i, mean_q = values["mean_I_V"], values["mean_Qhardware_V"]
    cov = values["cov_I_Qhardware_V2"]
    variances = values["var_I_V2"] * values["var_Q_V2"]
    values["correlation"] = cov / np.sqrt(variances)
    values["count"] = int(len(mean_i))
    values["available"] = True
    return values


def histogram(root, name):
    if name not in root:
        return None
    data = root[name].arrays(library="np")
    return np.asarray(data["value"])


def mode_histograms(root, mode):
    prefix = f"revision3/{mode}/"
    result = {}
    for key in ("ac_amplitude_histogram", "iq_histogram", "phase_histogram", "iq_constellation"):
        value = histogram(root, prefix + key)
        if value is not None:
            result[key] = value
    return result


def savefig(path, title, xlabel, ylabel, x, y, *, log=False):
    if plt is None:
        return None
    fig, axis = plt.subplots(figsize=(8, 4.5))
    if log:
        axis.semilogy(x, np.maximum(y, np.finfo(float).tiny))
    else:
        axis.plot(x, y)
    axis.set(title=title, xlabel=xlabel, ylabel=ylabel)
    axis.grid(True, alpha=.25)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)
    return str(path)


def save_complex(path, title, values):
    if plt is None:
        return None
    fig, axis = plt.subplots(figsize=(8, 4.5))
    x = np.arange(len(values))
    axis.plot(x, values.real, label="real")
    axis.plot(x, values.imag, label="imag")
    axis.set(title=title, xlabel="sample", ylabel="V")
    axis.legend()
    axis.grid(True, alpha=.25)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)
    return str(path)


def plot_matrix(path, title, matrix, labels):
    if plt is None:
        return None
    fig, axis = plt.subplots(figsize=(5, 4.5))
    image = axis.imshow(matrix, origin="lower", aspect="auto")
    axis.set(title=title, xticks=range(len(labels)), yticks=range(len(labels)),
             xticklabels=labels, yticklabels=labels)
    fig.colorbar(image, ax=axis)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)
    return str(path)



def rebin_density(freq, density, target_hz=305.0):
    """Rebin a density with exact piecewise-constant partial-bin integration.

    The implementation uses a cumulative integral rather than constructing an
    overlap matrix, so memory is O(N_source + N_target). The input frequency
    values are bin centres and are required to be uniformly spaced.
    """
    freq = np.asarray(freq, dtype=float)
    density = np.asarray(density, dtype=float)
    if len(freq) == 0:
        return np.empty(0), np.empty(0)
    if not np.all(np.isfinite(freq)) or not np.all(np.isfinite(density)):
        raise ValueError("PSD frequency and density arrays must be finite")
    if len(freq) > 1:
        spacing = float(np.median(np.diff(freq)))
        if spacing <= 0 or not np.allclose(np.diff(freq), spacing, rtol=0, atol=1e-9):
            raise ValueError("PSD frequency centres must be uniformly increasing")
    else:
        spacing = float(target_hz)
    target_hz = float(target_hz)
    if target_hz <= 0:
        raise ValueError("target_hz must be positive")
    source_edges = np.r_[freq - spacing / 2.0, freq[-1] + spacing / 2.0]
    source_width = float(source_edges[-1] - source_edges[0])
    count = int(round(source_width / target_hz))
    if count < 1 or not np.isclose(count * target_hz, source_width, rtol=0, atol=1e-6):
        count = max(1, int(np.ceil(source_width / target_hz)))
    target_edges = source_edges[0] + target_hz * np.arange(count + 1, dtype=float)
    target_edges[-1] = source_edges[-1]

    cumulative = np.r_[0.0, np.cumsum(density * spacing, dtype=float)]

    def integral_at(edges):
        indices = np.searchsorted(source_edges, edges, side="right") - 1
        indices = np.clip(indices, 0, len(density) - 1)
        return cumulative[indices] + density[indices] * (edges - source_edges[indices])

    power = integral_at(target_edges[1:]) - integral_at(target_edges[:-1])
    values = power / np.diff(target_edges)
    centres = (target_edges[:-1] + target_edges[1:]) / 2.0
    if np.any(density > 0) and not np.any(values > 0):
        raise ValueError("nonzero input PSD produced an all-zero rebinned PSD")
    return centres, values

def save_three_mode_psd(path, spectra):
    if plt is None or not spectra:
        return None
    fig, axis = plt.subplots(figsize=(10, 5))
    for mode, (freq, value) in spectra.items():
        axis.semilogy(freq / 1e6, np.maximum(value, np.finfo(float).tiny), label=mode)
    axis.set(title="Archived bilateral mean PSD — three-mode comparison",
             xlabel="signed frequency (MHz)", ylabel="V²/Hz at ADC plane")
    axis.grid(True, alpha=.25)
    axis.legend()
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return str(path)


def plot_stored_histogram(path, title, value, ylabel="count"):
    if plt is None:
        return None
    value = np.asarray(value)
    if value.ndim == 2:
        fig, axis = plt.subplots(figsize=(7, 5))
        image = axis.imshow(value, origin="lower", aspect="auto")
        axis.set(title=title, xlabel="stored bin", ylabel="stored bin")
        fig.colorbar(image, ax=axis, label=ylabel)
        fig.tight_layout()
        fig.savefig(path, dpi=150)
        plt.close(fig)
        return str(path)
    return savefig(path, title, "stored bin", ylabel, np.arange(value.size), value.reshape(-1))

def plot_mode_distributions(output, mode, hist, stats, schema):
    """Plot archived full-run histograms with explicit display normalization."""
    plots = []
    diagnostics = {}
    if plt is None:
        return plots, diagnostics
    count_windows = int(stats.get("count", 0)) if stats.get("available") else 0
    mean_i = float(np.mean(stats["mean_I_V"])) if stats.get("available") else 0.0
    mean_q = float(np.mean(stats["mean_Qhardware_V"])) if stats.get("available") else 0.0
    sigma_i = float(np.sqrt(np.mean(stats["var_I_V2"]))) if stats.get("available") else 1.0
    sigma_q = float(np.sqrt(np.mean(stats["var_Q_V2"]))) if stats.get("available") else 1.0
    sigma_i = max(sigma_i, np.finfo(float).tiny)
    sigma_q = max(sigma_q, np.finfo(float).tiny)
    axis_range = 2.0 * 32768.0 * float(schema.get("scale_v_per_count", [1.0]*6)[schema.get("channel_pairs", {}).get(mode, [0,1])[0]])
    if "iq_histogram" in hist and np.asarray(hist["iq_histogram"]).ndim == 2:
        value = np.asarray(hist["iq_histogram"], dtype=float)
        source_x = np.linspace(-axis_range, axis_range, value.shape[1], endpoint=False) + axis_range / value.shape[1]
        fig, axes = plt.subplots(1, 2, figsize=(10, 4.5), sharey=True)
        for axis, counts, mean, sigma, label in zip(axes, value, (mean_i, mean_q), (sigma_i, sigma_q), ("I", "Q hardware")):
            relative = (source_x - mean) / sigma
            shown = np.abs(relative) <= 9.0
            axis.step(relative[shown], counts[shown], where="mid")
            axis.set(xlabel=f"({label} − measured mean)/σ ({label})", title=f"{label}; ±9σ display")
            axis.grid(True, alpha=.25)
            diagnostics[f"{label}_population"] = int(np.sum(counts))
            diagnostics[f"{label}_displayed_population"] = int(np.sum(counts[shown]))
            diagnostics[f"{label}_out_of_range"] = int(np.sum(counts[~shown]))
            diagnostics[f"{label}_sigma_definition"] = "sqrt(mean archived one-second var_*_V2)"
        axes[0].set_ylabel("full-run archived count")
        fig.suptitle(f"{mode} archived full-run I/Q histograms, centered on measured means")
        fig.tight_layout()
        path = output / f"{mode}_iq_histogram.png"
        fig.savefig(path, dpi=150); plt.close(fig); plots.append(str(path))
    if "iq_constellation" in hist:
        value = np.asarray(hist["iq_constellation"], dtype=float)
        edge = np.linspace(-axis_range, axis_range, value.shape[0] + 1)
        x = (edge[:-1] + edge[1:]) / 2.0
        xx = (x - mean_i) / sigma_i
        yy = (x - mean_q) / sigma_q
        shown_x = np.abs(xx) <= 9.0
        shown_y = np.abs(yy) <= 9.0
        display = value[np.ix_(shown_y, shown_x)]
        fig, axis = plt.subplots(figsize=(6, 5))
        image = axis.imshow(display, origin="lower", aspect="auto",
                            extent=[xx[shown_x][0], xx[shown_x][-1], yy[shown_y][0], yy[shown_y][-1]],
                            norm=matplotlib.colors.LogNorm(vmin=1, vmax=max(1.0, float(display.max()))))
        axis.set(title=f"{mode} centered I/Q constellation; ±9σ display",
                 xlabel="(I − measured mean)/σ(I)", ylabel="(Q − measured mean)/σ(Q)")
        fig.colorbar(image, ax=axis, label="archived count; zero bins unfilled")
        fig.tight_layout()
        path = output / f"{mode}_iq_constellation.png"
        fig.savefig(path, dpi=150); plt.close(fig); plots.append(str(path))
        diagnostics["constellation_population"] = int(np.sum(value))
        diagnostics["constellation_displayed_population"] = int(np.sum(display))
        diagnostics["constellation_out_of_range"] = int(np.sum(value) - np.sum(display))
    if "ac_amplitude_histogram" in hist:
        value = np.asarray(hist["ac_amplitude_histogram"], dtype=float)
        x = (np.arange(len(value)) + 0.5) * axis_range * np.sqrt(2.0) / len(value)
        fig, axis = plt.subplots(figsize=(8, 4.5))
        positive = value > 0
        axis.step(x[positive], value[positive], where="mid")
        axis.set_yscale("log")
        axis.set(title=f"{mode} archived full-run AC-amplitude histogram",
                 xlabel="AC amplitude (V; producer histogram coordinate)", ylabel="count (log scale)")
        axis.grid(True, alpha=.25, which="both")
        fig.tight_layout()
        path = output / f"{mode}_ac_histogram.png"
        fig.savefig(path, dpi=150); plt.close(fig); plots.append(str(path))
        diagnostics["ac_histogram_zero_bins"] = int((value == 0).sum())
        diagnostics["ac_histogram_population"] = int(np.sum(value))
    return plots, diagnostics


def catalog_summary(root):
    result = {}
    for name in ("BurstV32/threshold", "BurstV32/matched", "BurstV32/tags",
                 "BurstV32/coincidences", "BurstV32/cross_method",
                 "BurstV32/threshold_background", "BurstV32/3rms_aggregate", "BurstV32/threshold_aggregate", "BurstV32/coincidence_aggregate"):
        if name not in root:
            continue
        tree = root[name]
        item = {"entries": int(tree.num_entries), "fields": list(tree.keys())}
        if name.endswith("threshold"):
            counts = {str(int(k)): int(v) for k, v in zip(
                *np.unique(tree["rms_multiple"].array(library="np"), return_counts=True))}
            item["rms_counts"] = counts
        if name.endswith("matched"):
            snr = tree["snr"].array(library="np")
            item["snr_min_max"] = [float(np.min(snr)), float(np.max(snr))] if len(snr) else []
        result[name] = item
    return result


def matched_assessment(root, modes, fs_hz):
    if "BurstV32/matched" not in root:
        return {"available": False}
    matched = root["BurstV32/matched"].arrays(library="np")
    n = len(matched["snr"])
    threshold = root["BurstV32/threshold"].arrays(library="np") if "BurstV32/threshold" in root else {}
    threshold_by_snippet = {}
    if threshold:
        for i, snippet in enumerate(threshold["snippet"]):
            threshold_by_snippet.setdefault(int(snippet), []).append(i)
    by_mode = {}
    for mode_index, mode in enumerate(modes):
        indices = np.flatnonzero(matched["mode"] == mode_index)
        snr = np.asarray(matched["snr"])[indices]
        by_mode[mode] = {
            "count": int(len(indices)),
            "snr_min": float(np.min(snr)) if len(snr) else None,
            "snr_max": float(np.max(snr)) if len(snr) else None,
            "snr_median": float(np.median(snr)) if len(snr) else None,
            "top10": [{"candidate_id": int(i), "snr": float(matched["snr"][i]),
                       "arrival": int(matched["arrival"][i]),
                       "snippet": int(matched["snippet"][i])}
                      for i in indices[np.argsort(-snr, kind="stable")[:10]]],
        }
    window_samples = int(round(2e-6 * float(fs_hz)))
    pairs = []
    for i in range(n):
        for j in range(i + 1, n):
            if matched["mode"][i] == matched["mode"][j] or matched["segment"][i] != matched["segment"][j]:
                continue
            delta = int(matched["arrival"][j]) - int(matched["arrival"][i])
            if abs(delta) <= window_samples:
                pairs.append({"candidate_a": i, "candidate_b": j, "delta_samples": delta,
                              "delta_us": delta / float(fs_hz)})
    associated = []
    for i in range(n):
        ids = threshold_by_snippet.get(int(matched["snippet"][i]), [])
        if ids:
            cuts = sorted({int(threshold["rms_multiple"][j]) for j in ids})
            associated.append({"candidate_id": i, "threshold_rows": ids,
                               "rms_cuts": cuts, "mode": modes[int(matched["mode"][i])]})
    associated_ids = {row["candidate_id"] for row in associated}
    pair_ids = {x for p in pairs for x in (p["candidate_a"], p["candidate_b"])}
    return {
        "available": True, "count": n, "by_mode": by_mode,
        "matched_matched_pairs": pairs, "matched_matched_pair_count": len(pairs),
        "same_snippet_threshold_associations": associated,
        "same_snippet_threshold_association_count": len(associated),
        "same_snippet_5_7_count": sum(any(cut >= 5 for cut in row["rms_cuts"]) for row in associated),
        "classification": {
            "matched_with_retained_threshold_same_snippet": len(associated_ids),
            "matched_matched_pair_members": len(pair_ids),
            "matched_only_by_available_catalogs": n - len(associated_ids),
            "cross_method_product_rows": int(root["BurstV32/cross_method"].num_entries) if "BurstV32/cross_method" in root else 0,
            "official_coincidence_rows": int(root["BurstV32/coincidences"].num_entries) if "BurstV32/coincidences" in root else 0,
        "revision5_coincidence_aggregate_rows": int(root["BurstV32/coincidence_aggregate"].num_entries) if "BurstV32/coincidence_aggregate" in root else 0,
        },
        "method_note": "Pairs are derived from retained matched arrivals with a 2 us window; same-snippet threshold associations use stored remapped snippet references. They are not substitutes for absent official coincidence/cross-method trees."
    }

def selected_waveforms(root, event_indices, random_indices):
    result = {"events": [], "random": []}
    matched_by_snippet = {}
    threshold_by_snippet = {}
    if "BurstV32/matched" in root:
        matched_data = root["BurstV32/matched"].arrays(library="np")
        for idx, snippet in enumerate(matched_data["snippet"]):
            matched_by_snippet.setdefault(int(snippet), []).append({
                "row": int(idx), "mode": int(matched_data["mode"][idx]),
                "arrival": int(matched_data["arrival"][idx]), "snr": float(matched_data["snr"][idx])})
    if "BurstV32/threshold" in root:
        threshold_data = root["BurstV32/threshold"].arrays(library="np")
        for idx, snippet in enumerate(threshold_data["snippet"]):
            threshold_by_snippet.setdefault(int(snippet), []).append({
                "row": int(idx), "mode": int(threshold_data["mode"][idx]),
                "rms_multiple": int(threshold_data["rms_multiple"][idx]),
                "peak": int(threshold_data["peak"][idx])})
    if event_indices and "BurstV32/snippets" in root:
        snippets = root["BurstV32/snippets"]
        adc = root["BurstV32/adc"]
        rows = snippets.arrays(entry_start=0, entry_stop=snippets.num_entries, library="np")
        for index in event_indices:
            if index < 0 or index >= len(rows["start"]):
                raise ValueError(f"event snippet index out of range: {index}")
            lo, hi = int(rows["adc_offset"][index]), int(rows["adc_offset"][index] + rows["stop"][index] - rows["start"][index])
            channels = adc.arrays(entry_start=lo, entry_stop=hi, library="np")
            matrix = np.column_stack([channels[f"ch{i}"] for i in range(6)])
            result["events"].append({"index": index, "segment": int(rows["segment"][index]),
                "start": int(rows["start"][index]), "stop": int(rows["stop"][index]),
                "time_start_s": float(rows["start"][index]) / 5_000_000.0,
                "time_stop_s": float(rows["stop"][index]) / 5_000_000.0,
                "matched_candidates": matched_by_snippet.get(index, []),
                "threshold_events": threshold_by_snippet.get(index, []),
                "adc": matrix})
    if random_indices and "revision3/random_noise_catalog" in root:
        catalog = root["revision3/random_noise_catalog"].arrays(library="np")
        adc = root["revision3/random_noise_adc"]
        for index in random_indices:
            if index < 0 or index >= len(catalog["start"]):
                raise ValueError(f"random snippet index out of range: {index}")
            lo, hi = index * 5000, (index + 1) * 5000
            data = adc["value"].array(entry_start=lo, entry_stop=hi, library="np")
            result["random"].append({"index": index, "segment": int(catalog["segment"][index]),
                "start": int(catalog["start"][index]), "stop": int(catalog["stop"][index]),
                "adc": np.asarray(data)})
    return result



def _save_event_waveform(path, adc, title):
    if plt is None:
        return None
    fig, axis = plt.subplots(figsize=(10, 4.8))
    for channel in range(adc.shape[1]):
        axis.plot(np.arange(len(adc)) / 5_000_000.0 * 1e6, adc[:, channel], label=f"ch{channel}")
    axis.set(title=title, xlabel="local time (µs)", ylabel="ADC counts")
    axis.legend(ncol=3, fontsize=8)
    axis.grid(True, alpha=.25)
    fig.tight_layout(); fig.savefig(path, dpi=150); plt.close(fig)
    return str(path)


def _save_event_complex(path, adc, mode, pairs, scales, mean):
    if plt is None:
        return None
    i, q = pairs[mode]
    z = adc[:, i] * float(scales[i]) - 1j * adc[:, q] * float(scales[q])
    zc = z - complex(mean[0], -mean[1])
    t = np.arange(len(z)) / 5_000_000.0 * 1e6
    fig, axes = plt.subplots(2, 2, figsize=(10, 7), constrained_layout=True)
    axes[0, 0].plot(t, z.real, label="I"); axes[0, 0].plot(t, -z.imag, label="Q")
    axes[0, 0].set(title=f"{mode} I/Q", xlabel="local time (µs)", ylabel="V"); axes[0, 0].legend()
    axes[0, 1].plot(t, np.abs(zc)); axes[0, 1].set(title="centered amplitude", xlabel="local time (µs)", ylabel="V")
    axes[1, 0].plot(t, np.angle(zc)); axes[1, 0].set(title="centered phase", xlabel="local time (µs)", ylabel="rad")
    axes[1, 1].plot(zc.real, zc.imag); axes[1, 1].set(title="complex trajectory", xlabel="I centered (V)", ylabel="−Q centered (V)")
    for axis in axes.flat: axis.grid(True, alpha=.25)
    fig.savefig(path, dpi=150); plt.close(fig)
    return str(path)


def _save_event_fft(path, adc, mode, pairs, scales):
    if plt is None:
        return None, None
    i, q = pairs[mode]
    z = adc[:, i] * float(scales[i]) - 1j * adc[:, q] * float(scales[q])
    n = len(z)
    window = np.hanning(n)
    spectrum = np.fft.fftshift(np.fft.fft(z * window))
    freq = np.fft.fftshift(np.fft.fftfreq(n, 1 / 5_000_000.0))
    power = np.abs(spectrum) ** 2 / (5_000_000.0 * np.sum(window ** 2))
    fig, axis = plt.subplots(figsize=(9, 4.5))
    axis.semilogy(freq / 1e6, np.maximum(power, np.finfo(float).tiny))
    axis.set(title=f"{mode} local snippet spectrum — Hann, N={n}, Δf={5_000_000.0/n:.3f} Hz",
             xlabel="local frequency (MHz)", ylabel="V²/Hz; local estimate")
    axis.grid(True, alpha=.25); fig.tight_layout(); fig.savefig(path, dpi=150); plt.close(fig)
    return str(path), {"window": "Hann", "normalization": "|FFT(z·window)|²/(fs·sum(window²))", "samples": n, "resolution_hz": 5_000_000.0/n}


def matched_browser(root, output, schema, modes, top_n=12):
    if "BurstV32/matched" not in root:
        return {"available": False, "count": 0, "index": None, "detailed": []}
    directory = output / "matched_events"
    directory.mkdir(exist_ok=True)
    matched = root["BurstV32/matched"].arrays(library="np")
    count = len(matched["snr"])
    order = np.argsort(-matched["snr"], kind="stable")
    tags = root["BurstV32/tags"].arrays(library="np") if "BurstV32/tags" in root else {}
    cross = root["BurstV32/cross_method"].arrays(library="np") if "BurstV32/cross_method" in root else {}
    tag_by_matched = {}
    if cross:
        for row in zip(cross.get("matched_tag", []), cross.get("threshold_tag", []), cross.get("lag_samples", [])):
            tag_by_matched.setdefault(int(row[0]), []).append({"threshold_tag": int(row[1]), "lag_samples": int(row[2])})
    pairs = schema.get("channel_pairs", {})
    scales = schema.get("scale_v_per_count", [1.0] * 6)
    fs = float(schema.get("fs_hz", 5_000_000.0))
    means = {}
    for mode in modes:
        stats = root[f"{mode}/Statistics/windows"]
        first = stats.arrays(entry_start=0, entry_stop=1, library="np")
        means[mode] = (float(first["mean_I_V"][0]), float(first["mean_Qhardware_V"][0]))
        # This TTree has no uproot attrs; use the mean of the stored window means.
        window_means = stats.arrays(["mean_I_V", "mean_Qhardware_V"], library="np")
        means[mode] = (float(np.mean(window_means["mean_I_V"])),
                       float(np.mean(window_means["mean_Qhardware_V"])))
    snippets = root["BurstV32/snippets"].arrays(library="np")
    rows = []
    detailed = []
    detailed_ids = set(int(x) for x in order[:top_n])
    detailed_ids.update(tag_by_matched)
    for rank, candidate_id in enumerate(order):
        i = int(candidate_id); mode_index = int(matched["mode"][i]); mode = modes[mode_index] if mode_index < len(modes) else str(mode_index)
        snippet_id = int(matched["snippet"][i])
        row = {"candidate_id": i, "rank": rank + 1, "mode": mode, "segment": int(matched["segment"][i]),
               "arrival_sample": int(matched["arrival"][i]), "time_s": int(matched["arrival"][i]) / fs,
               "snr": float(matched["snr"][i]), "amplitude_real_v": float(matched["amplitude_real_v"][i]),
               "amplitude_imag_v": float(matched["amplitude_imag_v"][i]), "phase_rad": float(matched["phase_rad"][i]),
               "neighbor_residual": float(matched["neighbor_residual"][i]), "snippet": snippet_id,
               "snippet_start": int(snippets["start"][snippet_id]), "snippet_stop": int(snippets["stop"][snippet_id]),
               "cross_method_associations": tag_by_matched.get(i, []),
               "coincidence_status": "available cross_method association" if i in tag_by_matched else "no stored matched cross-method association"}
        rows.append(row)
        page = directory / f"event_{i:04d}.html"
        images = []
        if i in detailed_ids:
            lo = int(snippets["adc_offset"][snippet_id]); hi = lo + int(snippets["stop"][snippet_id] - snippets["start"][snippet_id])
            adc = np.column_stack([root["BurstV32/adc"][f"ch{c}"].array(entry_start=lo, entry_stop=hi, library="np") for c in range(6)])
            images.append(Path(_save_event_waveform(directory / f"event_{i:04d}_adc.png", adc, f"Candidate {i} — six-channel retained ADC" )).name)
            if mode in pairs:
                images.append(Path(_save_event_complex(directory / f"event_{i:04d}_complex.png", adc, mode, pairs, scales, means[mode])).name)
                fft_path, fft_meta = _save_event_fft(directory / f"event_{i:04d}_fft.png", adc, mode, pairs, scales)
                images.append(Path(fft_path).name); row["local_fft"] = fft_meta
            row["waveform_rows"] = int(len(adc)); row["waveform_dtype"] = str(adc.dtype)
            detailed.append(i)
        body = ["<!doctype html><meta charset='utf-8'><title>FLASH matched candidate %04d</title>" % i,
                "<h1>Matched candidate %04d</h1>" % i,
                "<p><a href='index.html'>Back to matched-event index</a></p>",
                "<pre>%s</pre>" % html.escape(json.dumps(row, indent=2, default=jsonable))]
        for image in images: body.append(f"<p><img src='{html.escape(image)}' style='max-width:1000px'><br>{html.escape(image)}</p>")
        if not images: body.append("<p>Metadata-only page; detailed plots are generated for top-SNR or associated candidates.</p>")
        page.write_text("\n".join(body))
    fields = sorted({key for row in rows for key in row if not isinstance(row[key], (list, dict))})
    import csv
    with (directory / "matched_candidates.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields); writer.writeheader(); writer.writerows({k: row.get(k, "") for k in fields} for row in rows)
    table = ["<!doctype html><meta charset='utf-8'><title>FLASH matched-event browser</title>",
             "<h1>Matched-filter candidates</h1><p>Sorted by decreasing archived SNR. Candidate pages exist for all rows; detailed retained-waveform plots are provided for top-SNR and stored-associated candidates. SNR is the archived scalar, not a reconstructed time series.</p>",
             "<p><a href='matched_candidates.csv'>Download complete CSV</a></p>",
             "<table border='1'><tr><th>rank</th><th>ID</th><th>mode</th><th>time (s)</th><th>SNR</th><th>phase (rad)</th><th>threshold/cross-method status</th></tr>"]
    for row in rows:
        table.append("<tr><td>%d</td><td><a href='event_%04d.html'>%d</a></td><td>%s</td><td>%.6f</td><td>%.4f</td><td>%.4f</td><td>%s</td></tr>" % (row["rank"], row["candidate_id"], row["candidate_id"], html.escape(row["mode"]), row["time_s"], row["snr"], row["phase_rad"], html.escape(row["coincidence_status"])))
    table.append("</table>")
    (directory / "index.html").write_text("\n".join(table))
    return {"available": True, "count": count, "index": str(directory / "index.html"), "csv": str(directory / "matched_candidates.csv"), "detailed": detailed, "top_snr": float(matched["snr"][order[0]]) if count else None}

def vna_comparison(audit_rows):
    fit_rows = [row for row in audit_rows if row["parameter"].startswith("VNA fit result")]
    mode_rows = [row for row in audit_rows if row["parameter"].endswith("frequency-chain coordinates")]
    return {
        "05003": {
            "status": "available_in_compact_metadata",
            "fit_records": [row["value"] for row in fit_rows],
            "frequency_chain": {row["parameter"].split()[0]: row["value"] for row in mode_rows},
            "source": "Calibration/Attributes embedded BOR ODB snapshot",
        },
        "06753": {
            "status": "not_accessible_in_local_worktree_or_tmp",
            "source": "No Run 06753 ROOT, ODB snapshot, acquisition metadata or fit record was found in the accessible repository/tmp scope.",
            "fit_paths_requested": ["/Equipment/VNA/Fit/Result_mode1", "/Equipment/VNA/Fit/Result_mode2", "/Equipment/VNA/Fit/Result_mode3"],
        },
        "06890": {
            "status": "not_accessible_in_local_worktree_or_tmp",
            "source": "No Run 06890 ROOT, ODB snapshot, acquisition metadata or fit record was found in the accessible repository/tmp scope.",
            "fit_paths_requested": ["/Equipment/VNA/Fit/Result_mode1", "/Equipment/VNA/Fit/Result_mode2", "/Equipment/VNA/Fit/Result_mode3"],
        },
        "interpretation": {
            "QL": "not stored for 05003; any QL_derived field is conditional on QL=Q0/(1+beta1+beta2) and is not a measured replacement.",
            "online_vna": "diagnostic-only; no matched-filter template, IF, threshold or event selection is changed."
        }
    }

def figure_caption(name, summary):
    stem = Path(name).stem
    if "mean_psd_rebinned" in stem:
        return "Archived full-run bilateral mean PSD density from 10 Hz bins, overlap-weighted to exactly fs/16384 = 305.17578125 Hz; integrated power is checked before and after rebinning. This is not a short-FFT estimator."
    if "mean_psd_if_zoom" in stem:
        return "Zoom of the archived full-run bilateral mean PSD around a stored frequency-chain coordinate; the coordinate is labeled as nominal or derived-supported in the metadata table."
    if "mean_psd" in stem:
        return "Archived full-run bilateral mean PSD at its native 10 Hz frequency centres, in V²/Hz at the ADC plane; it is not reconstructed from retained snippets."
    if "iq_histogram" in stem:
        return "Archived full-run I and Q histograms, recentered for display on the measured window-mean values. The JSON records the sigma definition, displayed population and out-of-display counts; histogram overflow counters are not silently invented."
    if "iq_constellation" in stem:
        return "Archived full-run 2-D I/Q population, displayed in measured-mean and sigma coordinates with a ±9σ limit. Zero bins are left unfilled and out-of-display population is recorded in JSON."
    if "ac_histogram" in stem:
        return "Archived full-run AC-amplitude histogram in the producer coordinate, shown on a logarithmic count axis; zero-count bins are omitted from the plotted step but remain part of the stored population."
    if "phase_histogram" in stem or "phase_difference" in stem:
        return "Archived full-run phase population using the stored angular convention and binning; no phase values are reconstructed from selected snippets."
    if "event_ch" in stem:
        return "One selected retained event snippet: six original ADC channels, with exact snippet identity and boundaries in selected_waveforms JSON. This is not an all-events plot."
    if "random_ch" in stem:
        return "One selected 5,000-sample random-noise snippet from the retained catalog; it is not a full-run noise estimate."
    if "mean_I" in stem or "mean_Q" in stem or "rms_V" in stem or "ac_rms" in stem:
        return "Per-window archived statistic: one-second acquisition windows, physical ADC-plane units, and the stored definition shown by the field name. This is not a pointwise waveform statistic."
    if "covariance" in stem:
        return "Archived six-channel covariance product from the Revision 3 full-run statistical accumulator."
    return "Scientific report figure; source population, units and estimator are described in the accompanying JSON inventory and report section."

def report(path, output, modes, compare=None, event_indices=(), random_indices=(), inventory_only=False):
    output.mkdir(parents=True, exist_ok=True)
    with uproot.open(path) as root:
        objects = inventory(root)
        schema = json.loads(text_object(root, "BurstV32/schema") or "{}")
        policy = json.loads(text_object(root, "BurstV32/policy") or "{}")
        config = json.loads(text_object(root, "BurstV32/config_resolved_json") or "{}")
        modes = tuple(modes or MODES)
        object_names = set(objects)
        mandatory = {"BurstV32/schema", "BurstV32/policy", "BurstV32/threshold",
                     "BurstV32/matched", "BurstV32/snippets", "BurstV32/adc",
                     "revision3/random_noise_catalog", "revision3/random_noise_adc"}
        unavailable = []
        if not any(name.startswith("short_psd") for name in object_names):
            unavailable.append("archived short/1-second FFT products")
        if not any(name.endswith("/complex_fft") for name in object_names):
            unavailable.append("complex FFT coefficient arrays")
        unavailable.append("full-run PSD estimated from retained snippets (not substituted)")
        # Mode-specific IF coordinates are added to the audit when stored metadata supports them.
        summary = {"input": str(path.resolve()), "bytes": path.stat().st_size,
                   "sha256": sha256(path), "root_schema": schema, "policy": policy,
                   "config_resolved": config, "object_count": len(objects),
                   "identity": {"run": policy.get("run"), "fs_hz": schema.get("fs_hz"),
                                "live_time_s": policy.get("live_time_s"),
                                "channel_pairs": schema.get("channel_pairs"),
                                "iq_convention": schema.get("iq_convention"),
                                "adc_scale_v_per_count": schema.get("scale_v_per_count"),
                                "source": policy.get("source"),
                                "config_sha256": config.get("derived", {}).get("config_sha256")},
                   "configuration": {
                       "sample_rate_hz": schema.get("fs_hz"),
                       "adc_scale_v_per_count": schema.get("scale_v_per_count"),
                       "channel_pairs": schema.get("channel_pairs"),
                       "iq_convention": schema.get("iq_convention"),
                       "lo_settings": config.get("derived", {}).get("lo", {}),
                       "matched_filter": config.get("matched_filter", {}),
                       "vna_validation": config.get("vna_validation", {}),
                       "available": ["sample rate", "ADC scale", "channel mapping",
                                     "I/Q convention", "LO/telemetry ODB snapshot",
                                     "matched-filter configuration"],
                       "unavailable_or_not_stored": [
                           "acquisition-discontinuity catalog; a quality-break record is present",
                           "VNA loaded QL and fit-derived decay times (the embedded fit has Q0 only)"],
                   },
                   "native_anomaly_trees_present": sorted(NATIVE_ANOMALIES & object_names),
                   "intentional_stage2_exclusions": sorted(NATIVE_ANOMALIES),
                   "missing_mandatory_products": sorted(mandatory - object_names),
                   "unavailable_products": unavailable,
                   "inventory": objects, "modes": {}}
        audit_rows = metadata_audit(root)
        summary["metadata_audit"] = audit_rows
        def audit_values(parameter):
            return [row["value"] for row in audit_rows if row["parameter"] == parameter]
        summary["identity"]["metadata_recovered"] = {
            "bor_unix": audit_values("run_start_unix"),
            "eor_unix": audit_values("run_end_unix_eor"),
            "rf_lo_hz_bor": audit_values("RF/LO primary frequency (BOR)"),
            "run_duration_from_headers_s": (
                audit_values("run_end_unix_eor")[0] - audit_values("run_start_unix")[0]
                if audit_values("run_end_unix_eor") and audit_values("run_start_unix") else None),
        }
        summary["configuration"]["metadata_audit_rows"] = len(audit_rows)
        summary["configuration"]["mode_frequency_chain"] = [
            row["value"] for row in audit_rows if row["parameter"].endswith("frequency-chain coordinates")
        ]
        mode_coordinates = {
            row["parameter"].split()[0]: row["value"]
            for row in audit_rows if row["parameter"].endswith("frequency-chain coordinates")
        }
        plots = []
        spectra = {}
        if not inventory_only:
            for mode in modes:
                stats = statistics(root, mode)
                summary["modes"][mode] = {"statistics": {k: jsonable(v) for k, v in stats.items() if k != "available"},
                    "statistics_available": stats.get("available", False),
                    "histograms": {k: {"shape": list(v.shape), "dtype": str(v.dtype)} for k, v in mode_histograms(root, mode).items()}}
                if stats.get("available"):
                    x = np.arange(stats["count"])
                    for field in ("mean_I_V", "mean_Qhardware_V", "rms_V", "ac_rms_V", "correlation"):
                        plots.append(savefig(output / f"{mode}_{field}.png", f"{mode} window {field}", "window", field, x, stats[field]))
                psd_name = f"{mode}/Spectra/mean_psd"
                if psd_name in root:
                    psd = root[psd_name]["value"].array(library="np")
                    first = float(schema.get("spectral_psd", {}).get("frequency_first_hz", -len(psd)*5))
                    spacing = float(schema.get("spectral_psd", {}).get("bin_width_hz", 10.0))
                    freq = first + spacing * np.arange(len(psd))
                    spectra[mode] = (freq, psd)
                    plots.append(savefig(output / f"{mode}_mean_psd.png", f"{mode} archived bilateral mean PSD — native 10 Hz bins", "frequency (Hz)", "V²/Hz at ADC plane", freq, psd, log=True))
                    plots.append(savefig(output / f"{mode}_mean_psd_linear.png", f"{mode} archived bilateral mean PSD — native 10 Hz bins", "frequency (Hz)", "V²/Hz at ADC plane", freq, psd))
                    target_hz = float(schema.get("fs_hz", 5_000_000.0)) / 16384.0
                    rebinned_freq, rebinned_psd = rebin_density(freq, psd, target_hz)
                    plots.append(savefig(output / f"{mode}_mean_psd_rebinned_305hz.png",
                                         f"{mode} archived 10 Hz mean PSD rebinned to {target_hz:.9f} Hz",
                                         "frequency (Hz)", "V²/Hz at ADC plane",
                                         rebinned_freq, rebinned_psd, log=True))
                    input_power = float(np.sum(np.asarray(psd, dtype=float)) * spacing)
                    output_power = float(np.sum(np.asarray(rebinned_psd, dtype=float)) * target_hz)
                    if np.any(np.asarray(psd) > 0) and not np.any(rebinned_psd > 0):
                        raise ValueError(f"{mode}: nonzero archived PSD rebinned to all zeros")
                    coordinate = mode_coordinates.get(mode, {})
                    center_hz = coordinate.get("center_digital_IQ_hz")
                    if center_hz is not None:
                        zoom = np.abs(freq - float(center_hz)) <= 200000.0
                        plots.append(savefig(output / f"{mode}_mean_psd_if_zoom.png",
                                             f"{mode} PSD around stored digital-IQ center ({float(center_hz):.0f} Hz)",
                                             "frequency (Hz)", "V²/Hz at ADC plane",
                                             freq[zoom], psd[zoom], log=True))
                    summary.setdefault("spectral_products", {}).setdefault(mode, {})["native"] = {
                        "bin_width_hz": spacing, "bins": int(len(psd)),
                        "integrated_power": float(np.sum(np.asarray(psd, dtype=np.float64)) * spacing)}
                    psd_array = np.asarray(psd)
                    summary["spectral_products"][mode]["native"].update({
                        "dtype": str(psd_array.dtype),
                        "finite_bins": int(np.isfinite(psd_array).sum()),
                        "positive_bins": int((psd_array > 0).sum()),
                        "zero_bins": int((psd_array == 0).sum()),
                        "minimum": float(np.min(psd_array)),
                        "maximum": float(np.max(psd_array)),
                        "frequency_first_hz": float(freq[0]),
                        "frequency_last_hz": float(freq[-1]),
                        "signed_frequency_ordering": bool(np.all(np.diff(freq) > 0)),
                        "unit": "V²/Hz at ADC plane",
                    })
                    summary["spectral_products"][mode]["rebinned_305hz"] = {
                        "bins": int(len(rebinned_psd)), "target_hz": target_hz,
                        "minimum": float(np.min(rebinned_psd)),
                        "maximum": float(np.max(rebinned_psd)),
                        "positive_bins": int((rebinned_psd > 0).sum()),
                        "zero_bins": int((rebinned_psd == 0).sum()),
                        "input_integrated_power": input_power,
                        "output_integrated_power": output_power,
                        "relative_power_error": abs(output_power - input_power) / max(abs(input_power), np.finfo(float).tiny),
                        "source_bin_definition": "10 Hz PSD centre ±5 Hz; frequency metadata from BurstV32 schema",
                        "estimator": "native 10 Hz mean PSD density, overlap-weighted power-conserving rebin; not a short-FFT PSD"}
                    if center_hz is not None:
                        summary["spectral_products"][mode]["if_zoom"] = {
                            "center_hz": float(center_hz), "half_width_hz": 200000.0,
                            "rf_reference_status": "nominal"}
                hist = mode_histograms(root, mode)
                distribution_plots, distribution_diagnostics = plot_mode_distributions(
                    output, mode, hist, stats, schema)
                plots.extend(distribution_plots)
                summary["modes"][mode]["distribution_diagnostics"] = distribution_diagnostics
                if "phase_histogram" in hist:
                    phase = np.asarray(hist["phase_histogram"])
                    plots.append(savefig(output / f"{mode}_phase_histogram.png",
                                         f"{mode} archived full-run phase distribution [-π, π)",
                                         "phase (rad)", "archived count",
                                         -np.pi + (np.arange(len(phase)) + .5) * 2*np.pi/len(phase), phase))
            if spectra:
                plots.append(save_three_mode_psd(output / "three_mode_mean_psd.png", spectra))
            for pair in (("TM010", "TM011"), ("TM010", "TM012"), ("TM011", "TM012")):
                name = "revision3/phase_difference_{}_{}".format(*pair)
                value = histogram(root, name)
                if value is not None:
                    plots.append(savefig(output / f"phase_difference_{pair[0]}_{pair[1]}.png", f"{pair[0]}–{pair[1]} phase difference", "stored bin", "count", np.arange(len(value)), value))
            covariance = histogram(root, "revision3/adc_covariance_v2")
            if covariance is not None:
                plots.append(plot_matrix(output / "adc_covariance.png", "six-channel ADC covariance", covariance, [f"ch{i}" for i in range(6)]))
            summary["catalogs"] = catalog_summary(root)
            summary["matched_assessment"] = matched_assessment(root, modes, schema.get("fs_hz", 5_000_000.0))
            summary["matched_browser"] = matched_browser(root, output, schema, modes)
            summary["selected_waveforms"] = []
            selected = selected_waveforms(root, event_indices, random_indices)
            for group in selected.values():
                for item in group:
                    summary["selected_waveforms"].append({k: v for k, v in item.items() if k != "adc"} | {"shape": list(item["adc"].shape), "dtype": str(item["adc"].dtype)})
                    kind = "event" if group is selected["events"] else "random"
                    association = ("matched rows " + str([x["row"] for x in item.get("matched_candidates", [])]) +
                                   "; threshold rows " + str([x["row"] for x in item.get("threshold_events", [])]))
                    for channel in range(6):
                        plots.append(savefig(output / f"{item['index']}_{kind}_ch{channel}.png",
                                             f"{kind} snippet {item['index']} | ADC ch{channel} | samples {item['start']}:{item['stop']} | {association}",
                                             "local sample index", "ADC counts", np.arange(len(item["adc"])), item["adc"][:, channel]))
                    pairs = schema.get("channel_pairs", {})
                    scales = schema.get("scale_v_per_count", [1.0] * 6)
                    for mode in modes:
                        if mode in pairs:
                            i, q = pairs[mode]
                            z = item["adc"][:, i] * float(scales[i]) - 1j * item["adc"][:, q] * float(scales[q])
                            plots.append(save_complex(output / f"{item['index']}_{kind}_{mode}_complex.png", f"{mode} complex amplitude", z))
        if compare:
            with uproot.open(compare) as other:
                other_objects = set(other.classnames(cycle=False))
                summary["comparison"] = {"path": str(compare.resolve()), "sha256": sha256(compare),
                    "bytes": compare.stat().st_size, "missing_in_input": sorted(other_objects-set(objects)),
                    "extra_in_input": sorted(set(objects)-other_objects)}
        summary["plots"] = [p for p in plots if p]
        summary["max_rss_kib"] = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    summary["vna_comparison"] = vna_comparison(summary["metadata_audit"])
    (output / "inventory.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    (output / "metadata_audit.json").write_text(json.dumps(summary["metadata_audit"], indent=2, sort_keys=True) + "\n")
    (output / "vna_comparison.json").write_text(json.dumps(summary["vna_comparison"], indent=2, sort_keys=True) + "\n")
    sections = ["<h1>FLASH/QUAX ROOT v3.2 scientific run report</h1>"]
    sections.append("<nav><a href='#overview'>Overview</a> · <a href='#noise'>Noise/statistics</a> · <a href='#spectra'>Spectra</a> · <a href='#bursts'>Bursts</a> · <a href='#matched'>Matched events</a> · <a href='#inventory'>Inventory appendix</a></nav>")
    sections.append(f"<p><b>Input:</b> {html.escape(str(path))}<br><b>SHA-256:</b> {summary['sha256']}<br><b>Bytes:</b> {summary['bytes']:,}</p>")
    sections.append("<h2 id='overview'>Overview and experimental configuration</h2><pre>" +
                    html.escape(json.dumps({k: summary[k] for k in ('identity','configuration','root_schema','policy',
                    'native_anomaly_trees_present','intentional_stage2_exclusions','missing_mandatory_products',
                    'unavailable_products')}, indent=2, default=jsonable)) +
                    "</pre><p><a href='metadata_audit.json'>Download complete metadata audit JSON</a> · "
                    "<a href='vna_comparison.json'>Download VNA run comparison/audit JSON</a></p>")
    meta_rows = []
    for row in summary["metadata_audit"]:
        meta_rows.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" %
                         tuple(html.escape(str(row.get(k, ""))) for k in
                               ("parameter", "root_object", "field", "value", "units", "status")))
    sections.append("<h3>Recovered metadata table</h3><table border='1'><tr><th>Parameter</th><th>ROOT object</th><th>Field</th><th>Value</th><th>Units</th><th>Status</th></tr>" +
                    "".join(meta_rows) + "</table>")
    sections.append("<h2 id='noise'>Noise and statistical characterization</h2><p>Stored full-run/window statistics and Revision 3 distributions are used where present. ADC-selected plots are explicitly local snippets.</p>")
    sections.append("<h2 id='spectra'>Spectral characterization</h2><p>Native bilateral 10 Hz mean PSDs, exact fs/16384 rebinnings, and zooms around the recovered frequency-chain coordinates are shown. The rebin conserves integrated density power and is not a historical short-Hann/rectangular estimator.</p>")
    sections.append("<h2 id='figure-guide'>Figure guide</h2><p>Full-run archived products are distinguished from one-second window statistics and selected local snippets. PSD figures use V²/Hz at the ADC plane; histogram counts are archived populations; event figures identify the retained snippet rather than implying coverage of all events. Missing overflow counters, complex FFT coefficients, and calibrated significance are reported as unavailable rather than reconstructed.</p>")
    sections.append("<h2 id='bursts'>Burst statistics and coincidences</h2><p>Counts are taken from the retained catalogs. Nested threshold records are not interpreted as independent physical events; absent cross-method/coincidence products are reported as absent.</p>")
    sections.append("<h2 id='inventory'>Technical inventory appendix</h2><table border='1'><tr><th>Object</th><th>Kind</th><th>Entries/shape</th><th>Branches</th></tr>" + "".join(f"<tr><td>{html.escape(n)}</td><td>{html.escape(str(v.get('kind')))}</td><td>{html.escape(str(v.get('entries', '')))}</td><td>{html.escape(', '.join(v.get('branches', {}).keys()))}</td></tr>" for n,v in objects.items()) + "</table>")
    sections.append("<h2>Scientific summaries</h2><pre>" + html.escape(json.dumps({k: summary[k] for k in ('modes','catalogs','selected_waveforms','matched_browser','comparison') if k in summary}, indent=2, default=jsonable)) + "</pre>")
    if summary.get("matched_browser", {}).get("index"):
        sections.append("<h2 id='matched'>Matched-event browser</h2><p><a href='matched_events/index.html'>Open ranked matched-event index</a> "
                        "(all %d candidate pages; detailed waveform/complex/FFT plots for %d highest-SNR or associated candidates).</p>" %
                        (summary["matched_browser"]["count"], len(summary["matched_browser"]["detailed"])))
    sections.append("<h2>Figures</h2>" + "\n".join(f"<p><img src='{html.escape(Path(p).name)}' style='max-width:900px'><br>{html.escape(Path(p).name)}</p>" for p in summary['plots']))
    (output / "report.html").write_text("<!doctype html><meta charset='utf-8'><title>FLASH ROOT v3.2 inspection</title>" + "\n".join(sections))
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--mode", choices=MODES, action="append")
    parser.add_argument("--compare", type=Path)
    parser.add_argument("--event-snippet", type=int, action="append", default=[])
    parser.add_argument("--random-snippet", type=int, action="append", default=[])
    parser.add_argument("--inventory-only", action="store_true")
    args = parser.parse_args(argv)
    if not args.root.is_file():
        parser.error(f"ROOT file not found: {args.root}")
    output = args.output_dir or args.root.with_name(args.root.stem + "-inspection")
    summary = report(args.root, output, args.mode, args.compare, args.event_snippet, args.random_snippet, args.inventory_only)
    print("FLASH ROOT v3.2 scientific inspection")
    print(f"Input: {args.root}")
    print(f"SHA-256: {summary['sha256']}")
    print(f"Bytes: {summary['bytes']:,}; objects: {summary['object_count']}")
    print(f"Policy: {summary['policy'].get('policy', 'unavailable')}")
    print(f"Native anomaly trees present: {summary['native_anomaly_trees_present'] or 'none (intentional Stage 2 exclusion)'}")
    print(f"Figures: {len(summary.get('plots', []))}; matplotlib: {'available' if plt is not None else 'unavailable'}")
    print(f"Inspector max RSS: {summary.get('max_rss_kib', 0):,} KiB")
    print(f"HTML report: {output / 'report.html'}")
    print(f"JSON inventory: {output / 'inventory.json'}")


if __name__ == "__main__":
    main()
