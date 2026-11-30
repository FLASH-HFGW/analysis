"""Read BurstV32 waveform and coincidence tables alongside iq_products readers."""
import json

import numpy as np


def read_snippet(file, snippet_id, mode):
    """Return (segment, indices, complex ADC volts), or None for a missing snippet."""
    if snippet_id == -1:
        return None
    burst = file["BurstV32"]
    schema = json.loads(str(burst["schema"]))
    table = burst["snippets"]
    if not 0 <= snippet_id < table.num_entries:
        raise IndexError(snippet_id)
    row = table.arrays(entry_start=snippet_id, entry_stop=snippet_id+1, library="np")
    start, stop, offset, segment = (int(row[name][0]) for name in
                                    ("start", "stop", "adc_offset", "segment"))
    i, q = schema["channel_pairs"][mode]
    names = [f"ch{i}", f"ch{q}"]
    data = burst["adc"].arrays(names, entry_start=offset, entry_stop=offset+stop-start,
                               library="np")
    scale = schema["scale_v_per_count"]
    voltage = data[names[0]]*scale[i] - 1j*data[names[1]]*scale[q]
    return segment, np.arange(start, stop), voltage
