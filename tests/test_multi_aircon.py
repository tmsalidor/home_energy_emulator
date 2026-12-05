"""エアコン複数台 (0x013001〜0x013004) の動作確認テスト

- 台数の設定と丸め、足した台は停止状態
- 台ごとの識別番号 (0x83)
- 台ごとの消費電力と、分電盤 CH2・主幹への合計の反映
- ノードプロファイルのインスタンスリストと、ECHONET Lite フレームでの Get / SetC が台ごとに分かれること
"""
import sys
import struct
sys.path.insert(0, 'src')

from src.config.settings import settings
from src.core.engine import engine
from src.core.adapters import AirConditionerAdapter, DistributionBoardAdapter, NodeProfileAdapter, aircon_identifier
from src.core.echonet import EchonetController, EchonetFrame, ESV_GET, ESV_SET_C, ESV_GET_RES, ESV_SET_RES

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


engine.use_scenario = False
settings.echonet.wifi_devices = ['air_conditioner', 'distribution_board']
settings.echonet.ac_id = "FE00000000000000000000000000000600"
settings.echonet.ac_power_w = 500.0

print("=== エアコン複数台 テスト ===\n")

print("--- 台数 ---")
settings.echonet.ac_count = 1
check("初期値は 1 台", engine.aircon_count(), 1)
settings.echonet.ac_count = 9
check("4 台までに丸める", engine.aircon_count(), 4)
settings.echonet.ac_count = 0
check("1 台以上に丸める", engine.aircon_count(), 1)
first = engine.air_conditioner
settings.echonet.ac_count = 4
engine.resize_aircons(engine.aircon_count())
acs = engine.air_conditioners
check("resize で 4 台", len(acs), 4)
check("1 台目はそのまま残る", acs[0] is first, True)
check("air_conditioner は 1 台目", engine.air_conditioner is acs[0], True)
check("足した台は停止中", [ac.is_running for ac in acs[1:]], [False, False, False])
engine.resize_aircons(2)
check("resize(2) で 2 台", len(engine.air_conditioners), 2)
engine.resize_aircons(0)
check("resize(0) でも 1 台は残る", len(engine.air_conditioners), 1)
engine.resize_aircons(4)
acs = engine.air_conditioners

print("\n--- 識別番号 (0x83) ---")
adapters = [AirConditionerAdapter(ac, i) for i, ac in enumerate(acs)]
ids = [a.get_property(0x83).hex().upper() for a in adapters]
check("1 台目は ac_id のまま", ids[0], "FE00000000000000000000000000000600")
check("2〜4 台目は末尾 +1〜+3", ids[1:], ["FE00000000000000000000000000000601",
                                       "FE00000000000000000000000000000602",
                                       "FE00000000000000000000000000000603"])
check("4 台とも違う値", len(set(ids)), 4)
settings.echonet.ac_id = "FE000000000000000000000000000006FF"
check("桁上がりする", aircon_identifier(1), "FE00000000000000000000000000000700")
settings.echonet.ac_id = "FE00000000000000000000000000000600"
check("ac_id を変えたら次の Get から反映", adapters[1].get_property(0x83).hex().upper(), "FE00000000000000000000000000000601")

print("\n--- 台ごとの消費電力 ---")
for ac in acs:
    ac.is_running = False
    ac.operation_mode = 0x43
    ac.cumulative_power_wh = 0.0
check("全台停止で 0 W", (engine._update_aircon(1.0), engine.aircon_instant_power_w)[1], 0.0)
adapters[0].set_property(0x80, b'\x30')
adapters[2].set_property(0x80, b'\x30')
engine._update_aircon(1.0)
check("2 台運転 (暖房) で 1000 W", engine.aircon_instant_power_w, 1000.0)
check("運転していない台は 0 W", [ac.instant_power_w for ac in acs], [500.0, 0.0, 500.0, 0.0])
adapters[2].set_property(0xB0, b'\x45')
engine._update_aircon(1.0)
check("3 台目を送風にすると 500 + 50 W", engine.aircon_instant_power_w, 550.0)
check("運転モードは台ごと", [ac.operation_mode for ac in acs], [0x43, 0x43, 0x45, 0x43])
check("台ごとの 0x84", [struct.unpack(">H", a.get_property(0x84))[0] for a in adapters], [500, 0, 50, 0])

print("\n--- 主幹 (スマートメーター) に全台の電力が乗る ---")
engine.current_load_w = 0.0
engine.solar.instant_generation_power = 0.0
engine.battery.is_charging = engine.battery.is_discharging = False
engine.water_heater.is_heating = False
engine.water_heater.auto_setting = 0x43
engine.v2h.operation_mode = 0x44
engine.fuel_cell.is_running = False
for area in engine.floor_heater.areas:
    area.is_running = False
for ac in acs:
    ac.is_running = False
engine.update_simulation()
p_off = engine.smart_meter.instant_current_power
acs[1].is_running = True
acs[3].is_running = True
engine.update_simulation()
check("2 台運転で主幹の瞬時電力が 1000 W 増える", round(engine.smart_meter.instant_current_power - p_off, 6), 1000.0)

print("\n--- 分電盤 CH2 は全台の合計 ---")
for ac, wh in zip(acs, (100.0, 200.0, 300.0, 400.0)):
    ac.cumulative_power_wh = wh
db = DistributionBoardAdapter(engine.distribution_board, engine.smart_meter, engine.water_heater,
                              engine.air_conditioners, None)
b7 = db.get_property(0xB7)
b3 = db.get_property(0xB3)
check("0xB7 の CH2 = 1000 W", struct.unpack(">i", b7[2 + 4: 2 + 8])[0], 1000)
check("0xB3 の CH2 = 1000 Wh (100 x 0.01 kWh)", struct.unpack(">L", b3[2 + 4: 2 + 8])[0], 100)
db_one = DistributionBoardAdapter(engine.distribution_board, engine.smart_meter, engine.water_heater,
                                  engine.air_conditioner, None)
check("1 台だけ渡すとその台だけ (従来どおり)", struct.unpack(">i", db_one.get_property(0xB7)[6:10])[0], 0)
engine.resize_aircons(3)
check("台数を減らすと CH2 も追従", struct.unpack(">i", db.get_property(0xB7)[6:10])[0], 500)
engine.resize_aircons(4)
acs = engine.air_conditioners

print("\n--- ノードプロファイルと ECHONET Lite フレーム ---")
ctrl = EchonetController()
instances = [(0x01, 0x30, i + 1) for i in range(len(acs))]
ctrl.register_instance(0x0E, 0xF0, 0x01, NodeProfileAdapter(instances))
for i, ((g, c, n), ac) in enumerate(zip(instances, acs)):
    ctrl.register_instance(g, c, n, AirConditionerAdapter(ac, i))
check("D6 に 4 台が載る", NodeProfileAdapter(instances).get_property(0xD6).hex(), "04013001013002013003013004")


def send(deoj, esv, props):
    f = EchonetFrame()
    f.tid = 1
    f.seoj = (0x05, 0xFF, 0x01)
    f.deoj = deoj
    f.esv = esv
    f.props = props
    return EchonetFrame(ctrl.handle_packet(f.to_bytes(), ("127.0.0.1", 3610)))


for ac in acs:
    ac.is_running = False
    ac.temperature_setting = 21
res = send((0x01, 0x30, 0x03), ESV_SET_C, [(0x80, b'\x30'), (0xB3, bytes([26]))])
check("013003 の SetC は Set_Res", res.esv, ESV_SET_RES)
check("013003 だけ運転・26 °C になる", [(ac.is_running, ac.temperature_setting) for ac in acs],
      [(False, 21), (False, 21), (True, 26), (False, 21)])
res = send((0x01, 0x30, 0x04), ESV_GET, [(0x80, b""), (0x83, b"")])
check("013004 の Get は Get_Res", res.esv, ESV_GET_RES)
check("013004 の 0x80 は停止", dict(res.props)[0x80], b'\x31')
check("013004 の 0x83 は末尾 +3", dict(res.props)[0x83].hex().upper(), "FE00000000000000000000000000000603")

settings.echonet.ac_count = 1
engine.resize_aircons(1)

print(f"\n結果: {passed} OK / {failed} NG")
sys.exit(1 if failed else 0)
