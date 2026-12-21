# This is a generated file! Please edit source .ksy file and use kaitai-struct-compiler to rebuild
# type: ignore

import kaitaistruct
from kaitaistruct import KaitaiStruct, KaitaiStream, BytesIO


if getattr(kaitaistruct, 'API_VERSION', (0, 9)) < (0, 11):
    raise Exception("Incompatible Kaitai Struct Python API: 0.11 or later is required, but you have %s" % (kaitaistruct.__version__))

class ImlRgpBin(KaitaiStruct):
    """The binary .rgp format written by IML-RESI PowerDrill (PD series)
    instruments with firmware up to 1.32; later firmware writes JSON. IML hasn't
    published it: this was worked out from files, and from the JSON format,
    which has the same settings in much the same order.
    
    Fields marked "Inferred" were checked against 6,436 different field traces
    (firmware 1.29 to 1.32), not against anything from IML.
    """
    def __init__(self, _io, _parent=None, _root=None):
        super(ImlRgpBin, self).__init__(_io)
        self._parent = _parent
        self._root = _root or self
        self._read()

    def _read(self):
        self.magic = self._io.read_bytes(19)
        if not self.magic == b"\x12\x49\x4D\x4C\x2D\x52\x45\x53\x49\x20\x50\x44\x2D\x53\x45\x52\x49\x45\x53":
            raise kaitaistruct.ValidationNotEqualError(b"\x12\x49\x4D\x4C\x2D\x52\x45\x53\x49\x20\x50\x44\x2D\x53\x45\x52\x49\x45\x53", self.magic, self._io, u"/seq/0")
        self.unknown1 = ImlRgpBin.Pbytes(self._io, self, self._root)
        self.serial = ImlRgpBin.Pstr(self._io, self, self._root)
        self.firmware_version = ImlRgpBin.Pstr(self._io, self, self._root)
        self.electronic_serials = ImlRgpBin.Pstr(self._io, self, self._root)
        self.hardware_versions = ImlRgpBin.Pstr(self._io, self, self._root)
        self.date = ImlRgpBin.Pstr(self._io, self, self._root)
        self.time = ImlRgpBin.Pstr(self._io, self, self._root)
        self.measurement_number = self._io.read_u4le()
        self.id_number = ImlRgpBin.Pstr(self._io, self, self._root)
        self._raw_settings = self._io.read_bytes(81)
        _io__raw_settings = KaitaiStream(BytesIO(self._raw_settings))
        self.settings = ImlRgpBin.Settings(_io__raw_settings, self, self._root)
        self.direction = ImlRgpBin.Pstr(self._io, self, self._root)
        self.species = ImlRgpBin.Pstr(self._io, self, self._root)
        self.location = ImlRgpBin.Pstr(self._io, self, self._root)
        self.name = ImlRgpBin.Pstr(self._io, self, self._root)
        self.unknown2 = self._io.read_bytes(108)
        self.assessments = []
        for i in range(6):
            self.assessments.append(ImlRgpBin.Assessment(self._io, self, self._root))

        self.comments = []
        for i in range(6):
            self.comments.append(ImlRgpBin.Pstr(self._io, self, self._root))

        self.drill = []
        for i in range(self.settings.num_samples):
            self.drill.append(self._io.read_u2le())

        if self.settings.feed_on == 1:
            pass
            self.feed = []
            for i in range(self.settings.num_samples):
                self.feed.append(self._io.read_u2le())


        self.trailing = self._io.read_bytes_full()


    def _fetch_instances(self):
        pass
        self.unknown1._fetch_instances()
        self.serial._fetch_instances()
        self.firmware_version._fetch_instances()
        self.electronic_serials._fetch_instances()
        self.hardware_versions._fetch_instances()
        self.date._fetch_instances()
        self.time._fetch_instances()
        self.id_number._fetch_instances()
        self.settings._fetch_instances()
        self.direction._fetch_instances()
        self.species._fetch_instances()
        self.location._fetch_instances()
        self.name._fetch_instances()
        for i in range(len(self.assessments)):
            pass
            self.assessments[i]._fetch_instances()

        for i in range(len(self.comments)):
            pass
            self.comments[i]._fetch_instances()

        for i in range(len(self.drill)):
            pass

        if self.settings.feed_on == 1:
            pass
            for i in range(len(self.feed)):
                pass



    class Assessment(KaitaiStruct):
        def __init__(self, _io, _parent=None, _root=None):
            super(ImlRgpBin.Assessment, self).__init__(_io)
            self._parent = _parent
            self._root = _root
            self._read()

        def _read(self):
            self.start = self._io.read_f4le()
            self.stop = self._io.read_f4le()
            self.text = ImlRgpBin.Pstr(self._io, self, self._root)


        def _fetch_instances(self):
            pass
            self.text._fetch_instances()


    class Pbytes(KaitaiStruct):
        def __init__(self, _io, _parent=None, _root=None):
            super(ImlRgpBin.Pbytes, self).__init__(_io)
            self._parent = _parent
            self._root = _root
            self._read()

        def _read(self):
            self.len_value = self._io.read_u1()
            self.value = self._io.read_bytes(self.len_value)


        def _fetch_instances(self):
            pass


    class Pstr(KaitaiStruct):
        """String with a one-byte length in front."""
        def __init__(self, _io, _parent=None, _root=None):
            super(ImlRgpBin.Pstr, self).__init__(_io)
            self._parent = _parent
            self._root = _root
            self._read()

        def _read(self):
            self.len_value = self._io.read_u1()
            self.value = (self._io.read_bytes(self.len_value)).decode(u"UTF-8")


        def _fetch_instances(self):
            pass


    class Settings(KaitaiStruct):
        def __init__(self, _io, _parent=None, _root=None):
            super(ImlRgpBin.Settings, self).__init__(_io)
            self._parent = _parent
            self._root = _root
            self._read()

        def _read(self):
            self.device_length_raw = self._io.read_u4le()
            self.depth_mode = self._io.read_u1()
            self.preselected_depth = self._io.read_u4le()
            self.drill_depth_raw = self._io.read_u4le()
            self.feed_speed_raw = self._io.read_u4le()
            self.resolution_amp = self._io.read_u4le()
            self.resolution_feed = self._io.read_u4le()
            self.feed_on = self._io.read_u4le()
            if not  ((self.feed_on == 0) or (self.feed_on == 1)) :
                raise kaitaistruct.ValidationNotAnyOfError(self.feed_on, self._io, u"/types/settings/seq/7")
            self.offset_drill = self._io.read_u4le()
            self.offset_feed = self._io.read_u4le()
            self.nc_on = self._io.read_u4le()
            self.nc_state = self._io.read_u1()
            self.tilt_on = self._io.read_u1()
            self.unknown3 = self._io.read_bytes(5)
            self.angles = []
            for i in range(3):
                self.angles.append(self._io.read_f4le())

            self.needle_speed = self._io.read_u4le()
            self.max_feed_raw = self._io.read_u4le()
            self.max_drill_raw = self._io.read_u4le()
            self.abort_state = self._io.read_u1()
            self.diameter = self._io.read_f4le()
            self.level = self._io.read_f4le()


        def _fetch_instances(self):
            pass
            for i in range(len(self.angles)):
                pass


        @property
        def num_samples(self):
            """Length of the drill profile, and of the feed one if there is one."""
            if hasattr(self, '_m_num_samples'):
                return self._m_num_samples

            self._m_num_samples = (self.drill_depth_raw * self.resolution_feed) // 10
            return getattr(self, '_m_num_samples', None)



