meta:
  id: iml_rgp_bin
  title: IML-RESI PowerDrill binary trace
  file-extension: rgp
  license: MIT
  encoding: UTF-8
  endian: le
doc: |
  The binary .rgp format written by IML-RESI PowerDrill (PD series)
  instruments with firmware up to 1.32; later firmware writes JSON. IML hasn't
  published it: this was worked out from files, and from the JSON format,
  which has the same settings in much the same order.

  Fields marked "Inferred" were checked against 6,436 different field traces
  (firmware 1.29 to 1.32), not against anything from IML.
seq:
  - id: magic
    contents: [18, "IML-RESI PD-SERIES"]
    doc: A length-prefixed string like the ones after it, always the same.
  - id: unknown1
    type: pbytes
    doc: Three zero bytes in every file seen.
  - id: serial
    type: pstr
    doc: Instrument serial, e.g. PD400-0468.
  - id: firmware_version
    type: pstr
  - id: electronic_serials
    type: pstr
  - id: hardware_versions
    type: pstr
  - id: date
    type: pstr
    doc: dd.mm.yyyy
  - id: time
    type: pstr
    doc: HH:MM:SS, instrument clock.
  - id: measurement_number
    type: u4
  - id: id_number
    type: pstr
  - id: settings
    type: settings
    size: 81
  - id: direction
    type: pstr
  - id: species
    type: pstr
  - id: location
    type: pstr
  - id: name
    type: pstr
  - id: unknown2
    size: 108
    doc: |
      Mostly zeros. As 27 u4, number 22 is always 1 and number 24 always 50;
      2 and 7 vary.
  - id: assessments
    type: assessment
    repeat: expr
    repeat-expr: 6
  - id: comments
    type: pstr
    repeat: expr
    repeat-expr: 6
  - id: drill
    type: u2
    repeat: expr
    repeat-expr: settings.num_samples
    doc: Drill amplitude, 1/100 %.
  - id: feed
    type: u2
    repeat: expr
    repeat-expr: settings.num_samples
    if: settings.feed_on == 1
    doc: Feed amplitude, 1/100 %.
  - id: trailing
    size-eos: true
    doc: Empty, except in damaged files.
types:
  pstr:
    doc: String with a one-byte length in front.
    seq:
      - id: len_value
        type: u1
      - id: value
        type: str
        size: len_value
  pbytes:
    seq:
      - id: len_value
        type: u1
      - id: value
        size: len_value
  assessment:
    seq:
      - id: start
        type: f4
        doc: cm
      - id: stop
        type: f4
        doc: cm
      - id: text
        type: pstr
  settings:
    seq:
      - id: device_length_raw
        type: u4
        doc: 1/10 mm
      - id: depth_mode
        type: u1
        doc: A guess, from its place in the JSON format.
      - id: preselected_depth
        type: u4
        doc: A guess, from its place in the JSON format.
      - id: drill_depth_raw
        type: u4
        doc: 1/10 mm
      - id: feed_speed_raw
        type: u4
        doc: 1/10 cm/min
      - id: resolution_amp
        type: u4
      - id: resolution_feed
        type: u4
        doc: Samples per mm.
      - id: feed_on
        type: u4
        valid:
          any-of: [0, 1]
        doc: |
          Inferred. 1 when feed amplitudes follow the drill ones, as many
          again: true of every file checked.
      - id: offset_drill
        type: u4
      - id: offset_feed
        type: u4
      - id: nc_on
        type: u4
        doc: Inferred, from the JSON format's ncOn. Not tested against one.
      - id: nc_state
        type: u1
        doc: Inferred, from the JSON format's ncState. Not tested against one.
      - id: tilt_on
        type: u1
        doc: Inferred. The angles below are zero whenever this is 0.
      - id: unknown3
        size: 5
        doc: Zero in every file seen. JSON has tiltRelOn, tiltRelAngle here.
      - id: angles
        type: f4
        repeat: expr
        repeat-expr: 3
        doc: |
          Inferred: degrees, from the tilt sensor. Which one is JSON's
          tiltAngle isn't known. With tilt_on, the first is 70 to 110 in
          every 1.32 file, but in 1.31 it's the first in about three quarters
          of the files and the third in the rest.
      - id: needle_speed
        type: u4
        doc: 1/min
      - id: max_feed_raw
        type: u4
        doc: 1/100 %
      - id: max_drill_raw
        type: u4
        doc: 1/100 %
      - id: abort_state
        type: u1
      - id: diameter
        type: f4
        doc: cm
      - id: level
        type: f4
        doc: cm
    instances:
      num_samples:
        value: drill_depth_raw * resolution_feed / 10
        doc: Length of the drill profile, and of the feed one if there is one.
