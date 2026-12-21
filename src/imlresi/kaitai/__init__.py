"""Experimental reader for binary .rgp files (firmware up to 1.32), made with
Kaitai Struct (https://kaitai.io). Needs the imlresi[kaitai] extra.

iml_rgp_bin.ksy describes the format; iml_rgp_bin.py is generated from it by
`make ksy`, so don't edit that. Trace.read() doesn't use any of this: it has
its own hand-written imlresi.trace.read_bin().
"""
from .iml_rgp_bin import ImlRgpBin

__all__ = ["ImlRgpBin", "read_bin"]


def read_bin(fn):
    """Read a binary .rgp file into the dict that imlresi.trace.read_bin()
    returns.

    The two differ on damaged files. This one trusts the header's sample
    count and feed flag: extra data is left out of the profiles, and too
    little raises EOFError. trace.read_bin() goes by how much data there is.
    """
    with open(fn, 'rb') as f:
        raw = f.read()
    d = ImlRgpBin.from_bytes(raw)
    s = d.settings
    return {
        'header': {
            'toolserial': d.serial.value,
            'firmware_version': d.firmware_version.value,
            'SNRelectronic': d.electronic_serials.value,
            'hardwareVersion': d.hardware_versions.value,
            'date': d.date.value,
            'time': d.time.value,
            'measurement_number': d.measurement_number,
            'description': d.id_number.value,
            'direction': d.direction.value,
            'species': d.species.value,
            'location': d.location.value,
            'name': d.name.value,
            'comment': "\t".join(c.value for c in d.comments),
        },
        'settings': {
            'max_drill_depth': s.device_length_raw / 10,
            'depth_mode': s.depth_mode,
            'preselected_depth': s.preselected_depth,
            'drill_depth': s.drill_depth_raw / 10,
            'feed_speed': s.feed_speed_raw / 10,
            'drill_resolution': s.resolution_amp,
            'feed_resolution': float(s.resolution_feed),
            'samples_per_mm': float(s.resolution_feed),
            'drill_motor_offset': s.offset_drill,
            'feed_motor_offset': s.offset_feed,
            'needle_speed': s.needle_speed,
            'max_feed_amplitude': s.max_feed_raw / 100,
            'max_drill_amplitude': s.max_drill_raw / 100,
        },
        'drill': [v / 100 for v in d.drill],
        'feed': [v / 100 for v in d.feed] if s.feed_on else [],
        'raw': raw,
    }
