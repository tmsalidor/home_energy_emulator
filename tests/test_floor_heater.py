"""床暖房 (0x027B) の動作確認テスト

- 型 (rinnai / no_d1 / celsius) ごとのプロパティマップと、Nature が検出に使う必須プロパティ
- Set → Get、上限への丸め、範囲外の SNA
- 消費電力の計算と分電盤 CH4 への反映
- ノードプロファイルのインスタンスリストと、ECHONET Lite フレームでの Get / SetC
"""
import sys
import struct
sys.path.insert(0, 'src')

from src.config.settings import settings
from src.core.engine import engine
from src.core.adapters import FloorHeaterAreaAdapter, DistributionBoardAdapter, NodeProfileAdapter
from src.core.echonet import EchonetController, EchonetFrame, ESV_GET, ESV_SET_C, ESV_GET_RES, ESV_SET_RES, ESV_SETC_SNA

passed = 0
failed = 0


def check(label, actual, expected):
    global passed, failed
    ok = actual == expected
    status = "[OK]" if ok else "[NG]"
    print(f"  {status} {label}: {actual}" + (f" (expected {expected})" if not ok else ""))
    if ok:
        passed += 1
    else:
        failed += 1


def decode_map(data):
    """プロパティマップ (記述形式 1 / 2) を EPC の一覧に直す"""
    count = data[0]
    if count < 16:
        return count, sorted(data[1:1 + count])
    # 記述形式 2: n バイト目の bit b が EPC 0x80 + 0x10 * b + n
    epcs = [0x80 + 0x10 * b + n for n, byte in enumerate(data[1:17]) for b in range(8) if byte & (1 << b)]
    return count, sorted(epcs)


engine.use_scenario = False
settings.echonet.wifi_devices = ['floor_heater', 'distribution_board']
settings.echonet.floor_heater_areas = 2
settings.echonet.floor_heater_max_level = 9
settings.echonet.floor_heater_area_power_w = 400.0
engine.floor_heater.resize(engine.floor_heater_area_count())
fh = engine.floor_heater
area1, area2 = fh.areas
a1 = FloorHeaterAreaAdapter(area1)
a2 = FloorHeaterAreaAdapter(area2)

print("=== 床暖房 (0x027B) テスト ===\n")

print("--- 型ごとのプロパティマップ ---")
expected_maps = {
    "rinnai": ({0x80, 0xD1, 0xE1, 0xE2}, [0x80, 0xE1]),
    "no_d1": ({0x80, 0xE1, 0xE2}, [0x80, 0xE1]),
    "celsius": ({0x80, 0xE0, 0xE2}, [0x80, 0xE0]),
}
for variant, (get_must, set_epcs) in expected_maps.items():
    settings.echonet.floor_heater_variant = variant
    count, get_epcs = decode_map(a1.get_property(0x9F))
    _, set_map = decode_map(a1.get_property(0x9E))
    check(f"[{variant}] Get マップに型のプロパティがある", get_must <= set(get_epcs), True)
    check(f"[{variant}] Get マップの件数が合う", count, len(get_epcs))
    check(f"[{variant}] Set マップ", set_map, set_epcs)
    # Nature の検出条件: Get と Set に 0x80、さらに E0 か E1
    check(f"[{variant}] 検出条件を満たす (Get)",
          0x80 in get_epcs and (0xE0 in get_epcs or 0xE1 in get_epcs), True)
    check(f"[{variant}] 検出条件を満たす (Set)",
          0x80 in set_map and (0xE0 in set_map or 0xE1 in set_map), True)
    other = {0xD1, 0xE0, 0xE1} - get_must
    check(f"[{variant}] 型に無いプロパティは SNA", [a1.get_property(e) for e in sorted(other)], [None] * len(other))

print("\n--- rinnai: D1 はリンナイ形式、E1 の Set / Get ---")
settings.echonet.floor_heater_variant = "rinnai"
check("D1 = 0x39 (レベル 9)", a1.get_property(0xD1), b'\x39')
check("E1 に 0x33 (レベル 3) を Set", a1.set_property(0xE1, b'\x33'), True)
check("E1 の Get は 0x33", a1.get_property(0xE1), b'\x33')
check("上限を超える 0x3C (12) は 9 に丸める", (a1.set_property(0xE1, b'\x3C'), a1.get_property(0xE1)), (True, b'\x39'))
check("0x30 (レベル 0) は SNA", a1.set_property(0xE1, b'\x30'), False)
check("0x40 は SNA", a1.set_property(0xE1, b'\x40'), False)
check("自動 0x41 は受ける", (a1.set_property(0xE1, b'\x41'), a1.get_property(0xE1)), (True, b'\x41'))
check("Set できない E2 は SNA", a1.set_property(0xE2, b'\x14'), False)
check("E2 は室温 20 °C", a1.get_property(0xE2), b'\x14')
area1.room_temperature = -5
check("E2 は signed (-5 °C)", a1.get_property(0xE2), struct.pack(">b", -5))
area1.room_temperature = 20

print("\n--- no_d1: 上限に丸める (コロナの 10 → 9) ---")
settings.echonet.floor_heater_variant = "no_d1"
check("D1 に応答しない", a1.get_property(0xD1), None)
check("E1 に 0x3A (10) を Set すると 0x39 (9)", (a1.set_property(0xE1, b'\x3A'), a1.get_property(0xE1)), (True, b'\x39'))
check("E1 に 0x35 (5) はそのまま", (a1.set_property(0xE1, b'\x35'), a1.get_property(0xE1)), (True, b'\x35'))

print("\n--- celsius: E0 ---")
settings.echonet.floor_heater_variant = "celsius"
check("E0 に 35 °C を Set", (a1.set_property(0xE0, bytes([35])), a1.get_property(0xE0)), (True, bytes([35])))
check("E0 の 51 °C は SNA", a1.set_property(0xE0, bytes([51])), False)
check("E1 は Set できない", a1.set_property(0xE1, b'\x33'), False)
settings.echonet.floor_heater_variant = "rinnai"

print("\n--- 0x83 は全エリアで同じ ---")
check("エリア 1 と 2 の 0x83 が同じ", a1.get_property(0x83), a2.get_property(0x83))
check("0x83 は floor_heater_id", a1.get_property(0x83).hex().upper(), settings.echonet.floor_heater_id)

print("\n--- 動作状態と消費電力 ---")
area1.is_running = False
area2.is_running = False
for area in fh.areas:
    area.cumulative_power_wh = 0.0
check("0x80 に 0x30 を Set", a1.set_property(0x80, b'\x30'), True)
check("0x80 の Get は 0x30", a1.get_property(0x80), b'\x30')
check("0x80 に 0x32 は SNA", a1.set_property(0x80, b'\x32'), False)
for _ in range(3600):
    engine._update_floor_heater(1.0)
check("1 エリア運転中は 400 W", fh.instant_power_w, 400.0)
check("1 時間で 400 Wh", round(fh.cumulative_power_wh, 6), 400.0)
a2.set_property(0x80, b'\x30')
engine._update_floor_heater(1.0)
check("2 エリア運転中は 800 W", fh.instant_power_w, 800.0)
a1.set_property(0x80, b'\x31')
a2.set_property(0x80, b'\x31')
engine._update_floor_heater(1.0)
check("全エリア停止で 0 W", fh.instant_power_w, 0.0)
area1.is_running = True
settings.echonet.wifi_devices = ['floor_heater', 'fuel_cell', 'instant_water_heater']
engine._update_floor_heater(1.0)
check("燃料電池と同時 (床暖房を公開しない) なら運転中でも 0 W", fh.instant_power_w, 0.0)
settings.echonet.wifi_devices = ['distribution_board']
engine._update_floor_heater(1.0)
check("床暖房が無効なら運転中でも 0 W", fh.instant_power_w, 0.0)
settings.echonet.wifi_devices = ['floor_heater', 'distribution_board']
area1.is_running = False

print("\n--- 主幹 (スマートメーター) に床暖房の電力が乗る ---")
engine.current_load_w = 0.0
engine.solar.instant_generation_power = 0.0
engine.battery.is_charging = engine.battery.is_discharging = False
engine.water_heater.is_heating = False
engine.air_conditioner.is_running = False
engine.v2h.operation_mode = 0x44
engine.fuel_cell.is_running = False
engine.water_heater.auto_setting = 0x43  # 手動停止
area1.is_running = False
area2.is_running = False
engine.update_simulation()
p_off = engine.smart_meter.instant_current_power
area1.is_running = True
engine.update_simulation()
check("1 エリア運転で主幹の瞬時電力が 400 W 増える", round(engine.smart_meter.instant_current_power - p_off, 6), 400.0)

print("\n--- 分電盤 CH4 ---")
area1.is_running = True
area2.is_running = True
for area in fh.areas:
    area.cumulative_power_wh = 400.0  # 浮動小数の足し算の誤差を避けるため直接入れる
engine._update_floor_heater(0.0)
db = DistributionBoardAdapter(engine.distribution_board, engine.smart_meter, engine.water_heater,
                              engine.air_conditioner, engine.floor_heater)
b7 = db.get_property(0xB7)
b3 = db.get_property(0xB3)
check("0xB7 の CH4 = 800 W", struct.unpack(">i", b7[2 + 4 * 3: 2 + 4 * 4])[0], 800)
check("0xB3 の CH4 = 800 Wh (80 x 0.01 kWh)", struct.unpack(">L", b3[2 + 4 * 3: 2 + 4 * 4])[0], 80)
check("0xD3 (CH4) = 80 x 0.01 kWh", struct.unpack(">LL", db.get_property(0xD3)), (80, 0))
db_none = DistributionBoardAdapter(engine.distribution_board, engine.smart_meter, engine.water_heater,
                                   engine.air_conditioner, None)
check("床暖房を渡さなければ CH4 は 0", struct.unpack(">i", db_none.get_property(0xB7)[14:18])[0], 0)

print("\n--- ノードプロファイルと ECHONET Lite フレーム ---")
ctrl = EchonetController()
instances = [(0x02, 0x7B, i + 1) for i in range(len(fh.areas))]
ctrl.register_instance(0x0E, 0xF0, 0x01, NodeProfileAdapter(instances))
for (g, c, i), area in zip(instances, fh.areas):
    ctrl.register_instance(g, c, i, FloorHeaterAreaAdapter(area))
d6 = NodeProfileAdapter(instances).get_property(0xD6)
check("D6 に 2 エリアが載る", d6.hex(), "02027b01027b02")


def send(deoj, esv, props):
    f = EchonetFrame()
    f.tid = 1
    f.seoj = (0x05, 0xFF, 0x01)
    f.deoj = deoj
    f.esv = esv
    f.props = props
    return EchonetFrame(ctrl.handle_packet(f.to_bytes(), ("127.0.0.1", 3610)))


area2.is_running = True
res = send((0x02, 0x7B, 0x02), ESV_GET, [(0x80, b""), (0xE1, b"")])
check("027B02 の Get は Get_Res", res.esv, ESV_GET_RES)
check("027B02 の 0x80 は 0x30", dict(res.props)[0x80], b'\x30')
res = send((0x02, 0x7B, 0x01), ESV_SET_C, [(0xE1, b'\x34')])
check("027B01 の E1 SetC は Set_Res", res.esv, ESV_SET_RES)
check("027B01 の E1 が 0x34 になる", area1.e1_level, 0x34)
check("027B02 の E1 は変わらない", area2.e1_level, 0x35)
res = send((0x02, 0x7B, 0x01), ESV_SET_C, [(0xE2, b'\x10')])
check("Set できない E2 の SetC は SetC_SNA", res.esv, ESV_SETC_SNA)

print("\n--- エリア数の変更 ---")
settings.echonet.floor_heater_areas = 9
check("エリア数は 6 までに丸める", engine.floor_heater_area_count(), 6)
settings.echonet.floor_heater_areas = 0
check("エリア数は 1 以上に丸める", engine.floor_heater_area_count(), 1)
fh.resize(4)
check("resize(4) で 4 エリア", len(fh.areas), 4)
check("足したエリアは停止中", fh.areas[3].is_running, False)
fh.resize(2)
check("resize(2) で 2 エリアに戻る (元のエリアは残る)", fh.areas[0] is area1, True)
settings.echonet.floor_heater_areas = 2

print(f"\n結果: {passed} OK / {failed} NG")
sys.exit(1 if failed else 0)
