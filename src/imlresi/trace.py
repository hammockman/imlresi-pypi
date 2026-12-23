#!/usr/bin/env python3
"""***** THIS SOFTWARE IS UNOFFICAL AND HAS NOTHING TO DO WITH IML *****

***** THIS IS NOT STABLE OR PRODUCTION READY. YOU HAVE BEEN WARNED *****


Design Notes:

- the weird distinction between 'header' and 'settings' orginated with
  the reverse engineering of the .rgp binary format




Todo:

- merge 'header' and 'settings' (as 'meta'?)
- used imutable namedtuple instead dicts as the class base data stores
- accessors?
- trace checks:
  - underload
  - overload
  - etc
- fix trace stability and tox test



History:

* Originally developed as rgp.py for ResiImportApp.
* Adapted for use with HQPupdater
* Used with OFO1 data loading
* Transition to PyPi package



jh, Jun 2026
jh, Feb 2026
jh, Mar 2022
jh, Jun 2021
jh, Jun 2020
jh, June 2016

"""

from struct import unpack
from collections import namedtuple
from pathlib import Path
import re
import warnings
import logging
import ujson as json  # faster; minifies by default
import numpy as np
from .calibration import as_request_fields, calibration_for
from . import resiapi_v2

logger = logging.getLogger(__name__)


class ResiAPIError(Exception):
    """Custom exception raised when the Resi API request fails."""
    def __init__(self, message, status_code=None, response_text=None):
        super().__init__(message)
        self.status_code = status_code
        self.response_text = response_text


def load_iml_json(fn):
    """The json-like format IML uses sometimes isn't exactly JSON.

    E.g.: when PD-Tools translates an rgp file with multi line comment
    from binary to json formats it embeds TAB (\x09) characters in
    the "remark field. This breaks JSON parsers.
    """
    # IML's JSON is UTF-8 (e.g. the "°" and "±" in .pdc locations); don't
    # depend on the platform's default encoding
    with open(fn, 'r', encoding='utf-8') as f:
        s = f.read()
    s = s.replace("\t", "\\t")
    
    return json.loads(s), s


def identify_format(fn):
    """
    Identify the trace file format
    """
    with open(fn, 'rb') as f:
        byte1 = bytes(f.read(1))
    if not byte1:
        raise ValueError(f"{fn}: empty file, not a trace")
    if byte1 == b'\x12':
        fmt = 'bin'
    elif byte1 == b'\x7b':  # '{'=='\x7b'
        data, _ = load_iml_json(fn)
        if "dateTime" in data['header']:
            fmt = 'pdc'
        else:
            fmt = 'json'
    else:
        with open(fn, 'rb') as f:
            line1 = f.readline().strip()
        if line1 == b'0F02':
            fmt = 'txt2'
        else:
            fmt = 'txt1'

    return fmt


def read_text_lines(fn):
    """Lines of a PD-Tools text export. These come from Windows, so fall
    back to cp1252 when the file isn't valid UTF-8."""
    with open(fn, 'rb') as f:
        b = f.read()
    try:
        s = b.decode('utf-8')
    except UnicodeDecodeError:
        s = b.decode('cp1252', errors='replace')
    return s.splitlines()


def read_bin(fn):
    """Read a trace (*.rgp) stored in the binary format IML used until firmware
    version 1.32.

    The header says how many samples there are and whether feed data follows
    the drill data. Anything after that is left out, with a warning; if there
    is less, what there is is returned, with a warning.
    """

    def get_next_nbyte_string(f):
        nbytes, = unpack("<B", f.read(1))
        return f.read(nbytes).decode()

    def read_settings(b):
        return {
            # 'raw': b.decode(),
            'max_drill_depth':      unpack('<I', b[:4])[0]/10.,
            'depth_mode':           unpack('<B', b[4:5])[0],  # this is just a guess; need to set this in instrument and check
            'preselected_depth':    unpack('<I', b[5:9])[0],  # this is just a guess; need to set this in instrument and check
            'drill_depth':          unpack('<I', b[9:13])[0]/10,  # mm
            'feed_speed':           unpack('<I', b[13:17])[0]/10,
            'drill_resolution': unpack('<I', b[17:21])[0],
            'feed_resolution':       float(unpack('<B', b[21:22])[0]),
            'samples_per_mm':       float(unpack('<B', b[21:22])[0]),
            # 1 if feed data follows the drill data, else 0: true of all of
            # 6,436 field traces checked (firmware 1.29-1.32)
            'has_feed':             unpack('<I', b[25:29])[0] != 0,
            'drill_motor_offset':   unpack('<I', b[29:33])[0],
            'feed_motor_offset':    unpack('<I', b[33:37])[0],
            'needle_speed':         unpack('<I', b[60:64])[0],
            # the maxima of the drill and feed data: true of 1,997 of 1,998
            # binary traces with feed in resi-db (until 0.0.52 the other way
            # round)
            'max_drill_amplitude':  unpack('<I', b[64:68])[0]/100,
            'max_feed_amplitude':   unpack('<I', b[68:72])[0]/100,
            'abort_reason':         unpack('<B', b[72:73])[0],
            'diameter_cm':          unpack('<f', b[73:77])[0],
            'level_cm':             unpack('<f', b[77:81])[0],
            # todo: state c/check, tilt sensor, wood inspector, program etc settings
        }

    hdr = {}
    settings = {}
    torques = []
    with open(fn, 'rb') as f:
        for field in [
                'tooltype',
                'unknown1',
                'toolserial',
                'firmware_version',
                'SNRelectronic',
                'hardwareVersion',
                'date',
                'time'
        ]:
            hdr[field] = get_next_nbyte_string(f)

        # end-run around postgres not liking storing \u0000 in jsonb field
        hdr['unknown1'] = None

        hdr['measurement_number'] = unpack('<I', f.read(4))[0]
        hdr['description'] = get_next_nbyte_string(f)

        settings = f.read(81)

        for field in ['direction', 'species', 'location', 'name']:
            hdr[field] = get_next_nbyte_string(f)

        # 108 bytes of settings not yet decoded, except for two strings 26
        # bytes in: empty in all 8,822 field traces from electronics 1.11 1.40
        # (firmware 1.29-1.32), but "TIMBER" and "1.02 " from a PD400 with
        # electronics 2.04 2.00 2.00 and firmware 1.32, which made reading
        # them as part of a fixed 108 bytes put the data 11 bytes out
        unknown2 = f.read(26)
        hdr['program'] = [get_next_nbyte_string(f) for i in range(2)]
        unknown2 += f.read(80)
        hdr['unknown2'] = unknown2

        # 'Assessment Blocks'
        hdr['assessment'] = {}
        for iass in range(6):
            hdr['assessment'][iass] = [
                unpack('<ff', f.read(8)),
                get_next_nbyte_string(f)
            ]

        # comment(s)
        comment_lines = [get_next_nbyte_string(f) for icomment in range(6)]
        hdr['comment'] = "\t".join(comment_lines)

        # extract settings
        settings = read_settings(settings)

        # torque data
        # data stored as a sequence of little-endian 2-byte unsigned int
        data = f.read()
        nvals = len(data) // 2
        torques = [v/100 for v in unpack('<%dH' % nvals, data[:2*nvals])]
        rem = data[2*nvals:]

    if rem:
        logger.warning("%s: ignoring %i trailing byte(s)" % (fn, len(rem)))
    if not torques:
        raise ValueError(f"{fn}: no drill data in binary trace")

    # split the data into drill and feed, as the header says
    npts = round(settings['samples_per_mm']*settings['drill_depth'])
    has_feed = settings.pop('has_feed')
    feeds = []
    if npts <= 0:
        logger.warning("%s: samples_per_mm*drill_depth is %s; can't separate feed data" % (fn, npts))
    else:
        expected = npts*2 if has_feed else npts
        if len(torques) != expected:
            logger.warning("%s: %i data points where the header says %i (%i drill%s)%s" % (
                fn, len(torques), expected, npts, " and as many feed" if has_feed else ", no feed",
                "; ignoring the extra ones" if len(torques) > expected else ""))
        torques, feeds = torques[:npts], torques[npts:expected]

    # drop fields that are of no interest or that have uncertain
    # correspondence to keys in JSON trace format
    hdr.pop('tooltype')
    hdr.pop('unknown1')
    hdr.pop('unknown2')
    hdr.pop('program')
    hdr.pop('assessment')
    settings.pop('abort_reason')
    #settings.pop('preselected_depth')
    settings.pop('level_cm')
    settings.pop('diameter_cm')

    # store the original file as a byte string
    with open(fn, 'rb') as f:
        raw = f.read()

    return {
        'header': hdr,
        'drill': torques,
        'feed': feeds,
        'settings': settings,
        'raw': raw,
        }


def read_txt1(fn):
    """Read a trace (*.txt) exported from PD-Tools in the ASCII format IML used
    in v1.22.
    """

    def read_settings(lines):
        return {
            'max_drill_depth': int(lines[10])/10,
            #'depth_mode': None,
            'preselected_depth': None,
            'drill_depth':  int(lines[13])/10,
            'feed_speed': int(lines[14])/10,
            'drill_resolution': int(lines[9]),  # 10000
            'feed_resolution': int(lines[8]),  # 10000
            'samples_per_mm': float(lines[8]),  # 010
            'drill_motor_offset': int(lines[17]),  # possibly in lines[16:19]
            'feed_motor_offset': int(lines[16]),  # possibly in lines[16:19]
            'needle_speed': int(lines[15]),
            # the maxima of the feed and drill data, in that order (790 of 791
            # txt1 traces with feed in resi-db; until 0.0.52 the other way round)
            'max_drill_amplitude': int(lines[19])/100,
            'max_feed_amplitude': int(lines[18])/100,
            #'abort_reason': None,
            #'diameter_cm': int(lines[111])/100.,
            #'level_cm': int(lines[112])/100.,
            'depth_mode': 0,
        }

    def read_header(lines):
        return {
            #'tooltype': None,
            'toolserial': lines[2],
            'firmware_version': lines[1],
            'SNRelectronic': lines[3],
            'hardwareVersion': lines[4],
            'date': lines[6],
            'time': lines[7],
            'measurement_number': int(lines[0]),
            'description': lines[5],
            'direction': lines[113],
            'species': lines[114],
            'location': lines[115],
            'name': lines[116],
            #'assessment': {},
            'comment': "\t".join(lines[123:129])
        }

    def read_drill_feed(lines):
        lines = lines[129:]
        if lines[0].find(';') > -1:
            # drill;feed
            drill = []
            feed = []
            for line in lines:
                d, f = line.split(';')
                drill.append(float(d)/100.)
                feed.append(float(f)/100.)
        else:
            drill = [int(x)/100. for x in lines]
            feed = None
        return drill, feed

    lines = [line.strip() for line in read_text_lines(fn)]
    # anything identify_format() didn't recognise ends up here: a v1.22 export
    # has 129 header lines before its data
    if len(lines) < 130:
        raise ValueError(f"{fn}: not a trace file imlresi reads (too short for a "
                         f"PD-Tools 1.22 text export: {len(lines)} lines)")
    drill, feed = read_drill_feed(lines)
    return {
        'raw': "\n".join(lines),
        'header': read_header(lines),
        'drill': drill,
        'feed':  feed,
        'settings': read_settings(lines)
    }


def read_txt2(fn):
    """Read a trace (*.txt) exported from PD-Tools in the ASCII format IML used
    in v1.67
    """

    def read_settings(lines):
        return {
            'max_drill_depth': int(float(lines[18])*100.)/10.,
            'depth_mode': 0, # fixme
            'preselected_depth': None,
            'drill_depth':  float(lines[21])*10.,  # mm
            'feed_speed': float(lines[22]),
            'drill_resolution': int(lines[17]),
            'feed_resolution': int(lines[16]),
            'samples_per_mm': float(lines[16]),
            'drill_motor_offset': int(lines[25]),
            'feed_motor_offset': int(lines[24]),
            'needle_speed': int(lines[23]),
            # the maxima of the drill and feed data, in that order (175 of 175
            # txt2 traces with feed in resi-db; until 0.0.52 the other way round)
            'max_drill_amplitude': float(lines[26]),
            'max_feed_amplitude': float(lines[27]),
            #'abort_reason': None,
            #'diameter_cm': None, # embedded nowhere in txt2 format!!!
            #'level_cm': float(lines[256].split(",")[0].replace('"','')),
        }

    def read_header(lines):
        return {
            #'tooltype': None,
            'toolserial': lines[2],
            'firmware_version': lines[3],
            'SNRelectronic': lines[4],
            'hardwareVersion': lines[5],
            'date': f"{int(lines[12]):02d}.{int(lines[11]):02d}.{int(lines[10]):04d}",
            'time': f"{int(lines[13]):02d}:{int(lines[14]):02d}:{int(lines[15]):02d}",
            'measurement_number': int(lines[7]),
            'description': lines[8],
            'direction': lines[256].split(",")[1].replace('"',''),
            'species': lines[256].split(",")[2].replace('"',''),
            'location': lines[256].split(",")[3].replace('"',''),
            'name': lines[256].split(",")[4].replace('"',''),
            #'assessment': {},
            'comment': lines[9],
        }

    lines = [line.strip() for line in read_text_lines(fn)]
    return {
        'raw': "\n".join(lines),
        'header': read_header(lines),
        'drill': [float(x) for x in lines[252].split(",") if x.strip()],
        'feed': [float(x) for x in lines[253].split(",") if x.strip()],  # empty when feed was not recorded
        'settings': read_settings(lines)
    }


def read_json(fn):
    """Read a trace (*.rgp) JSON format IML used in firmwares after 1.32

    The .pdc json is very similar, but has fields in 'header' that the
    .rgp version stored in 'app', presumably because they were added
    via the app in a post-processing step???

    """

    def read_settings(J):
        return {
            'max_drill_depth': int(J['header']['deviceLength']*100)/10, # mm
            'depth_mode': J['header']['depthMode'],
            'preselected_depth':  J['header']['depthPresel'],  # 0.00,
            'drill_depth':  J['header']['depthMsmt']*10, # mm
            'feed_speed': J['header']['speedFeed'],
            'drill_resolution': J['header']['resolutionAmp'], # 10000
            "feed_resolution": J['header']['resolutionFeed'], # 10
            'samples_per_mm': J['header']['resolutionAmp']/1000,  # a total guess
            'drill_motor_offset':  J['header']['offsetDrill'],
            'feed_motor_offset':   J['header']['offsetFeed'],
            'needle_speed': J['header']['speedDrill'],
            'max_drill_amplitude': J['header']['ampMaxDrill'],  # todo: misnomer?
            'max_feed_amplitude': J['header']['ampMaxFeed'],  # todo: misnomer?
            #"memoryId": "",
            "deviceLength": J['header']['deviceLength'],   # 40.01,
            "depthMode": J['header']['depthMode'],  # 0,
            "abortState": J['header']['abortState'],  # 3,
            "feedOn": J['header']['feedOn'],  # 1,
            "ncOn": J['header']['ncOn'],  # 0,
            "ncState": J['header']['ncState'] , # 0,
            "tiltOn": J['header']['tiltOn'],  # 0,
            "tiltRelOn": J['header']['tiltRelOn'],  # 0,
            "tiltRelAngle":J['header']['tiltRelAngle'],  # 0.0,
            "tiltAngle": J['header']['tiltAngle'],  # 0.0,
            "diameter": J['header']['diameter'],  # 10.64,
            #"wiInstalled": 0,
            #'abort_reason': None,
            #'diameter_cm': J['header']['diameter'], # NOT the same as diameter_cm in binary data!!!
            #'level_cm': float(J['app']['object'][0]),
        }

    def read_header(J):
        try:
            # this will work if .pdc
            return {
                #'tooltype': None,
                'toolserial': J['header']['snrMachine'],
                'firmware_version': J['header']['verFirmware'],
                'SNRelectronic': J['header']['snrElectronic'],
                'hardwareVersion': J['header']['verElectronic'],
                'date': J['header']['date'],
                'time': J['header']['time'],
                'measurement_number': J['header']['number'],
                'description': J['header']['idNumber'],
                'direction': J['header']['direction'],
                'species': J['header']['species'],
                'location': J['header']['location'],
                'name': J['header']['name'],
                #'assessment': {},
                'comment': J['header']['remark'],
            }
        except KeyError:
            # but if .rgp this will work, but might get name,
            # location, direction, etc from dummy data inserted below
            return {
                #'tooltype': None,
                'toolserial': J['header']['snrMachine'],
                'firmware_version': J['header']['verFirmware'],
                'SNRelectronic': J['header']['snrElectronic'],
                'hardwareVersion': J['header']['verElectronic'],
                'date': J['header']['date'],
                'time': J['header']['time'],
                'measurement_number': J['header']['number'],
                'description': J['header']['idNumber'],
                'direction': J['app']['object'][1],
                'species': J['app']['object'][2],
                'location': J['app']['object'][3],
                'name': J['app']['object'][4],
                #'assessment': {},
                'comment': J['header']['remark'],
            }

    try:
        J, raw = load_iml_json(fn)
    except Exception as err:
        raise ValueError(f'{fn}:{err}. Invalid JSON?')
    if J.get("device") != "0F02" or J.get("version") != 2:
        raise ValueError(f'{fn}: unsupported trace (device={J.get("device")!r}, version={J.get("version")!r})')

    # make date and time encoding consistent
    if 'dateDay' in J['header']: # JSON format
        J['header']['date'] = '%02d.%02d.%04d' % (
            int(J['header']['dateDay']),
            int(J['header']['dateMonth']),
            int(J['header']['dateYear'])
        )
        J['header']['time'] = '%02d:%02d:%02d' % (
            int(J['header']['timeHour']),
            int(J['header']['timeMinute']),
            int(J['header']['timeSecond'])
        )
        for k in (
                'dateDay',
                'dateMonth',
                'dateYear',
                'timeHour',
                'timeMinute',
                'timeSecond'
        ):
            J['header'].pop(k)
    elif 'dateTime' in J['header']: # PDC format
        from datetime import datetime
        drilltime = datetime.strptime(
            J['header']['dateTime'],
            "%Y%m%d-%H:%M:%S"
        )
        J['header']['date'] = drilltime.strftime("%d.%m.%Y")
        J['header']['time'] = drilltime.strftime("%H:%M:%S")
        J['header'].pop('dateTime')

    # ensure /app/object exists
    if 'app' not in J:
        J['app'] = {}
    if 'object' not in J['app']:
        # 0.?, 1.direction, 2.species, 3.location, 4.name
        J['app']['object'] = [None, None, None, None, None]

    return {
        'raw': raw,
        'header': read_header(J),
        'drill': J["profile"]["drill"],
        'feed': J["profile"]["feed"],
        'settings': read_settings(J)
    }


def read_pdc(fn):
    return read_json(fn)


def create_jdata(mapdict, meta, data):
    """
    Initialise an object with the same structure as the .rgp json trace format.

    The .pdc JSON is similar but not identical (date, extar fields, ...)

    data can have keys drill and feed

    Todo:

    * checksums
    """
    rgp = {
        # so far everything I've seen has device=0F02 and version=2
        "device": "0F02",
        "version": 2,
        "header": {
            "snrMachine": "PD???-????",
            "verFirmware": "?.??",
            "memoryId": "????????????",
            "snrElectronic": "????? ????? ?????",
            "verElectronic": "?.?? ?.?? ?.??",
            "dateYear": 0,
            "dateMonth": 0,
            "dateDay": 0,
            "timeHour": 0,
            "timeMinute": 0,
            "timeSecond": 0,
            "number": 0,
            "idNumber": "?",  # user specified Id string
            "remark": "?",  # user specified comment string
            "deviceLength": 0,
            "depthMode": 0,
            "depthPresel": 0,
            "depthMsmt": 0,
            "ampMaxFeed": 0,
            "ampMaxDrill": 0,
            "abortState": 0,
            "feedOn": 0,
            "ncOn": 0,
            "ncState": 0,
            "tiltOn": 0,
            "tiltRelOn": 0,
            "tiltRelAngle": 0.0,
            "tiltAngle": 0.0,
            "diameter": 0.0,
            "offsetDrill": 0,
            "offsetFeed": 0,
            "resolutionAmp": 0,
            "speedFeed": 0,
            "speedDrill": 0,
            "resolutionFeed": 0,
            "wiInstalled": 0,
            "wi": {
                # ...
            }
        },
        "profile": {
            'drill': [],
            'feed': []
        },
        "wiPoleResult": {
            # ...
        },
        "app": {
            # ...
        },
        "assessment": {
            # ...
        }
    }

    for k in ('drill', 'feed'):
        try:
            if data[k] is not None:
                rgp['profile'][k] = list(map(float, data[k]))
        except KeyError:
            logger.warning("missing %s data" % k)

    for k in rgp['header'].keys():
        if k not in mapdict:
            continue
        f = mapdict[k]
        if not f:
            continue
        # keep the template default when the format lacks a setting (a
        # missing key, as for feedOn/tiltOn in binary traces, or None, as for
        # preselected_depth in txt exports): writing None instead of 0
        # changes Trace.hash() for traces already stored under the old hash
        try:
            v = f(meta)
        except KeyError:
            continue
        if v is not None:
            rgp['header'][k] = v

    return rgp


def content_hash(instrument, drilled_at, drill, feed):
    """The identity of a measurement, as a hex md5: instrument, drill time (to
    the second) and the drill and feed profiles in integer hundredths, one line
    each. Unlike Trace.hash() it doesn't depend on the file format, the JSON
    layout or imlresi's conversions, so it doesn't change between versions.
    resi-db's traces.content_hash is the same (with its corrected serials)."""
    import hashlib

    def ints(v):
        return ",".join(str(int(round(float(x) * 100))) for x in (v if v is not None else []))
    text = "\n".join([str(instrument or ""),
                      drilled_at.strftime("%Y-%m-%dT%H:%M:%S") if drilled_at else "",
                      ints(drill), ints(feed)])
    return hashlib.md5(text.encode()).hexdigest()


class Trace():

    def __init__(self, json_string=None):
        if json_string is not None:
            json_data = json.loads(json_string)
            self.header = json_data['header']
            self.settings = {}
            self.drill = json_data['profile']['drill']
            self.feed = json_data['profile']['feed']
            self.raw = json_string
        else:
            self.header = {}
            self.settings = {}
            self.drill = []
            self.feed = []
            self.raw = None
        self._res = None  # placeholder for raw API results
        self._inp = None
        self.trace_filename = None


    def __str__(self):
        s = '*** HEADER ***\n'
        for k, v in self.header.items():
#            if (k == 'raw'):
#                continue
            s += '%s: %s\n' % (k, v)
        if self.settings is not None:
            s += '*** SETTINGS ***\n'
            for k, v in self.settings.items():
#                if (k[:3] == 'raw'):
#                    continue
                s += '%s: %s\n' % (k, v)
        s += '*** DRILL FORCE (TORQUE) ***\n'
        if len(self.drill) > 20:
            s += '%s ... %s\n' % (self.drill[:13], self.drill[-3:])
        else:
            s += '%s' % self.drill + "\n"
        s += '*** FEED FORCE ***\n'
        if self.feed is not None and len(self.feed) > 20:
            s += '%s ... %s\n' % (self.feed[:13], self.feed[-3:])
        else:
            s += '%s' % self.feed + "\n"

        return s

    def __repr__(self):
        return "%s(%r)" % (self.__class__, self.__dict__)

    def read(self, trace_filename, read_empty=False):
        """Read a trace from file.

        File Formats:

        - "bin" - a binary format for traces (*.rgp files) downloaded from
           instruments using firmware prior to 1.32
        - "json" - traces downloaded from instruments using firmware >1.32
        - "pdc" - format used by IML iPad app
        - "txt1" - txt format exported by PD-Tools v 1.22
        - "txt2" - txt format exported by PD-Tools v 1.67

        Args:
            trace_filename (str or Path): Path to the trace file.
            read_empty (bool, optional): If False (default), raises a ValueError
                when the trace contains no drill data. If True, permits reading empty traces.
        """
        self.trace_filename = trace_filename
        self.trace_format = identify_format(self.trace_filename)
        read = {
            'bin':  read_bin,
            'json': read_json,
            'pdc':  read_pdc,
            'txt1': read_txt1,
            'txt2': read_txt2,
            }[self.trace_format]
        res = read(self.trace_filename)
        self.raw = res['raw']
        self.header = res['header']
        self.settings = res['settings']
        self.drill = res['drill']
        self.feed = res['feed']

        # check that trace contains drill data
        if self.drill is None or len(self.drill) == 0:
            if not read_empty:
                logger.error(f'{trace_filename}: No drill data.')
                raise ValueError(f'{trace_filename}: No drill data.')
            else:
                logger.warning(f'{trace_filename}: No drill data.')

        # IML's .pdc files sometimes have a feed profile a sample or two longer or shorter than drill
        if self.feed is not None and len(self.feed) > 0 and self.drill is not None and len(self.feed) != len(self.drill):
            logger.warning(f'{trace_filename}: feed profile has {len(self.feed)} samples, drill {len(self.drill)}.')

        # check that trace is not (nearly) all zeros
        if self.drill is not None and len(self.drill) > 0 and np.mean(self.drill) < 1:
            logger.warning(f'{trace_filename}. Near zero drill force.')
            #raise ValueError('Near zero drill force')

    def hash(self):
        # use md5 (rather than sha256 for example) only because it creates
        # a 128-bit hash which neatly fits in a postgres uuid column
        import hashlib

        # json ignores whitespace. md5 does not. if you want semantic
        # hash, rather than one that depends on the
        # pretty-printed-ness, then the string being hashed needs to
        # be minified or made canonical in some other way

        # note that because of the way to_json() works, if the trace
        # was originally in "json" format this will use original data
        # (put through a load-dump cycle to make consistent) otherwise
        # it will use a converted representation
        return hashlib.md5(
            self.to_json().encode('utf-8')
        ).hexdigest()

    def content_hash(self):
        """A hash of the measurement itself (see content_hash()): the same
        for a trace whatever its file format, and across imlresi versions"""
        try:
            dt = self.get_drilltime()
        except (KeyError, ValueError, TypeError):
            dt = None
        return content_hash(self.get_instrument(), dt, self.drill, self.feed)

    def get_resiId(self):
        return self.header['description']

    def get_location(self):
        try:
            return self.header['location']
        except KeyError:
            return None

    def get_latlon(self):
        """Extract latitude, longitude and accuracy from .pdc style
        location stamp:

             "25.95124° S, 152.68906° E (± 5 m)"

        Currently assumes Southern hemisphere :)
        """
        import re
        try:
            lat, lon, dx = map(
                float,
                re.match(
                    r'^([\d\.]+)° S, ([\d\.]+)° E \(± ([\d\.]+) m\)',
                    self.get_location()
                ).groups()
            )
        except AttributeError:
            #print(loc)
            return None, None, None
        else:
            return -lat, lon, dx

    def get_drilltime(self):
        # The weird way this is done (each read function returns date
        # and time as strings) is a consequence of dev history. One
        # day it might be sane-ified
        from datetime import datetime
        return datetime.strptime(self.header['date'] + 'T' + self.header['time'], '%d.%m.%YT%H:%M:%S')

    def get_tilt(self):
        # binary and PD-Tools text traces record no tilt
        if not self.settings.get('tiltOn') or self.settings.get('tiltAngle') is None:
            return None
        return float(self.settings['tiltAngle'])
        # possibly tiltAngle is always reported as an int, but
        # it's really a continuous variableso make it a float

    def get_comment(self):
        return self.header['comment']

    def get_remark(self):
        return self.header['comment']

    def get_instrument(self):
        return self.header['toolserial']

    @staticmethod
    def _check_rpm_coef_used(inp, res):
        """Warn when the server didn't use the RPMCoef sent: ResiAPI before
        1.7.0 ignores it. Note (at INFO) when FQResi has no use for it."""
        sent = (inp.get('RPMCoef.a'), inp.get('RPMCoef.b'))
        ver = str(res.get('resiapi.ver') or '') if isinstance(res, dict) else ''
        m = re.match(r'(\d+)\.(\d+)\.(\d+)', ver)
        v2_rpm = (res.get('v2') or {}).get('RPMCoef') if isinstance(res, dict) else None
        if isinstance(v2_rpm, dict) and 'source' in v2_rpm:  # v2 says where it came from
            used = v2_rpm['source'] == 'request'
        elif m:
            used = tuple(int(x) for x in m.groups()) >= (1, 7, 0)
        else:  # no version: believe the reply's own account, if it gives one
            got = (res.get('RPMCoef.a'), res.get('RPMCoef.b')) if isinstance(res, dict) else (None, None)
            used = got == sent
        if not used:
            warnings.warn(f"the Resi API server (resiapi.ver {ver or 'unknown'}) ignores RPMCoef in a request and "
                          f"used the instrument's own, not {sent}: ResiAPI 1.7.0 or later uses it")
            return
        v = re.match(r'Version_(\d+)', str(inp.get('Version') or ''))
        unused = ((v and int(v.group(1)) >= 5) or inp.get('Standardised') is False
                  or str((inp.get('rgp') or {}).get('header', {}).get('toolserial', '')) == 'RinnTech')
        if unused:
            logger.info("RPMCoef sent, but FQResi uses it only before Version_5, with Standardised true "
                        "and an instrument other than RinnTech")

    def _instrument_or_none(self):
        try:
            return self.get_instrument()
        except (KeyError, TypeError):
            return None

    def get_feedspeed(self):
        return self.settings['feed_speed']

    def get_rpm(self):
        return self.settings['needle_speed']

    def get_measnumber(self):
        return self.header['measurement_number']

    def to_json(self):
        """Regenerate a json format trace.

        Ideally the output of this should be able to be read back into
        PD-Tools. Currently it cannot.
        """
        if self.trace_format in ("json", "pdc"):
            J = json.loads(self.raw)
        else:
            J = create_jdata(
                # This arg is a dict that maps output field to a
                # funtion that will pull the corresponding value from
                # the trace object. I can't remember why I'm doing
                # this such a weird way, but there's probably a
                # rooted-in-history reason.
                {
                    "snrMachine": lambda x: x['toolserial'],
                    "verFirmware": lambda x: x['firmware_version'],
                    # "memoryId": "????????????",
                    "snrElectronic": lambda x: x['SNRelectronic'],
                    "verElectronic": lambda x: x['hardwareVersion'],
                    "dateYear": lambda x: int(x['date'].split('.')[2]),
                    "dateMonth": lambda x: int(x['date'].split('.')[1]),
                    "dateDay": lambda x: int(x['date'].split('.')[0]),
                    "timeHour": lambda x: int(x['time'].split(':')[0]),
                    "timeMinute": lambda x: int(x['time'].split(':')[1]),
                    "timeSecond": lambda x: int(x['time'].split(':')[2]),
                    "number": lambda x: x['measurement_number'],
                    "idNumber": lambda x: x['description'],
                    # "remark": "",  # user specified comment string
                    # IML's JSON has these in cm; Trace keeps mm
                    "deviceLength": lambda x: round(x['max_drill_depth']/10, 4),
                    "depthMode": lambda x: x['depth_mode'],
                    "depthMsmt": lambda x: round(x['drill_depth']/10, 4),
                    "ampMaxFeed": lambda x: x['max_feed_amplitude'],
                    "ampMaxDrill": lambda x: x['max_drill_amplitude'],
                    #"abortState": lambda x: x['abort_reason'],
                    "feedOn": lambda x: x['feedOn'],
                    "ncOn": lambda x: x['ncOn'],
                    "ncState": lambda x: x['ncState'],
                    "tiltOn": lambda x: x['tiltOn'],
                    "tiltRelOn": lambda x: x['tiltRelOn'],
                    "tiltRelAngle": lambda x: x['tiltRelAngle'],
                    "tiltAngle": lambda x: x['tiltAngle'],
                    #"diameter": lambda x: x['diameter_cm'],  ### WRONG
                    "offsetDrill": lambda x: x['drill_motor_offset'],
                    "offsetFeed": lambda x: x['feed_motor_offset'],
                    "resolutionAmp": lambda x: x['drill_resolution'],
                    "speedFeed": lambda x: x['feed_speed'],
                    "speedDrill": lambda x: x['needle_speed'],
                    #"resolutionFeed": lambda x: x['samples_per_mm'],
                    "resolutionFeed": lambda x: x['feed_resolution'],
                    "depthPresel": lambda x: x['preselected_depth'],
                },
                {
                    **self.header,
                    **self.settings
                },
                {
                    'drill': self.drill,
                    'feed': self.feed
                }
            )

        return json.dumps(J)  # this is a str *NOT* bytes

    def to_dict(self):
        return json.loads(self.to_json())

    def plot(self, axs=None):
        if axs is None:
            from matplotlib import pyplot as plt
            fig, axs = plt.subplots(1, 2, figsize=(20,2))
        axs[0].plot(self.drill);
        axs[1].plot(self.feed)

        return axs

    def process_using_resiapi(self, api_uri, ctrlset=None, annotation=None, timeout=30.0, verify=None, auth=None,
                              feed_tolerance=2, calibration=None, api="v1"):
        """Send the trace to the Resi API server at api_uri, keep its reply
        and return it (a dict).

        A feed profile up to feed_tolerance samples longer or shorter than
        drill is sent trimmed, or padded with its last value, at the far end to
        drill's length, with a warning: IML's .pdc files sometimes differ by 1
        or 2 samples. The trace itself is unchanged. A bigger difference
        raises ResiAPIError; feed_tolerance=None sends any length matched to
        drill, 0 refuses any difference.

        auth is the server's login, if it wants one: a (name, key) pair, or
        any requests authentication object. It is only sent to an https://
        api_uri: ResiAPIError otherwise, as anyone on the way could read it.

        calibration gives per-instrument rSlope/rIntcpt/Resource/RPMCoef (see
        imlresi.calibration); the trace's instrument's are sent with the
        request, where ResiAPI uses them in place of its own lookup. They
        replace the default ctrlset's Resource; a ctrlset passed in that
        disagrees with them raises ValueError. ResiAPI refuses a Resource it
        doesn't know, which comes back as ResiAPIError.

        An RPMCoef sent (by calibration or in ctrlset) is used from ResiAPI
        1.7.0 on; an older server uses the instrument's own, and a warning
        says so. FQResi only uses it before Version_5, with Standardised
        true and an instrument other than RinnTech.

        api="v2" uses ResiAPI's v2 API (/v2/predict) instead of /predict:
        api_uri is then the server's base URL (its /v2/predict or /predict
        will do too). The ctrlset goes in the request's sData under the
        names the server's FQResi has (asked once per server, at
        /v2/controls; TreeClass and MOEmodel are one control); fixCoef is
        dropped, and any other control it doesn't have raises ValueError.
        v2 supplies no values of its own: FQResi 4 and 5.7 fail without a
        WebSite, which /predict sets to 'HQP', so send one in the ctrlset.
        The reply is flattened to /predict's layout, with the parts only v2
        has (sources, provenance, RPMCoef's source, FQResi's warnings, ...)
        under reply['v2'].

        rVar_sw=True fails on FQResi's HQP_2021_FROZEN branch (lin1:8080)
        for TreeClass/MOEmodel Density and SYP, an FQResi bug ("NA/NaN
        argument", a 422 on v2); FQResi's Version_4 branch and main are
        fine. /predict never sends it for those.
        """
        import certifi
        import requests

        if verify is None:
            verify = certifi.where()
        if auth is not None and not str(api_uri).startswith("https://"):
            raise ResiAPIError(f"Not sending a login to {api_uri}: it isn't https, so anyone on the way could read it.")
        if api not in ("v1", "v2"):
            raise ValueError(f"api must be 'v1' or 'v2', not {api!r}")

        def push_through_api(inp, uri):
            """
            inp is a dict containing trace, ctrl and annotation data

            Returns a dict holding the processed data
            """
            try:
                res = requests.post(
                    uri,
                    json=inp,
                    auth=auth,
                    verify=verify,
                    timeout=timeout,
                )
            except requests.exceptions.Timeout as err:
                raise ResiAPIError(f"API request to {uri} timed out after {timeout}s.") from err
            except requests.exceptions.ConnectionError as err:
                raise ResiAPIError(f"Failed to connect to API server at {uri}. Server may be down.") from err
            except requests.exceptions.RequestException as err:
                raise ResiAPIError(f"Network error calling API {uri}: {err}") from err

            if res.status_code != 200:
                try:
                    body = res.json()
                    err_detail = (resiapi_v2.error_detail(res.status_code, body) if api == "v2" else None) \
                        or body.get("detail", res.text[:300])
                except Exception:
                    err_detail = res.text[:300] if res.text else "No response body"

                logger.error(f"API returned HTTP {res.status_code}: {err_detail}")
                
                if res.status_code in (401, 403):
                    raise ResiAPIError(f"API Authentication/Permission Error ({res.status_code}): {err_detail}", status_code=res.status_code, response_text=res.text)
                elif res.status_code >= 500:
                    raise ResiAPIError(f"API Server Error ({res.status_code}): Contact jh@aliente.ch. Detail: {err_detail}", status_code=res.status_code, response_text=res.text)
                else:
                    raise ResiAPIError(f"API Request Failed ({res.status_code}): {err_detail}", status_code=res.status_code, response_text=res.text)

            try:
                return res.json()
            except ValueError as err:
                raise ResiAPIError("API returned HTTP 200 but response body was not valid JSON.") from err

        # validate that trace contains profile data before sending to API
        fname = Path(self.trace_filename).name if self.trace_filename else "unnamed trace"
        if self.drill is None or len(self.drill) == 0:
            raise ResiAPIError(f"Cannot process trace '{fname}' via API: trace contains no drill data points (0 length profile).")

        def check_feed_length(nd, nf):
            if nf and nf != nd and feed_tolerance is not None and abs(nf - nd) > feed_tolerance:
                raise ResiAPIError(f"Cannot process trace '{fname}' via API: feed data length ({nf}) does not match drill data length ({nd}) "
                                   f"(more than feed_tolerance={feed_tolerance} samples apart).")

        # before to_dict(), which a Trace that wasn't read from a file fails in.
        # .pdc and IML json send the file's own profile, checked below
        if self.__dict__.get('trace_format') not in ('json', 'pdc'):
            check_feed_length(len(self.drill), 0 if self.feed is None else len(self.feed))

        # augment trace with control parameters
        own_ctrlset = ctrlset is not None
        if ctrlset is None:
            ctrlset = {
                "RingMethod": "Annual",
                "Resource": "RadiataPine",
                "fixCoef": True,
                "Standardised": True,
                "BaselineMethod": "Linear",
                # MOEmodel is FQResi's name for TreeClass since 2024; the frozen 2021 API knows only TreeClass,
                # ResiAPI 1.1+ either (both, if they agree)
                "TreeClass": "Density",
                "MOEmodel": "Density",
            }
        # send only the file name: the local path is nobody else's business
        # (and a Path object isn't JSON serialisable)
        cal = calibration_for(calibration, self._instrument_or_none(), self)
        if cal:
            fields = as_request_fields(cal)
            clash = sorted(k for k, v in fields.items() if own_ctrlset and k in ctrlset and ctrlset[k] != v)
            if clash:
                raise ValueError(f"ctrlset and calibration disagree on {clash} for instrument "
                                 f"'{self._instrument_or_none()}'")
            ctrlset = ctrlset | fields
        if (ctrlset.get('RPMCoef.a') is None) != (ctrlset.get('RPMCoef.b') is None):
            raise ValueError("RPMCoef.a and RPMCoef.b go together: send both or neither")
        inp = ctrlset | {'rgp': self.to_dict(), 'trace_filename': Path(self.trace_filename).name if self.trace_filename else None}
        # the profile sent (for .pdc and IML json, the file's own)
        profile = inp['rgp']['profile']
        nd, nf = len(profile.get('drill') or []), len(profile.get('feed') or [])
        check_feed_length(nd, nf)
        if nf and nf != nd:
            feed = profile['feed']
            profile['feed'] = feed[:nd] + [feed[-1]] * (nd - nf)
            logger.warning(f"{fname}: feed profile has {nf} samples to drill's {nd}: sent "
                           + ("trimmed" if nf > nd else "padded with its last value") + " to match.")

        # check that trace_format is specified
        if "trace_format" not in inp:
            inp["trace_format"] = "RGP" if ("dateYear" in inp['rgp']['header']) else "PDC"

        # maybe combine with annotation data
        if annotation is not None:
            inp = inp | {'feature.locations': annotation}

        # push trace through Resi API
        if api == "v2":
            base = resiapi_v2.v2_base(api_uri)

            def get(url):
                try:
                    r = requests.get(url, auth=auth, verify=verify, timeout=timeout)
                except requests.exceptions.RequestException as err:
                    raise ResiAPIError(f"Failed to ask {url} for its controls: {err}") from err
                if r.status_code != 200:
                    raise ResiAPIError(f"{url} returned HTTP {r.status_code}: {r.text[:300]}",
                                       status_code=r.status_code, response_text=r.text)
                return r.json()

            v1_inp = inp
            inp = resiapi_v2.to_v2(v1_inp, resiapi_v2.controls(base, get))
            self._res = resiapi_v2.flatten(push_through_api(inp, base + "/v2/predict"))
            self._inp = inp
            if v1_inp.get('RPMCoef.a') is not None:
                self._check_rpm_coef_used(v1_inp, self._res)
            return self._res

        self._res = push_through_api(inp, api_uri)  # keep the response
        self._inp = inp  # keep this for things that need it
        if inp.get('RPMCoef.a') is not None:
            self._check_rpm_coef_used(inp, self._res)

        return self._res  # return the response directly

    def get_result(self, key):
        if self._res is None:
            logger.warning(f"Processing required before {key} is available")
            return None
        else:
            return self._res[key]

    def __getattr__(self, name):
        # Only called for attributes that don't exist. Private and dunder
        # names must fail normally, or copy/pickle (which probe for
        # __setstate__ etc. before __init__ has run) recurse forever.
        if name.startswith("_"):
            raise AttributeError(f"'{self.__class__.__name__}' object has no attribute '{name}'")

        # --- Support trace.get_ubdia() ---
        if name.startswith("get_"):
            key_name = name[4:]
            if self._res is None:
                # not processed yet: any result could exist later
                return lambda: self.get_result(key_name.upper())
            for actual_key in self._res.keys():
                if actual_key.lower() == key_name.lower():
                    return lambda: self.get_result(actual_key)
            raise AttributeError(f"'{self.__class__.__name__}' object has no attribute '{name}' "
                                 f"and the API result has no '{key_name}'")

        # --- Support trace.ubdia ---
        if self._res is not None:
            for actual_key in self._res.keys():
                if actual_key.lower() == name.lower():
                    return self.get_result(actual_key)
        # Fallback to standard Python behavior
        raise AttributeError(f"'{self.__class__.__name__}' object has no attribute '{name}'")

    @property
    def x(self):
        # FIXME resolution shouldn't be hardcoded
        return np.arange(0, len(self.drill))/10.

    def get_tracetype(self):
        return self.get_result('TraceType')

    def get_dob(self):
        try:
            return self.get_result('DOB')
        except KeyError:
            try:
                return self.get_result('DBHOB')
            except KeyError:
                raise KeyError("Neither DOB or DBHOB are available")

    def get_cambial_boundaries(self):
        if self._res is None:
            logger.warning("Processing required before cambial boundaries are available")
            return None
        return namedtuple('CambialBoundaries', ['entry', 'exit'])(
            self.get_result('BarkThickness'),
            None if self.get_tracetype() == 'P-B' else self.get_result('BarkThickness') + self.get_result('UBDIA')
        )

    def get_pith(self):
        return self.get_result('EntryRadius')

    def get_bark_thickness(self):
        if self._res is None:
            logger.warning("Processing required before bark thickness is available")
            return None
        entry = self.get_result('BarkThickness')
        if self.get_tracetype() == 'P-B':
            exit_ = None
        elif self._res.get('ExitBarkThickness') is not None:
            exit_ = self._res['ExitBarkThickness']
        else:
            # as FQResi computes it: DOB spans entry bark + UBDIA + exit bark
            exit_ = max(0, round(self.get_dob() - (entry + self.get_result('UBDIA')), 1))
        return namedtuple('BarkThickness', ['entry', 'exit'])(entry, exit_)

    def get_wood_only(self):
        # fit a line to the trace
        xc = self.get_cambial_boundaries()
        if xc is None:
            return None
        if xc.exit is None: # P-B
            xp = self.get_pith()
            ii = np.where(np.logical_and(self.x >= xc.entry, self.x <= xp))[0]
        else:
            ii = np.where(np.logical_and(self.x > xc.entry, self.x < xc.exit))[0]

        drill = np.asarray(self.drill)
        feed = np.asarray(self.feed) if self.feed is not None else np.array([])

        return namedtuple('Wood', ['r', 'drill', 'feed'])(
            self.x[ii] - self.get_pith(), 
            drill[ii],
            feed[ii],
        )

    def check_lopsidedness(self, ddrill_dx_max=None):
        """
        Do the entry and exit sides have appreciably different traces?

        TODO: the baseline is unaccounted for. When testing we probably need to compare
        against different +ve and -ve thresholds
        """
        if self.get_tracetype() == 'P-B':
            logger.warning("Lopsidedness check only makes sense for B-B traces")

        wood = self.get_wood_only()

        slope, _ = np.polyfit(wood.r, wood.drill, 1)

        if ddrill_dx_max is None:
            return slope
        else:
            return abs(slope) > ddrill_dx_max


if __name__ == "__main__":

    import sys
    tr = Trace()
    tr.read(sys.argv[1])
    print(tr.to_json())
