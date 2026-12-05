from pydantic import BaseModel, Field
from enum import Enum
from typing import Literal

class DeviceType(str, Enum):
    SMART_METER = "smart_meter"
    SOLAR = "solar"
    BATTERY = "battery"
    ELECTRIC_WATER_HEATER = "electric_water_heater"
    INSTANT_WATER_HEATER = "instant_water_heater"
    V2H = "v2h"
    AIR_CONDITIONER = "air_conditioner"
    FUEL_CELL = "fuel_cell"
    DISTRIBUTION_BOARD = "distribution_board"
    FLOOR_HEATER = "floor_heater"

class BaseDevice(BaseModel):
    device_id: str
    device_type: DeviceType
    is_running: bool = True

class SmartMeter(BaseDevice):
    device_type: Literal[DeviceType.SMART_METER] = DeviceType.SMART_METER

    # 瞬時電力計測値 (W)
    # 正: 買電 (Grid -> Home), 負: 売電 (Home -> Grid)
    instant_current_power: float = 0.0

    # 積算電力量 (kWh)
    cumulative_power_buy_kwh: float = 0.0
    cumulative_power_sell_kwh: float = 0.0

class Solar(BaseDevice):
    device_type: Literal[DeviceType.SOLAR] = DeviceType.SOLAR

    # 瞬時発電電力 (W)
    instant_generation_power: float = 0.0

    # 積算発電電力量 (kWh)
    cumulative_generation_kwh: float = 0.0

class Battery(BaseDevice):
    device_type: Literal[DeviceType.BATTERY] = DeviceType.BATTERY

    # 運転モード (簡易エミュレーション用)
    # ECHONET Liteでは詳細な設定があるが、ここではコアロジック用フラグとして管理
    is_charging: bool = False
    is_discharging: bool = False

    # 充放電電力 (W)
    # 実際の制御では指示値と現在値があるが、ここでは実行値を保持
    instant_charge_power: float = 0.0
    instant_discharge_power: float = 0.0

    # 蓄電残量 (%)
    soc: float = 50.0

    # 定格容量 (Wh)
    rated_capacity_wh: float = 10000.0

    # 充放電電力上限 (W)
    max_charge_power_w: float = 3000.0
    max_discharge_power_w: float = 3000.0

    # 積算電力量 (Wh) - 内部管理用 (ECHONET Lite 0xA8, 0xA9 対応)
    cumulative_charge_wh: float = 0.0
    cumulative_discharge_wh: float = 0.0

    # 運転モード (0xDA)
    # 0x41: 急速充電, 0x42: 充電, 0x43: 放電, 0x44: 待機, 0x46: 自動
    operation_mode: int = 0x44

class ElectricWaterHeater(BaseDevice):
    device_type: Literal[DeviceType.ELECTRIC_WATER_HEATER] = DeviceType.ELECTRIC_WATER_HEATER

    # 運転状態 (0x80)
    # BaseDevice.is_running で管理 (True=0x30, False=0x31)

    # 沸き上げ自動設定 (0xB0)
    # 0x41: 自動, 0x42: 手動沸き上げ, 0x43: 手動沸き上げ停止
    auto_setting: int = 0x41

    # 沸き上げ中状態 (0xB2)
    # 0x41: 沸き上げ中, 0x42: 非沸き上げ中
    is_heating: bool = False

    # 残湯量計測値 (0xE1)
    # 単位: 0.1L? ユーザーリクエストでは "10digit/hour" とある。
    # 生の値として保持する。
    remaining_hot_water: int = 0

    # タンク容量 (0xE2)
    # 単位: L? 生の値として保持する。
    tank_capacity: int = 370

    # 湯沸かし電力 (W)
    # 設定値
    heating_power_w: float = 1000.0

    # 風呂自動モード設定 (0xE3)
    # 0x41: 自動, 0x42: 自動解除
    e3_bath_operation_status: int = 0x42

    # 昼間沸き増し設定 (0xC0)
    # 0x41: 昼間沸き増し許可, 0x42: 昼間沸き増し禁止
    c0_operation_status: int = 0x41

    # 積算消費電力量 (Wh) - 分電盤メータリング CH1 用
    cumulative_power_wh: float = 0.0


class InstantWaterHeater(BaseDevice):
    device_type: Literal[DeviceType.INSTANT_WATER_HEATER] = DeviceType.INSTANT_WATER_HEATER

    # 風呂自動モード設定 (0xE3)
    # 0x41: 自動, 0x42: 解除
    e3_bath_auto_mode: int = 0x42

    # 風呂追い焚き動作設定 (0xE4)
    # 0x41: 動作, 0x42: 停止
    e4_bath_reheating: int = 0x42

    # 給湯温度設定値 (0xD1) [°C]
    d1_hot_water_temp: int = 45

    # 風呂温度設定値 (0xE1) [°C]
    e1_bath_temp: int = 36

    # 風呂湯量設定4 (0xD4)
    d4_bath_volume: int = 6

    # 風呂湯量設定4 設定可能最大レベル (0xD5)
    d5_bath_volume_max: int = 12


class AirConditioner(BaseDevice):
    device_type: Literal[DeviceType.AIR_CONDITIONER] = DeviceType.AIR_CONDITIONER

    # 運転モード設定 (0xB0)
    # 0x40: その他, 0x41: 自動, 0x42: 冷房, 0x43: 暖房, 0x44: 除湿, 0x45: 送風
    operation_mode: int = 0x43

    # 温度設定値 (0xB3) [°C]
    temperature_setting: int = 0x15  # 21°C

    # 風量設定 (0xA0)
    # 0x41: 自動, 0x31-0x38: 風量1-8
    air_flow_volume: int = 0x41

    # 節電動作設定 (0x8F)
    # 0x41: 節電動作中, 0x42: 非節電動作中
    power_saving_mode: int = 0x42

    # 瞬時消費電力計測値 (0x84) [W] - エンジンで計算
    instant_power_w: float = 0.0

    # 積算消費電力量計測値 (0x85) [Wh] - エンジンで積算 (0.001 kWh単位 = 1 Wh)
    cumulative_power_wh: float = 0.0


class FuelCell(BaseDevice):
    device_type: Literal[DeviceType.FUEL_CELL] = DeviceType.FUEL_CELL

    # 0xCB: 発電動作設定 (Power generation operation setting) - Settable
    # 0x41: 発電動作, 0x42: 発電停止
    power_generation_setting: int = 0x42

    # 0xD0: 系統連系状態 (System interconnection status)
    # 0x00: 逆潮流可能, 0x01: 逆潮流不可, 0x02: 独立運転
    system_interconnection_status: int = 0x02

    # 0xC4: 瞬時発電電力計測値 (W) - エンジンで計算
    instant_generation_power: float = 0.0

    # 0xC5: 積算発電電力量計測値 (Wh) - 起動時0クリア、動作中に積算
    cumulative_generation_wh: float = 0.0

    # 定格発電出力 (0xC2 から取得: 0x02BC = 700W)
    rated_power_w: float = 700.0


class V2H(BaseDevice):
    device_type: Literal[DeviceType.V2H] = DeviceType.V2H

    # 車両接続状態 (0xC7)
    # True=車両接続充放電可 (0x43), False=未接続 (0x30)
    vehicle_connected: bool = True

    # 運転モード設定 (0xDA)
    # 0x42: 充電, 0x43: 放電, 0x44: 待機, 0x47: 停止
    operation_mode: int = 0x44

    # 車載電池放電可能残容量1 (0xC2) [Wh]
    # 初期値は battery_capacity_wh の 50%（起動時に engine で設定）
    remaining_capacity_wh: float = 25000.0

    # 車載電池放電可能容量1 (0xC0) [Wh]（設定値）
    battery_capacity_wh: float = 50000.0

    # 積算電力量 (Wh) - 内部管理用 (ECHONET Lite 0xD8, 0xD6 対応)
    cumulative_charge_wh: float = 0.0
    cumulative_discharge_wh: float = 0.0

    # 充電電力設定値 (0xEB) [W]
    charge_power_w: float = 3000.0

    # 放電電力設定値 (0xEC) [W]
    discharge_power_w: float = 3000.0

    # エンジン内部計算用（グリッド計算式に使用）
    # 今サイクルの実際の充電電力 [W]（充電中のみ正値）
    current_charge_w: float = 0.0
    # 今サイクルの実際の放電電力 [W]（放電中のみ正値）
    current_discharge_w: float = 0.0


class DistributionBoard(BaseDevice):
    device_type: Literal[DeviceType.DISTRIBUTION_BOARD] = DeviceType.DISTRIBUTION_BOARD

    # フェーズ1: 全プロパティは固定値 (distribution_board_consts.py) から返す
    # フェーズ2: チャンネル別の動的データフィールドを追加予定
    cumulative_load_wh: float = 0.0   # 分電盤メータリング CH3 用 (シナリオの load_w)
    instant_load_w: float = 0.0       # 分電盤メータリング CH3 用 (瞬時値)


class FloorHeaterArea(BaseDevice):
    """床暖房の 1 エリア (0x027B の 1 instance)"""
    device_type: Literal[DeviceType.FLOOR_HEATER] = DeviceType.FLOOR_HEATER
    is_running: bool = False

    # 温度設定1 (0xE0) [°C] (0〜50, 0x41: 自動)
    e0_temperature: int = 40

    # 温度設定2 (0xE1) (0x31〜0x3F: レベル 1〜15, 0x41: 自動)
    e1_level: int = 0x35  # レベル 5

    # 室内温度計測値 (0xE2) [°C]
    room_temperature: int = 20

    # 消費電力 - エンジンで計算 (分電盤 CH4 に出す)
    instant_power_w: float = 0.0
    cumulative_power_wh: float = 0.0


class FloorHeater(BaseModel):
    """床暖房のノード。エリアを 0x027B01 から順に持つ"""
    areas: list[FloorHeaterArea] = Field(default_factory=list)

    @property
    def instant_power_w(self) -> float:
        return sum(a.instant_power_w for a in self.areas)

    @property
    def cumulative_power_wh(self) -> float:
        return sum(a.cumulative_power_wh for a in self.areas)

    def resize(self, count: int):
        """エリア数を count にそろえる (増やすときは停止状態のエリアを足す)"""
        count = max(0, count)
        del self.areas[count:]
        while len(self.areas) < count:
            self.areas.append(FloorHeaterArea(device_id=f"fh_{len(self.areas) + 1:02d}"))
