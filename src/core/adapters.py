import struct
from typing import Optional
from src.config.settings import settings
from .echonet import EchonetObjectInterface
from .models import Solar, Battery, SmartMeter, ElectricWaterHeater, V2H, AirConditioner, InstantWaterHeater, FuelCell, DistributionBoard, FloorHeater, FloorHeaterArea
from src.core.floor_heater_consts import (
    FLOOR_HEATER_STATIC_PROPS, FLOOR_HEATER_VARIANTS, FLOOR_HEATER_VARIANT_GET_EPCS, FLOOR_HEATER_VARIANT_SET_EPCS,
    FLOOR_HEATER_LEVEL_OFFSET, FLOOR_HEATER_LEVEL_MIN, FLOOR_HEATER_LEVEL_MAX, FLOOR_HEATER_CELSIUS_MAX, FLOOR_HEATER_AUTO,
)
from src.core.smart_meter_consts import SMART_METER_STATIC_PROPS
from src.core.solar_consts import SOLAR_STATIC_PROPS
from src.core.battery_consts import BATTERY_STATIC_PROPS
from src.core.water_heater_consts import WATER_HEATER_STATIC_PROPS
from src.core.v2h_consts import V2H_STATIC_PROPS
from src.core.aircon_consts import AIRCON_STATIC_PROPS
from src.core.instant_water_heater_consts import INSTANT_WH_STATIC_PROPS
from src.core.fuel_cell_consts import FUEL_CELL_STATIC_PROPS
from src.core.distribution_board_consts import DISTRIBUTION_BOARD_STATIC_PROPS

class BaseAdapter(EchonetObjectInterface):
    def __init__(self, config_id: str = None):
        self._config_id = config_id

    def _build_property_map(self, epcs: list[int]) -> bytes:
        # ECHONET Lite Property Map Format
        # If count < 16: Byte 1 = count, Bytes 2..n = EPCs
        # If count >= 16: Byte 1 = count, Bytes 2..17 = Bitmap (EPC 0x80-0x87, ... 0xF8-0xFF)

        count = len(epcs)
        if count < 16:
            return bytes([count] + epcs)
        else:
            # Bitmap implementation
            bitmap = bytearray(16)
            for epc in epcs:
                if 0x80 <= epc <= 0xFF:
                    idx = (epc - 0x80) // 8
                    bit = 7 - ((epc - 0x80) % 8)
                    if 0 <= idx < 16:
                        bitmap[idx] |= (1 << bit)
            return bytes([count]) + bitmap

    def _get_supported_epcs(self) -> list[int]:
        # Subclasses should override this
        return [0x80, 0x82, 0x88, 0x8A, 0x9D, 0x9E, 0x9F]

    def get_property(self, epc: int) -> Optional[bytes]:
        # Common Properties
        if epc == 0x88: # Fault Status (0x41: Fault, 0x42: No Fault)
            return b'\x42'
        elif epc == 0x8A: # Manufacturer Code
            # 3 bytes
            try:
                code_int = int(settings.echonet.maker_code, 16)
                return struct.pack(">I", code_int)[1:]
            except:
                return b'\x00\x00\x00'
        elif epc == 0x83: # Identification Number
            try:
                if self._config_id:
                    return bytes.fromhex(self._config_id)
            except:
                pass
            return b'\xFE' + b'\x00'*16

        elif epc == 0x9D: # Status Change Announcement Property Map
            return self._build_property_map([0x80, 0x88])
        elif epc == 0x9E: # Set Property Map
            return self._build_property_map([0x80])
        elif epc == 0x9F: # Get Property Map
            return self._build_property_map(self._get_supported_epcs())

        return None

    def set_property(self, epc: int, data: bytes) -> bool:
        return False

class NodeProfileAdapter(BaseAdapter):
    def __init__(self, instances: list[tuple[int, int, int]] = None, config_id: str = None):
        # config_id を省略すると設定の node_profile_id
        super().__init__(config_id or settings.echonet.node_profile_id)
        if instances is None:
            # Default: Solar and Battery (for backward compatibility or default wifi)
            # Solar (02, 79, 01), Battery (02, 7D, 01)
            self._instances = [
                (0x02, 0x79, 0x01),
                (0x02, 0x7D, 0x01)
            ]
        else:
            self._instances = instances

    def _get_supported_epcs(self) -> list[int]:
        base = super()._get_supported_epcs()
        return sorted(list(set(base + [0x83, 0xD5, 0xD6])))

    def get_property(self, epc: int) -> Optional[bytes]:
        if epc == 0x80: return b'\x30'
        elif epc == 0x82: return b'\x01\x0A\x01\x00'
        elif epc == 0xD5 or epc == 0xD6:
            return self._get_instance_list()

        return super().get_property(epc)

    def _get_instance_list(self) -> bytes:
        # Format: Count(1B), [ClassGroup(1B), ClassCode(1B), InstanceCode(1B)] * N
        count = len(self._instances)
        data = bytearray([count])
        for group, code, inst in self._instances:
            data.extend([group, code, inst])
        return bytes(data)

class SmartMeterAdapter(BaseAdapter):
    """低圧スマート電力量メータ (0x0288) アダプター。

    index は Wi-SUN ドングルの番号 (0 始まり)。ドングルごとに別のメーターとして動くが、
    計測値はどれも同じ (家全体の値) で、識別番号 (0x83) だけ smart_meter_identifier(index) で変わる。
    """
    def __init__(self, device: SmartMeter, index: int = 0):
        super().__init__(settings.echonet.smart_meter_id)
        self.device = device
        self.index = index

    def _get_supported_epcs(self) -> list[int]:
        base = super()._get_supported_epcs()
        # Merge static props keys with dynamic props
        # Dynamic overrides: E0, E3, E7
        dynamic_epcs = [0xE0, 0xE3, 0xE7]
        static_epcs = list(SMART_METER_STATIC_PROPS.keys())
        return sorted(list(set(base + dynamic_epcs + static_epcs)))

    def get_property(self, epc: int) -> Optional[bytes]:
        d = self.device

        # 1. Dynamic Measurement Values (Priority: Simulation Model)
        # These must reflect the current simulation state, overriding static data if any
        if epc == 0xE7: # Instantaneous Electric Power (W)
            val = int(d.instant_current_power)
            return struct.pack(">i", val)

        elif epc == 0xE0: # Cumulative Amount (Buy)
            val = int(d.cumulative_power_buy_kwh)
            return struct.pack(">L", min(val, 0xFFFFFFFF))

        elif epc == 0xE3: # Cumulative Amount (Sell)
            val = int(d.cumulative_power_sell_kwh)
            return struct.pack(">L", min(val, 0xFFFFFFFF))

        # 2. Static Properties from User Data (Priority: User JSON)
        # Includes ID(83), Unit(E1), Digits(D7), etc.
        # FIX: Force use of settings for Maker Code (0x8A) and ID (0x83) even if present in static props
        if epc == 0x83:
            # 設定の変更を次の Get から反映する
            self._config_id = smart_meter_identifier(self.index)
            return super().get_property(epc)
        if epc == 0x8A:
            return super().get_property(epc)

        if epc in SMART_METER_STATIC_PROPS:
            return SMART_METER_STATIC_PROPS[epc]

        # 3. Fallback to Settings/Defaults (e.g. Status 80 if not in static)
        if epc == 0x80:
            return b'\x30'


        return super().get_property(epc)

class SolarAdapter(BaseAdapter):
    def __init__(self, device: Solar):
        super().__init__(settings.echonet.solar_id)
        self.device = device

    def _get_supported_epcs(self) -> list[int]:
        base = super()._get_supported_epcs()
        # Merge static props keys with dynamic props
        # Dynamic overrides: E0, E1
        dynamic_epcs = [0xE0, 0xE1]
        static_epcs = list(SOLAR_STATIC_PROPS.keys())
        return sorted(list(set(base + dynamic_epcs + static_epcs)))

    def get_property(self, epc: int) -> Optional[bytes]:
        d = self.device

        # 1. Dynamic Measurement Values
        if epc == 0xE0: # Instantaneous Power Generation (W)
            # User JSON has 2 bytes [0,0]. We override with dynamic value.
            val = int(d.instant_generation_power)
            return struct.pack(">H", min(val, 65535))

        elif epc == 0xE1: # Cumulative Generation
            # User JSON has 4 bytes.
            val = int(d.cumulative_generation_kwh * 1000) # Assuming 0.001kWh unit? Or 1?
            # User JSON 225 data: [0,2,39,247] => 147447. If unit 0.001 -> 147kWh. Plausible.
            return struct.pack(">L", min(val, 0xFFFFFFFF))

        # 2. Static Properties
        # FIX: Force use of settings for Maker Code (0x8A) and ID (0x83)
        if epc == 0x8A or epc == 0x83:
            return super().get_property(epc)

        if epc in SOLAR_STATIC_PROPS:
            return SOLAR_STATIC_PROPS[epc]

        # 3. Fallback
        if epc == 0x80:
            return b'\x30' if d.is_running else b'\x31'


        return super().get_property(epc)

class BatteryAdapter(BaseAdapter):
    def __init__(self, device: Battery):
        super().__init__(settings.echonet.battery_id)
        self.device = device

    def _get_supported_epcs(self) -> list[int]:
        base = super()._get_supported_epcs()
        # Merge static props keys with dynamic props
        # Dynamic overrides: CF (Working Operation Status), DA (Operation Mode Setting), D3 (Follow-up for issue), E2 (Wh), E4 (SOC)
        # Added: A0, A1, A2, A3, A4, A5, A8, A9, D0
        dynamic_epcs = [0xCF, 0xD0, 0xDA, 0xD3, 0xE2, 0xE4, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0xA8, 0xA9]
        static_epcs = list(BATTERY_STATIC_PROPS.keys())
        return sorted(list(set(base + dynamic_epcs + static_epcs)))

    def get_property(self, epc: int) -> Optional[bytes]:
        d = self.device

        # 1. Dynamic Measurement Values
        if epc == 0xE4: # Remaining stored electricity 3 (SOC %)
            # 0-100%, 1 byte
            val = int(d.soc)
            return struct.pack("B", val)

        elif epc == 0xA0: # AC Effective Capacity (Charging) [Wh]
            # 最大の充電可能容量。ここでは定格容量と同じとする
            val = int(d.rated_capacity_wh)
            return struct.pack(">L", max(0, min(val, 0xFFFFFFFF)))

        elif epc == 0xA1: # AC Effective Capacity (Discharging) [Wh]
            # 最大の放電可能容量。ここでは定格容量と同じとする
            val = int(d.rated_capacity_wh)
            return struct.pack(">L", max(0, min(val, 0xFFFFFFFF)))

        elif epc == 0xA2: # AC Chargeable Capacity [Wh]
            # 現在の充電可能容量 (定格 - 現在の残量)
            current_wh = d.rated_capacity_wh * d.soc / 100.0
            val = int(d.rated_capacity_wh - current_wh)
            return struct.pack(">L", max(0, min(val, 0xFFFFFFFF)))

        elif epc == 0xA3: # AC Dischargeable Capacity [Wh]
            # 現在の放電可能容量 (現在の残量)
            current_wh = int(d.rated_capacity_wh * d.soc / 100.0)
            return struct.pack(">L", max(0, min(current_wh, 0xFFFFFFFF)))

        elif epc == 0xA4: # AC Chargeable Electric Energy (Wh)
            # 現在の充電可能電力量
            current_wh = d.rated_capacity_wh * d.soc / 100.0
            val = int(d.rated_capacity_wh - current_wh)
            return struct.pack(">L", max(0, min(val, 0xFFFFFFFF)))

        elif epc == 0xA5: # AC Dischargeable Electric Energy (Wh)
            # 現在の放電可能電力量
            val = int(d.rated_capacity_wh * d.soc / 100.0)
            return struct.pack(">L", min(val, 0xFFFFFFFF))

        elif epc == 0xA8: # AC cumulative charging electric energy (Wh)
            val = int(d.cumulative_charge_wh)
            return struct.pack(">L", min(val, 0xFFFFFFFF))

        elif epc == 0xA9: # AC cumulative discharging electric energy (Wh)
            val = int(d.cumulative_discharge_wh)
            return struct.pack(">L", min(val, 0xFFFFFFFF))

        elif epc == 0xE2: # Remaining stored electricity 1 (Wh)
            # 4 bytes unsigned long (Wh)
            # Calculate from rated_capacity_wh * soc / 100
            wh_val = int(d.rated_capacity_wh * d.soc / 100.0)
            return struct.pack(">L", wh_val)

        elif epc == 0xD0: # Rated Electric Energy (Wh)
            val = int(d.rated_capacity_wh)
            return struct.pack(">L", max(0, min(val, 0xFFFFFFFF)))

        elif epc == 0xDA: # Operation Mode Setting
            return bytes([d.operation_mode])

        elif epc == 0xCF: # Working Operation Status
            # 自動(0x46)のときは運転動作状態(0xCF)は待機(0x44)として応答する
            if d.operation_mode == 0x46:
                return b'\x44'
            return bytes([d.operation_mode])

        elif epc == 0xD3: # Instantaneous Charge/Discharge Power
            # 4 bytes Signed Int (W). Positive: Charge, Negative: Discharge
            val = 0
            if d.is_charging: val = int(d.instant_charge_power)
            elif d.is_discharging: val = -int(d.instant_discharge_power)
            return struct.pack(">i", val)

        # 2. Static Properties
        if epc == 0x8A or epc == 0x83: # FIX: Force use of settings for Maker Code and ID
            return super().get_property(epc)

        if epc == 0x80:
            # Status: ON (0x30) if running/charging/discharging, OFF (0x31) otherwise.
            status = b'\x30' if (d.is_running or d.is_charging or d.is_discharging) else b'\x31'
            return status

        if epc in BATTERY_STATIC_PROPS:
            # If D3 is in static, we override it above.
            return BATTERY_STATIC_PROPS[epc]

        # 3. Fallback




        return super().get_property(epc)

    def set_property(self, epc: int, data: bytes) -> bool:
        if epc == 0x80:
            if data == b'\x30': self.device.is_running = True
            elif data == b'\x31': self.device.is_running = False
            return True
        elif epc == 0xDA: # Operation Mode Setting
            if data:
                val = data[0]
                if val in (0x41, 0x42, 0x43, 0x44, 0x46):
                    self.device.operation_mode = val
                    if val == 0x41 or val == 0x42: # Charge or Rapid Charge
                        self.device.is_charging = True
                        self.device.is_discharging = False
                        self.device.instant_charge_power = self.device.max_charge_power_w
                        self.device.instant_discharge_power = 0.0
                    elif val == 0x43: # Discharge
                        self.device.is_charging = False
                        self.device.is_discharging = True
                        self.device.instant_charge_power = 0.0
                        self.device.instant_discharge_power = self.device.max_discharge_power_w
                    elif val == 0x44 or val == 0x46: # Standby or auto
                        self.device.is_charging = False
                        self.device.is_discharging = False
                        self.device.instant_charge_power = 0.0
                        self.device.instant_discharge_power = 0.0
                    return True
            return False
        return super().set_property(epc, data)

def _encode_property_map(epcs: list[int]) -> bytes:
    """ECHONET Lite のプロパティマップ (付録 1 の記述形式 2) を作る。
    16 個以上のときは 16 バイトのビットマップで、n バイト目 (0 始まり) の bit b が EPC 0x80 + 0x10 * b + n を表す"""
    epcs = sorted(set(e for e in epcs if 0x80 <= e <= 0xFF))
    if len(epcs) < 16:
        return bytes([len(epcs)] + epcs)
    bitmap = bytearray(16)
    for e in epcs:
        bitmap[e & 0x0F] |= 1 << ((e >> 4) - 8)
    return bytes([len(epcs)]) + bytes(bitmap)


# 積算消費電力量 (0x85) の起点 (Wh)。静的テーブルの値を使う
_WATER_HEATER_CUMULATIVE_BASE_WH = struct.unpack(">L", WATER_HEATER_STATIC_PROPS[0x85])[0]


class ElectricWaterHeaterAdapter(BaseAdapter):
    def __init__(self, device: ElectricWaterHeater):
        super().__init__(settings.echonet.water_heater_id)
        self.device = device

    def _get_supported_epcs(self) -> list[int]:
        base = super()._get_supported_epcs()
        # Merge static props keys with dynamic props
        # Dynamic overrides: 0x80, 0x85, 0xB0, 0xB2, 0xE1, 0xE2
        dynamic_epcs = [0x80, 0x85, 0xB0, 0xB2, 0xE1, 0xE2, 0xE3, 0xC0]
        if settings.echonet.water_heater_instant_power:
            dynamic_epcs.append(0x84)
        static_epcs = list(WATER_HEATER_STATIC_PROPS.keys())
        return sorted(list(set(base + dynamic_epcs + static_epcs)))

    def _instant_power_w(self) -> int:
        """瞬時消費電力 (W)。沸き上げ中だけ heating_power_w を消費する"""
        d = self.device
        if d.is_running and d.is_heating:
            return int(d.heating_power_w)
        return 0

    def get_property(self, epc: int) -> Optional[bytes]:
        d = self.device

        # 1. Dynamic Values
        if epc == 0x80: # Status
            return b'\x30' if d.is_running else b'\x31'

        elif epc == 0x84 and settings.echonet.water_heater_instant_power:
            # 瞬時消費電力計測値 (2 bytes unsigned, W)
            return struct.pack(">H", min(self._instant_power_w(), 65533))

        elif epc == 0x85: # 積算消費電力量計測値 (4 bytes unsigned, 0.001 kWh = Wh)
            # 静的テーブルの値を起点に、沸き上げた分を足していく。
            # 0 から始めると、これまで固定値を受けていたサーバーからはカウンタが戻ったように見える。
            # 積算はメモリにだけあるので、エミュレータを再起動すると起点に戻る
            val = _WATER_HEATER_CUMULATIVE_BASE_WH + int(d.cumulative_power_wh)
            return struct.pack(">L", min(val, 0xFFFFFFFE))

        elif epc == 0x9F: # Get Property Map (0x84 の有無を設定に合わせる)
            return _encode_property_map(self._get_supported_epcs())

        elif epc == 0xB0: # Auto Setting
            # 0x41: Auto, 0x42: Manual Start, 0x43: Manual Stop
            return bytes([d.auto_setting])

        elif epc == 0xB2: # Heating Status
            # 0x41: Heating, 0x42: Not Heating (as per request)
            return b'\x41' if d.is_heating else b'\x42'

        elif epc == 0xE1: # Remaining Hot Water
            # User request: "raw value"
            # It seems user treats 0xE1 as a number corresponding to digits. 10digits/hour.
            # ECHONET spec says 0xE1 is "Measured remaining hot water amount".
            # User provided prop default: 0xE1: [0, 185].
            # We return as 2 bytes? Or 1?
            # User provided props has 0xE1: [0, 185] -> 2 bytes.
            val = int(d.remaining_hot_water)
            return struct.pack(">H", val)

        elif epc == 0xE2: # Tank Capacity
            # User provided prop default: 0xE2: [1, 114] -> 370. 2 bytes.
            val = int(d.tank_capacity)
            return struct.pack(">H", val)

        elif epc == 0xE3: # Bath Operation Status
            # 0x41: ON, 0x42: OFF (or similar based on app usage)
            return bytes([d.e3_bath_operation_status])

        elif epc == 0xC0: # Operation Status / Initial Setting
            return bytes([d.c0_operation_status])

        # 2. Static Properties
        if epc == 0x8A or epc == 0x83: # FIX: Force use of settings for Maker Code and ID
            return super().get_property(epc)

        if epc in WATER_HEATER_STATIC_PROPS:
            return WATER_HEATER_STATIC_PROPS[epc]

        return super().get_property(epc)

    def set_property(self, epc: int, data: bytes) -> bool:
        if epc == 0x80:
            if data == b'\x30': self.device.is_running = True
            elif data == b'\x31': self.device.is_running = False
            return True
        elif epc == 0xB0: # Auto Setting
            val = data[0]
            if val in [0x41, 0x42, 0x43]:
                # User request logic:
                # If set to 0x43 (Stop) or 0x41 (Auto), B2 -> 0x42 (Not Heating)
                # If set to 0x42 (Start), B2 -> 0x41 (Heating)
                # We update the model, engine loop will handle progressive changes (E1).
                # But immediate state change is requested?
                # "When 0xB0 is ... 0x43, ... 0xE1 decreases..." -> Engines job.
                # "When 0xB0 is ... 0x42, ... 0xE1 increases..."

                # Immediate reaction to Set:
                self.device.auto_setting = val
                if val == 0x42: # Manual Start
                     self.device.is_heating = True
                elif val == 0x43 or val == 0x41: # Manual Stop
                     self.device.is_heating = False

                return True

        elif epc == 0xE3: # Bath Operation Status
            self.device.e3_bath_operation_status = data[0]
            return True

        elif epc == 0xC0: # Operation Status
             self.device.c0_operation_status = data[0]
             return True
        return super().set_property(epc, data)


class V2HAdapter(BaseAdapter):
    """電気自動車充放電器 (V2H) クラ스コード 0x027E のアダプター"""

    def __init__(self, device: V2H):
        super().__init__(settings.echonet.v2h_id)
        self.device = device

    def _get_supported_epcs(self) -> list[int]:
        base = super()._get_supported_epcs()
        dynamic_epcs = [
            0x80, 0x83, 0x8A,
            0xC0, 0xC2, 0xC7,
            0xD0, 0xD3, 0xD6, 0xD8, 0xDA,
            0xE1, 0xE2, 0xE4, 0xEB, 0xEC,
        ]
        static_epcs = list(V2H_STATIC_PROPS.keys())
        return sorted(list(set(base + dynamic_epcs + static_epcs)))

    def get_property(self, epc: int) -> Optional[bytes]:
        d = self.device
        import logging
        logger = logging.getLogger(__name__)

        # --- 動的プロパティ ---
        if epc == 0x80:  # 動作状態
            return b'\x30' if d.is_running else b'\x31'

        elif epc == 0xC0 or epc == 0xD0:  # 車載電池放電可能容量1 (Wh) or 車載電池の使用容量値 1
            val = int(d.battery_capacity_wh)
            return struct.pack('>L', max(0, min(val, 0xFFFFFFFF)))

        elif epc == 0xC2 or epc == 0xE2:  # 車載電池放電可能残容量1 (Wh) or 車載電池の電池残容量 1
            val = int(d.remaining_capacity_wh)
            return struct.pack('>L', max(0, min(val, 0xFFFFFFFF)))

        elif epc == 0xE4:  # 車載電池の電池残容量 2 (%) 1バイト
            if d.battery_capacity_wh > 0:
                val = int((d.remaining_capacity_wh / d.battery_capacity_wh) * 100)
            else:
                val = 0
            return struct.pack('B', max(0, min(val, 100)))

        elif epc == 0xC7:  # 車両接続・充放電可否状態
            if not d.vehicle_connected:
                return b'\x30'  # 未接続
            return b'\x43'  # 接続、充放電可

        elif epc == 0xD3:  # 瞬時充放電電力計測値 (W) 符号付き4バイト
            # 設定値ではなく、エンジンが計算した現在の「実測値」を返すように修正
            if d.operation_mode == 0x42:  # 充電
                val = int(d.current_charge_w)
            elif d.operation_mode == 0x43:  # 放電
                val = -int(d.current_discharge_w)
            else:
                val = 0
            return struct.pack('>i', val)

        elif epc == 0xD8:  # 積算充電電力量1 (Wh) 4バイト
            val = int(d.cumulative_charge_wh)
            return struct.pack('>L', max(0, min(val, 0xFFFFFFFF)))

        elif epc == 0xD6:  # 積算放電電力量1 (Wh) 4バイト
            val = int(d.cumulative_discharge_wh)
            return struct.pack('>L', max(0, min(val, 0xFFFFFFFF)))

        elif epc == 0xDA:  # 運転モード設定
            if not d.vehicle_connected:
                return b'\x47'  # 未接続時は常に停止
            return bytes([d.operation_mode])

        elif epc == 0xE1:  # 運転動作状態（運転モード設定に連動）
            return bytes([d.operation_mode])

        elif epc == 0xEB:  # 充電電力設定値 (W)
            val = int(d.charge_power_w)
            return struct.pack('>L', max(0, min(val, 0xFFFFFFFF)))

        elif epc == 0xEC:  # 放電電力設定値 (W)
            val = int(d.discharge_power_w)
            return struct.pack('>L', max(0, min(val, 0xFFFFFFFF)))

        # --- Settings 経由プロパティ ---
        if epc == 0x8A or epc == 0x83:
            return super().get_property(epc)

        # --- 静的プロパティ ---
        if epc in V2H_STATIC_PROPS:
            return V2H_STATIC_PROPS[epc]

        return super().get_property(epc)

    def set_property(self, epc: int, data: bytes) -> bool:
        d = self.device
        import logging
        logger = logging.getLogger(__name__)

        if epc == 0x80:  # 動作状態
            if data == b'\x30':
                d.is_running = True
            elif data == b'\x31':
                d.is_running = False
            return True

        elif epc == 0xCD:  # 車両接続確認（トグル）
            if not d.vehicle_connected:
                # 未接続 -> 接続
                d.vehicle_connected = True
                d.operation_mode = 0x44  # 待機
                logger.info("V2H: Vehicle connected. Mode -> Standby (0x44)")
            return True

        elif epc == 0xDA:  # 運転モード設定
            if not d.vehicle_connected:
                logger.warning("V2H: SET 0xDA rejected (vehicle not connected)")
                return False  # 未接続時は失敗
            val = data[0] if data else 0
            if val not in (0x42, 0x43, 0x44, 0x47):  # 充電/放電/待機/停止のみ許可
                logger.warning(f"V2H: SET 0xDA rejected (invalid value: 0x{val:02X})")
                return False
            d.operation_mode = val
            logger.info(f"V2H: Operation mode set to 0x{val:02X}")
            if val == 0x47:  # 停止
                d.vehicle_connected = False # 未接続
            return True

        elif epc == 0xEB:  # 充電電力設定値 (W)
            if len(data) >= 4:
                val = struct.unpack('>L', data[:4])[0]
                d.charge_power_w = float(val)
            return True

        elif epc == 0xEC:  # 放電電力設定値 (W)
            if len(data) >= 4:
                val = struct.unpack('>L', data[:4])[0]
                d.discharge_power_w = float(val)
            return True

        return super().set_property(epc, data)



class InstantWaterHeaterAdapter(BaseAdapter):
    """瞬間式給湯器 (0x0272) アダプター"""

    def __init__(self, device: InstantWaterHeater):
        super().__init__(settings.echonet.instant_water_heater_id)
        self.device = device

    def _get_supported_epcs(self) -> list[int]:
        base = super()._get_supported_epcs()
        dynamic_epcs = [0x80, 0xD0, 0xD1, 0xD4, 0xD5, 0xE1, 0xE2, 0xE3, 0xE4, 0xEF]
        static_epcs = list(INSTANT_WH_STATIC_PROPS.keys())
        return sorted(list(set(base + dynamic_epcs + static_epcs)))

    def get_property(self, epc: int) -> Optional[bytes]:
        d = self.device

        # Settings 優先プロパティ
        if epc in (0x8A, 0x83):
            return super().get_property(epc)

        # 動的プロパティ
        if epc == 0x80:  # 動作状態
            return b'\x30' if d.is_running else b'\x31'
        elif epc == 0xD0:  # 給湯器燃焼状態 (0xE4 を反映)
            return bytes([d.e4_bath_reheating])
        elif epc == 0xD1:  # 給湯温度設定値
            return bytes([d.d1_hot_water_temp])
        elif epc == 0xD4:  # 風呂湯量設定4
            return bytes([d.d4_bath_volume])
        elif epc == 0xD5:  # 風呂湯量設定4 設定可能最大レベル
            return bytes([d.d5_bath_volume_max])
        elif epc == 0xE1:  # 風呂温度設定値
            return bytes([d.e1_bath_temp])
        elif epc == 0xE2:  # 風呂給湯器燃焼状態 (0xE4 を反映)
            return bytes([d.e4_bath_reheating])
        elif epc == 0xE3:  # 風呂自動モード設定
            return bytes([d.e3_bath_auto_mode])
        elif epc == 0xE4:  # 風呂追い焚き動作設定
            return bytes([d.e4_bath_reheating])
        elif epc == 0xEF:  # 沸き上げモード (0xE3 を反映)
            return bytes([d.e3_bath_auto_mode])

        # 静的プロパティ
        if epc in INSTANT_WH_STATIC_PROPS:
            return INSTANT_WH_STATIC_PROPS[epc]

        return super().get_property(epc)

    def set_property(self, epc: int, data: bytes) -> bool:
        d = self.device
        if epc == 0x80:
            if data == b'\x30': d.is_running = True
            elif data == b'\x31': d.is_running = False
            return True
        elif epc == 0xD1:  # 給湯温度設定値
            if data:
                d.d1_hot_water_temp = data[0]
                return True
        elif epc == 0xE1:  # 風呂温度設定値
            if data:
                d.e1_bath_temp = data[0]
                return True
        elif epc == 0xD4:  # 風呂湯量設定4
            if data:
                d.d4_bath_volume = data[0]
                return True
        elif epc == 0xE3:  # 風呂自動モード設定
            if data and data[0] in (0x41, 0x42):
                d.e3_bath_auto_mode = data[0]
                return True
        elif epc == 0xE4:  # 風呂追い焚き動作設定
            if data and data[0] in (0x41, 0x42):
                d.e4_bath_reheating = data[0]
                return True
        return super().set_property(epc, data)


def offset_identifier(base: str, index: int) -> str:
    """識別番号 (0x83) の 16 進文字列 base の末尾に index を足した値。index が 0 以下なら base のまま"""
    if index <= 0:
        return base
    try:
        width = len(base)
        return format((int(base, 16) + index) % (1 << (4 * width)), f"0{width}X")
    except ValueError:
        return base


def aircon_identifier(index: int) -> str:
    """index 台目 (0 始まり) のエアコンの識別番号 (0x83)。
    1 台目は設定の ac_id のまま、2 台目以降は末尾を index だけ足した値"""
    return offset_identifier(settings.echonet.ac_id, index)


def smart_meter_identifier(index: int) -> str:
    """index 本目 (0 始まり) の Wi-SUN ドングルのスマートメーターの識別番号 (0x83)。
    1 本目は設定の smart_meter_id のまま、2 本目以降は末尾を index だけ足した値"""
    return offset_identifier(settings.echonet.smart_meter_id, index)


class AirConditionerAdapter(BaseAdapter):
    """家庭用エアコン (0x0130) アダプター。1 台 = 1 instance (0x013001〜)"""

    def __init__(self, device: AirConditioner, index: int = 0):
        super().__init__(settings.echonet.ac_id)
        self.device = device
        self.index = index

    def _get_supported_epcs(self) -> list[int]:
        base = super()._get_supported_epcs()
        dynamic_epcs = [0x80, 0x84, 0x85, 0x8F, 0xA0, 0xB0, 0xB3]
        static_epcs = list(AIRCON_STATIC_PROPS.keys())
        return sorted(list(set(base + dynamic_epcs + static_epcs)))

    def get_property(self, epc: int) -> Optional[bytes]:
        d = self.device

        # Settings 優先プロパティ (0x8A: Maker Code, 0x83: Identification Number)
        if epc == 0x83:
            # 設定画面で ac_id を変えたら次の Get から反映されるよう、毎回設定から作る
            self._config_id = aircon_identifier(self.index)
            return super().get_property(epc)
        if epc == 0x8A:
            return super().get_property(epc)

        # 動的プロパティ
        if epc == 0x80:  # 動作状態
            return b'\x30' if d.is_running else b'\x31'
        elif epc == 0x84:  # 瞬時消費電力計測値 (2 bytes unsigned, W)
            return struct.pack(">H", min(int(d.instant_power_w), 65533))
        elif epc == 0x85:  # 積算消費電力量計測値 (4 bytes unsigned, 0.001 kWh単位 = Wh)
            return struct.pack(">L", min(int(d.cumulative_power_wh), 0xFFFFFFFE))
        elif epc == 0x8F:  # 節電動作設定
            return bytes([d.power_saving_mode])
        elif epc == 0xA0:  # 風量設定
            return bytes([d.air_flow_volume])
        elif epc == 0xB0:  # 運転モード設定
            return bytes([d.operation_mode])
        elif epc == 0xB3:  # 温度設定値
            return bytes([d.temperature_setting])

        # 静的プロパティ
        if epc in AIRCON_STATIC_PROPS:
            return AIRCON_STATIC_PROPS[epc]

        return super().get_property(epc)

    def set_property(self, epc: int, data: bytes) -> bool:
        d = self.device
        if epc == 0x80:  # 動作状態
            if data == b'\x30':
                d.is_running = True
            elif data == b'\x31':
                d.is_running = False
            return True
        elif epc == 0x8F:  # 節電動作設定
            if data and data[0] in (0x41, 0x42):
                d.power_saving_mode = data[0]
                return True
        elif epc == 0xB0:  # 運転モード設定
            if data and data[0] in (0x40, 0x41, 0x42, 0x43, 0x44, 0x45):
                d.operation_mode = data[0]
                return True
        elif epc == 0xB3:  # 温度設定値
            if data:
                d.temperature_setting = data[0]
                return True
        elif epc == 0xA0:  # 風量設定
            if data:
                d.air_flow_volume = data[0]
                return True
        return super().set_property(epc, data)

def floor_heater_variant() -> str:
    """設定の床暖房の型。知らない値なら rinnai"""
    v = settings.echonet.floor_heater_variant
    return v if v in FLOOR_HEATER_VARIANTS else "rinnai"


def floor_heater_max_level() -> int:
    """温度設定2 (E1) の上限レベル (1〜15)"""
    return max(FLOOR_HEATER_LEVEL_MIN, min(FLOOR_HEATER_LEVEL_MAX, int(settings.echonet.floor_heater_max_level)))


class FloorHeaterAreaAdapter(BaseAdapter):
    """床暖房 (0x027B) の 1 エリアのアダプター。

    型 (settings.echonet.floor_heater_variant) で持つプロパティが変わる:
      rinnai : 0xD1 (リンナイ形式 0x31〜0x3F), 0xE1, 0xE2
      no_d1  : 0xE1, 0xE2。上限を超える E1 は上限に丸める
      celsius: 0xE0, 0xE2
    """

    _COMMON_GET_EPCS = [0x80, 0x81, 0x82, 0x83, 0x88, 0x8A, 0x9D, 0x9E, 0x9F]

    def __init__(self, area: FloorHeaterArea):
        super().__init__(settings.echonet.floor_heater_id)
        self.area = area

    def _get_supported_epcs(self) -> list[int]:
        return sorted(set(self._COMMON_GET_EPCS + FLOOR_HEATER_VARIANT_GET_EPCS[floor_heater_variant()]))

    def _get_settable_epcs(self) -> list[int]:
        return [0x80] + FLOOR_HEATER_VARIANT_SET_EPCS[floor_heater_variant()]

    def get_property(self, epc: int) -> Optional[bytes]:
        a = self.area

        # Settings 優先プロパティ (0x8A: Maker Code, 0x83: Identification Number)
        if epc in (0x8A, 0x83):
            return super().get_property(epc)

        # プロパティマップ (型で変わるので、仕様どおりの記述形式で作る)
        if epc == 0x9D:
            return _encode_property_map([0x80])
        elif epc == 0x9E:
            return _encode_property_map(self._get_settable_epcs())
        elif epc == 0x9F:
            return _encode_property_map(self._get_supported_epcs())

        # 型に無いプロパティは返さない (SNA)
        if epc not in self._get_supported_epcs():
            return None

        if epc == 0x80:  # 動作状態
            return b'\x30' if a.is_running else b'\x31'
        elif epc == 0xD1:  # 温度設定2設定可能最大レベル (リンナイ形式 0x31〜0x3F)
            return bytes([FLOOR_HEATER_LEVEL_OFFSET + floor_heater_max_level()])
        elif epc == 0xE0:  # 温度設定1 [°C]
            return bytes([a.e0_temperature])
        elif epc == 0xE1:  # 温度設定2 (レベル)
            return bytes([a.e1_level])
        elif epc == 0xE2:  # 室内温度計測値 [°C] (signed)
            return struct.pack(">b", max(-127, min(125, a.room_temperature)))

        if epc in FLOOR_HEATER_STATIC_PROPS:
            return FLOOR_HEATER_STATIC_PROPS[epc]

        return super().get_property(epc)

    def set_property(self, epc: int, data: bytes) -> bool:
        a = self.area
        if epc not in self._get_settable_epcs() or len(data) != 1:
            return False
        v = data[0]
        if epc == 0x80:  # 動作状態
            if v == 0x30:
                a.is_running = True
                return True
            if v == 0x31:
                a.is_running = False
                return True
        elif epc == 0xE1:  # 温度設定2 (レベル)
            if v == FLOOR_HEATER_AUTO:
                a.e1_level = v
                return True
            level = v - FLOOR_HEATER_LEVEL_OFFSET
            if FLOOR_HEATER_LEVEL_MIN <= level <= FLOOR_HEATER_LEVEL_MAX:
                # 上限を超える値は上限に丸める (コロナの実機は 10 を送ると 9 になる)
                a.e1_level = FLOOR_HEATER_LEVEL_OFFSET + min(level, floor_heater_max_level())
                return True
        elif epc == 0xE0:  # 温度設定1 [°C]
            if v == FLOOR_HEATER_AUTO or 0 <= v <= FLOOR_HEATER_CELSIUS_MAX:
                a.e0_temperature = v
                return True
        return False


class FuelCellAdapter(BaseAdapter):
    def __init__(self, device: FuelCell, instant_wh: InstantWaterHeater = None):
        super().__init__(settings.echonet.fuel_cell_id)
        self.device = device
        self.instant_wh = instant_wh

    def _get_supported_epcs(self) -> list[int]:
        base = super()._get_supported_epcs()
        dynamic_epcs = [0x80, 0xCB, 0xC4, 0xC5]
        static_epcs = list(FUEL_CELL_STATIC_PROPS.keys())
        return sorted(list(set(base + dynamic_epcs + static_epcs)))

    def get_property(self, epc: int) -> Optional[bytes]:
        d = self.device

        # 1. Dynamic values
        if epc == 0x80:
            return b'\x30' if d.is_running else b'\x31'

        elif epc == 0xCB:  # 発電動作状態 (Power generation status) - 瞬間式給湯器の0xD0に追随
            if self.instant_wh is not None:
                return bytes([self.instant_wh.e4_bath_reheating])
            return bytes([d.power_generation_setting])

        elif epc == 0xC4:  # 瞬時発電電力計測値 (W) - unsigned 16bit
            val = int(d.instant_generation_power)
            return struct.pack(">H", min(val, 0xFFFF))

        elif epc == 0xC5:  # 積算発電電力量計測値 (Wh) - unsigned 32bit
            val = int(d.cumulative_generation_wh)
            return struct.pack(">L", min(val, 0xFFFFFFFF))

        # 2. Force settings for Maker Code and ID
        if epc == 0x8A or epc == 0x83:
            return super().get_property(epc)

        # 3. Static properties
        if epc in FUEL_CELL_STATIC_PROPS:
            return FUEL_CELL_STATIC_PROPS[epc]

        return super().get_property(epc)

    def set_property(self, epc: int, data: bytes) -> bool:
        d = self.device
        if epc == 0x80:
            if data == b'\x30':
                d.is_running = True
            elif data == b'\x31':
                d.is_running = False
            return True
        return super().set_property(epc, data)

class DistributionBoardAdapter(BaseAdapter):
    """分電盤メータリング (0x0287) アダプター

    主幹: スマートメーター (売電/買電)
    CH1: エコキュート (電気温水器)
    CH2: エアコン (全台の合計)
    CH3: その他負荷 (シナリオの load_w)
    CH4: 床暖房 (全エリアの合計)
    CH5-CH8: 未使用 (ゼロ)
    """

    def __init__(self, device: DistributionBoard,
                 smart_meter: SmartMeter = None,
                 water_heater: ElectricWaterHeater = None,
                 air_conditioner: "AirConditioner | list[AirConditioner]" = None,
                 floor_heater: FloorHeater = None):
        super().__init__(settings.echonet.distribution_board_id)
        self.device = device
        self.smart_meter = smart_meter
        self.water_heater = water_heater
        # エアコンは 1 台でもリスト (全台) でも受ける。CH2 には合計を出す
        if air_conditioner is None:
            self.air_conditioners = []
        elif isinstance(air_conditioner, AirConditioner):
            self.air_conditioners = [air_conditioner]
        else:
            self.air_conditioners = air_conditioner  # engine のリストをそのまま参照 (台数の変更も反映)
        self.floor_heater = floor_heater

    def _get_supported_epcs(self) -> list[int]:
        base = super()._get_supported_epcs()
        # 動的 EPC (静的テーブルに含まれないもの)
        dynamic_epcs = [0xB3, 0xB7, 0xC0, 0xC1, 0xC6, 0xC7]
        static_epcs = list(DISTRIBUTION_BOARD_STATIC_PROPS.keys())
        return sorted(list(set(base + dynamic_epcs + static_epcs)))

    def _get_wh_cumulative_unit(self) -> int:
        """エコキュートの積算消費電力量を 0.01kWh 単位に変換 (Wh -> 0.01kWh = ÷10)"""
        if self.water_heater:
            return int(self.water_heater.cumulative_power_wh / 10.0)
        return 0

    def _get_ac_cumulative_unit(self) -> int:
        """エアコン (全台) の積算消費電力量を 0.01kWh 単位に変換 (Wh -> 0.01kWh = ÷10)"""
        return int(sum(ac.cumulative_power_wh for ac in self.air_conditioners) / 10.0)

    def _get_wh_instant_power(self) -> int:
        """エコキュートの瞬時消費電力 (W)"""
        if self.water_heater and self.water_heater.is_heating:
            return int(self.water_heater.heating_power_w)
        return 0

    def _get_ac_instant_power(self) -> int:
        """エアコン (全台) の瞬時消費電力 (W)"""
        return int(sum(ac.instant_power_w for ac in self.air_conditioners))

    def _get_fh_cumulative_unit(self) -> int:
        """床暖房の積算消費電力量を 0.01kWh 単位に変換 (Wh -> 0.01kWh = ÷10)"""
        if self.floor_heater:
            return int(self.floor_heater.cumulative_power_wh / 10.0)
        return 0

    def _get_fh_instant_power(self) -> int:
        """床暖房の瞬時消費電力 (W)"""
        if self.floor_heater:
            return int(self.floor_heater.instant_power_w)
        return 0

    def _get_load_cumulative_unit(self) -> int:
        """その他負荷の積算消費電力量を 0.01kWh 単位に変換 (Wh -> 0.01kWh = ÷10)"""
        return int(self.device.cumulative_load_wh / 10.0)

    def _get_load_instant_power(self) -> int:
        """その他負荷の瞬時消費電力 (W)"""
        return int(self.device.instant_load_w)

    def get_property(self, epc: int) -> Optional[bytes]:
        d = self.device
        sm = self.smart_meter

        # Settings 優先プロパティ (0x8A: Maker Code, 0x83: Identification Number)
        if epc in (0x8A, 0x83):
            return super().get_property(epc)

        # --- 動的プロパティ ---

        if epc == 0x80:  # 動作状態
            return b'\x30' if d.is_running else b'\x31'

        # === 主幹プロパティ (スマートメーター連動) ===

        elif epc == 0xC0:  # 主幹 積算電力量 (正方向=買電) [0.01kWh単位, unsigned 32bit]
            if sm:
                val = int(sm.cumulative_power_buy_kwh * 100)  # kWh -> 0.01kWh
            else:
                val = 0
            return struct.pack('>L', min(val, 0xFFFFFFFF))

        elif epc == 0xC1:  # 主幹 積算電力量 (逆方向=売電) [0.01kWh単位, unsigned 32bit]
            if sm:
                val = int(sm.cumulative_power_sell_kwh * 100)  # kWh -> 0.01kWh
            else:
                val = 0
            return struct.pack('>L', min(val, 0xFFFFFFFF))

        elif epc == 0xC6:  # 主幹 瞬時電力 [W, signed 32bit]
            if sm:
                val = int(sm.instant_current_power)
            else:
                val = 0
            return struct.pack('>i', val)

        elif epc == 0xC7:  # 主幹 瞬時電流 [0.1A, signed 16bit × 2 (R相, T相)]
            if sm:
                # 簡易計算: I = P / V, R/T相に均等分配
                # 電圧は C8 固定値 (R: 104.1V, T: 103.8V) から概算100Vとする
                p = sm.instant_current_power
                i_01a = int(abs(p) / 100.0 * 10)  # 0.1A単位
                if p < 0:
                    i_01a = -i_01a
                # R相とT相に均等分配
                i_r = i_01a // 2
                i_t = i_01a - i_r
            else:
                i_r, i_t = 0, 0
            return struct.pack('>hh', i_r, i_t)

        # === チャンネルリストプロパティ ===

        elif epc == 0xB3:  # 積算電力量リスト (simplex) [ch1-8, 各 unsigned 32bit, 0.01kWh]
            data = bytearray([0x01, 0x08])  # start=1, end=8
            ch_values = [
                self._get_wh_cumulative_unit(),    # ch1: エコキュート
                self._get_ac_cumulative_unit(),    # ch2: エアコン
                self._get_load_cumulative_unit(),  # ch3: その他負荷
                self._get_fh_cumulative_unit(),    # ch4: 床暖房
                0, 0, 0, 0,                        # ch5-8: 未使用
            ]
            for v in ch_values:
                data.extend(struct.pack('>L', min(max(0, v), 0xFFFFFFFF)))
            return bytes(data)

        elif epc == 0xB7:  # 瞬時電力リスト (simplex) [ch1-8, 各 signed 32bit, W]
            data = bytearray([0x01, 0x08])  # start=1, end=8
            ch_values = [
                self._get_wh_instant_power(),    # ch1: エコキュート
                self._get_ac_instant_power(),    # ch2: エアコン
                self._get_load_instant_power(),  # ch3: その他負荷
                self._get_fh_instant_power(),    # ch4: 床暖房
                0, 0, 0, 0,                      # ch5-8: 未使用
            ]
            for v in ch_values:
                data.extend(struct.pack('>i', v))
            return bytes(data)

        # === チャンネル別累積プロパティ (0xD0-0xD7) ===
        # 各 8 bytes: 4B normal(買電方向) + 4B reverse(売電方向)

        elif epc == 0xD0:  # ch1: エコキュート
            val = self._get_wh_cumulative_unit()
            return struct.pack('>LL', min(val, 0xFFFFFFFF), 0)

        elif epc == 0xD1:  # ch2: エアコン
            val = self._get_ac_cumulative_unit()
            return struct.pack('>LL', min(val, 0xFFFFFFFF), 0)

        elif epc == 0xD2:  # ch3: その他負荷
            val = self._get_load_cumulative_unit()
            return struct.pack('>LL', min(val, 0xFFFFFFFF), 0)

        elif epc == 0xD3:  # ch4: 床暖房
            val = self._get_fh_cumulative_unit()
            return struct.pack('>LL', min(val, 0xFFFFFFFF), 0)

        # ch5-ch8 (0xD4-0xD7): 静的テーブルの全ゼロ値がそのまま返る

        # --- 静的プロパティ ---
        if epc in DISTRIBUTION_BOARD_STATIC_PROPS:
            return DISTRIBUTION_BOARD_STATIC_PROPS[epc]

        return super().get_property(epc)

    def set_property(self, epc: int, data: bytes) -> bool:
        if epc == 0x80:
            if data == b'\x30':
                self.device.is_running = True
            elif data == b'\x31':
                self.device.is_running = False
            return True
        return super().set_property(epc, data)
