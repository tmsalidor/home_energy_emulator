"""Wi-SUN ドングル複数本 (ドングル 1 本 = スマートメーター 1 台) のテスト (実機なし)

実行: PYTHONPATH=. python -m unittest tests/test_multi_wisun_dongle.py -v
"""
import asyncio
import struct
import unittest
from unittest import mock

from src.config.settings import settings, BRouteCredential
from src.core import wisun
from src.core.echonet import EchonetController, EchonetFrame, ESV_GET, ESV_GET_RES
from src.core.engine import engine
from src.core.wisun_dongle import find_extra_device_paths, WISUN_DONGLE_MAX
from src.services.echonet_service import setup_wisun_controller

# 2 本目のドングルが受けた 028801 宛ての Get (E7)
ERXUDP_GET_E7 = ("ERXUDP FE80:0000:0000:0000:021D:1290:1234:5678 FE80:0000:0000:0000:021D:1290:0003:C890 "
                 "0E1A 0E1A 001D129012345678 1 000E 1081000105FF010288016201E700")


def get(ctrl, deoj, epcs):
    f = EchonetFrame()
    f.tid = 1
    f.seoj = (0x05, 0xFF, 0x01)
    f.deoj = deoj
    f.esv = ESV_GET
    f.props = [(e, b"") for e in epcs]
    return EchonetFrame(ctrl.handle_packet(f.to_bytes(), ("fe80::1", 3610)))


class FakeSerial:
    """書かれたコマンドに返答する偽のシリアル。dongle=False なら何も返さない"""

    def __init__(self, path, baudrate=115200, tag="", dongle=True):
        self.device_path = path
        self.tag = tag
        self.dongle = dongle
        self.written = []
        self.writer = True
        self.closed = False
        self.manager = None

    async def connect(self):
        pass

    async def read_line_forever(self, callback):
        pass

    def close(self):
        self.closed = True

    async def write_line(self, line):
        self.written.append(line)
        if not self.dongle:
            return
        replies = {"SKRESET": [], "SKVER": ["EVER 1.2.10", "OK"]}.get(line.split()[0], ["OK"])
        for reply in replies:
            asyncio.get_running_loop().call_soon(self.manager._handle_serial_line, reply)

    async def write_bytes(self, data):
        self.written.append(data)


class TestFindExtraPaths(unittest.TestCase):
    def test_excludes_primary_and_duplicates(self):
        cands = ["/dev/serial/by-id/usb-A", "/dev/serial/by-id/usb-B", "/dev/ttyUSB0", "/dev/ttyUSB1", "/dev/ttyACM0"]
        real = {"/dev/serial/by-id/usb-A": "/dev/ttyUSB0", "/dev/serial/by-id/usb-B": "/dev/ttyUSB1"}
        with mock.patch("src.core.wisun_dongle.find_serial_candidates", return_value=cands), \
             mock.patch("os.path.realpath", side_effect=lambda p: real.get(p, p)):
            self.assertEqual(find_extra_device_paths("/dev/ttyUSB0", 3), ["/dev/serial/by-id/usb-B", "/dev/ttyACM0"])
            self.assertEqual(find_extra_device_paths("/dev/ttyUSB0", 1), ["/dev/serial/by-id/usb-B"])
            self.assertEqual(find_extra_device_paths("/dev/ttyUSB0", 0), [])

    def test_max(self):
        self.assertEqual(WISUN_DONGLE_MAX, 4)


class TestCredential(unittest.TestCase):
    def test_fallback_to_first(self):
        comm = settings.communication
        with mock.patch.object(comm, "b_route_id", "A" * 32), mock.patch.object(comm, "b_route_password", "PWD000000001"), \
             mock.patch.object(comm, "b_route_extra", [BRouteCredential(id="B" * 32, password="PWD000000002"),
                                                       BRouteCredential(id="", password="PWD000000003")]):
            self.assertEqual(wisun.WiSunManager(0).b_route_credential, ("A" * 32, "PWD000000001"))
            self.assertEqual(wisun.WiSunManager(1).b_route_credential, ("B" * 32, "PWD000000002"))
            # 空の ID は 1 本目と同じ、パスワードだけ別
            self.assertEqual(wisun.WiSunManager(2).b_route_credential, ("A" * 32, "PWD000000003"))
            # 設定の無い 4 本目は 1 本目と同じ
            self.assertEqual(wisun.WiSunManager(3).b_route_credential, ("A" * 32, "PWD000000001"))


class TestNodePerDongle(unittest.TestCase):
    def setUp(self):
        self.p = [mock.patch.object(settings.echonet, "node_profile_id", "FE00000000000000000000000000000000"),
                  mock.patch.object(settings.echonet, "smart_meter_id", "FE00000000000000000000000000000100")]
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in self.p:
            p.stop()

    def test_each_dongle_is_own_node(self):
        engine.smart_meter.instant_current_power = 1234.0
        ctrls = []
        for i in range(3):
            c = EchonetController()
            setup_wisun_controller(c, i)
            ctrls.append(c)
        for i, c in enumerate(ctrls):
            self.assertEqual(sorted(c._objects), [(0x02, 0x88, 0x01), (0x0E, 0xF0, 0x01)])
            np = get(c, (0x0E, 0xF0, 0x01), [0xD6, 0x83])
            self.assertEqual(np.esv, ESV_GET_RES)
            props = dict(np.props)
            self.assertEqual(props[0xD6].hex(), "01028801", "どのノードもメーターは 028801 の 1 つ")
            self.assertEqual(props[0x83].hex().upper(), f"FE000000000000000000000000000000{i:02X}")
            sm = dict(get(c, (0x02, 0x88, 0x01), [0xE7, 0x83]).props)
            self.assertEqual(sm[0x83].hex().upper(), f"FE000000000000000000000000000001{i:02X}")
            self.assertEqual(struct.unpack(">i", sm[0xE7])[0], 1234, "計測値はどれも同じ")


class TestManagerRouting(unittest.TestCase):
    def test_reply_uses_own_controller(self):
        async def main():
            own = mock.Mock(spec=EchonetController)
            own.handle_packet.return_value = b"\x10\x81"
            m = wisun.WiSunManager(index=1, device_path="/dev/ttyUSB1", controller=own)
            m.serial = FakeSerial("/dev/ttyUSB1")
            with mock.patch.object(wisun.wisun_echonet_ctrl, "handle_packet") as first:
                m._handle_serial_line(ERXUDP_GET_E7)
                await asyncio.sleep(0.01)
                first.assert_not_called()
            own.handle_packet.assert_called_once()
            return m

        m = asyncio.run(main())
        self.assertEqual(len([c for c in m.serial.written if isinstance(c, bytes)]), 1)


def run_start_all(paths_found, use_all=True, non_dongles=()):
    """start_wisun_dongles を偽のシリアルで動かし、(managers, 各 FakeSerial) を返す"""
    serials = {}

    def make_serial(path, baudrate=115200, tag=""):
        s = FakeSerial(path, baudrate, tag, dongle=path not in non_dongles)
        serials[path] = s
        return s

    orig_start = wisun.WiSunManager.start

    async def start(self):
        # serial を作る前に manager を結びつけたいので SerialInterface の差し替えで渡す
        with mock.patch.object(wisun, "SerialInterface",
                               side_effect=lambda p, tag="": _bind(make_serial(p, tag=tag), self)):
            await orig_start(self)

    def _bind(s, m):
        s.manager = m
        return s

    async def main():
        with mock.patch.object(wisun, "resolve_device_path", return_value=("/dev/ttyUSB0", None)), \
             mock.patch.object(wisun, "find_extra_device_paths", return_value=paths_found), \
             mock.patch.object(settings.communication, "wi_sun_use_all_dongles", use_all), \
             mock.patch.object(settings.communication, "b_route_extra",
                               [BRouteCredential(id="B" * 32, password="PWD000000002")]), \
             mock.patch.object(wisun.WiSunManager, "start", start), \
             mock.patch("src.core.wisun.asyncio.sleep", new=mock.AsyncMock()):
            setup = mock.Mock()
            await wisun.start_wisun_dongles(setup)
            return list(wisun.wisun_managers), setup

    managers, setup = asyncio.run(main())
    return managers, setup, serials


class TestStartAll(unittest.TestCase):
    def tearDown(self):
        del wisun.wisun_managers[1:]

    def test_starts_every_dongle(self):
        managers, setup, serials = run_start_all(["/dev/ttyUSB1", "/dev/ttyUSB2"])
        self.assertEqual([m.device_path for m in managers], ["/dev/ttyUSB0", "/dev/ttyUSB1", "/dev/ttyUSB2"])
        self.assertIs(managers[0], wisun.wisun_manager)
        self.assertIs(managers[0].controller, wisun.wisun_echonet_ctrl)
        self.assertEqual([c.args[1] for c in setup.call_args_list], [1, 2], "2 本目以降のノードを登録")
        self.assertEqual(len({id(m.controller) for m in managers}), 3, "ドングルごとに別のコントローラー")
        self.assertTrue(all(m.is_running for m in managers))
        self.assertIn("SKSETRBID " + "B" * 32, serials["/dev/ttyUSB1"].written)
        self.assertIn("SKSETPWD C PWD000000002", serials["/dev/ttyUSB1"].written)
        self.assertEqual(serials["/dev/ttyUSB2"].written[-1], "SKSTART")
        self.assertTrue(serials["/dev/ttyUSB1"].tag.startswith("[Wi-SUN#2]"))

    def test_use_all_off(self):
        managers, setup, _ = run_start_all(["/dev/ttyUSB1"], use_all=False)
        self.assertEqual([m.device_path for m in managers], ["/dev/ttyUSB0"])
        setup.assert_not_called()

    def test_non_dongle_port_is_released_without_reset(self):
        managers, _, serials = run_start_all(["/dev/ttyACM0"], non_dongles=("/dev/ttyACM0",))
        other = serials["/dev/ttyACM0"]
        self.assertFalse(managers[1].is_running)
        self.assertTrue(other.closed)
        self.assertEqual(set(other.written), {"SKVER"}, "SKRESET などは送らない")
        self.assertTrue(managers[0].is_running)


if __name__ == "__main__":
    unittest.main()
