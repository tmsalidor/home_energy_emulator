import yaml
import os
from pydantic_settings import BaseSettings
from pydantic import BaseModel
from typing import Optional

_USER_CONFIG_PATH = "config/user_settings.yaml"

def _deep_update(d: dict, u: dict) -> dict:
    for k, v in u.items():
        if isinstance(v, dict):
            d[k] = _deep_update(d.get(k, {}), v)
        else:
            d[k] = v
    return d

class SystemSettings(BaseModel):
    log_level: str = "INFO"

class BRouteCredential(BaseModel):
    """2 本目以降の Wi-SUN ドングルの B ルート認証 ID・パスワード。空なら 1 本目と同じ"""
    id: str = ""
    password: str = ""

class CommunicationSettings(BaseModel):
    wi_sun_device: str = "/dev/ttyUSB0"  # 見つからないときは /dev/serial/by-id, ttyUSB*, ttyACM* から探す
    # Wi-SUN ドングルの種類: auto (自動判別) / skstack_a1 (TESSERA, BP35A1) / bp35c0 (RS-WSUHA-P)
    wi_sun_dongle: str = "auto"
    echonet_port: int = 3610
    # Wi-SUN B-Route Settings
    b_route_id: str = "00112233445566778899AABBCCDDEEFF"
    b_route_password: str = "0123456789AB"
    wi_sun_channel: Optional[str] = None # Auto or specific channel
    # wi_sun_device (1 本目) 以外につながっている Wi-SUN ドングルも使う (最大 4 本)。
    # ドングル 1 本 = スマートメーター 1 台 (別ノード)。計測値はどれも同じ
    wi_sun_use_all_dongles: bool = True
    # 2 本目・3 本目・4 本目の B ルート認証。足りない分・空の項目は 1 本目と同じ
    b_route_extra: list[BRouteCredential] = []

class EchonetSettings(BaseModel):
    # Common
    maker_code: str = "000106" # 3 bytes hex

    # Identification Numbers
    node_profile_id: str = "FE00000000000000000000000000000000"
    wifi_devices: list[str] = ["solar", "battery", "fuel_cell"] # Default enabled devices
    solar_id: str        = "FE00000000000000000000000000000200"
    battery_id: str      = "FE00000000000000000000000000000300"
    water_heater_id: str = "FE00000000000000000000000000000400"
    smart_meter_id: str  = "FE00000000000000000000000000000100"

    # Device Specific Defaults
    battery_rated_capacity_wh: float = 14000.0
    battery_charge_power_w: float = 1000.0
    battery_discharge_power_w: float = 1000.0
    water_heater_tank_capacity: int = 400
    water_heater_power_w: float = 1200.0
    # 瞬時消費電力 (0x84) に応答するか。False にすると 0x84 を持たない機種として、
    # 積算消費電力量 (0x85) だけで消費電力を伝える
    water_heater_instant_power: bool = True
    # V2H (Electric Vehicle Charger/Discharger 0x027E)
    v2h_id: str = "FE00000000000000000000000000000500"
    v2h_battery_capacity_wh: float = 50000.0
    v2h_charge_power_w: float = 3000.0
    v2h_discharge_power_w: float = 3000.0
    # Air Conditioner (0x0130)
    ac_id: str = "FE00000000000000000000000000000600"
    ac_power_w: float = 500.0  # 自動/冷房/暖房/除湿 共通消費電力 (W)
    # 台数 1〜4 (0x013001〜0x013004)。1 台目は ac_id、2 台目以降は ac_id の末尾を 1 ずつ足した値を 0x83 に返す
    ac_count: int = 1
    # Instantaneous Water Heater (0x0272)
    instant_water_heater_id: str = "FE00000000000000000000000000000700"
    # Fuel Cell (0x027C)
    fuel_cell_id: str = "FE00000000000000000000000000000800"
    fuel_cell_rated_power_w: float = 700.0
    # Distribution Board Metering (0x0287)
    distribution_board_id: str = "FE00000000000000000000000000000900"
    # Floor Heater (0x027B)。1 エリア = 1 instance、どのエリアも同じ 0x83 を返す
    floor_heater_id: str = "FE00000000000000000000000000000A00"
    floor_heater_areas: int = 2          # エリア数 1〜6
    floor_heater_variant: str = "rinnai" # rinnai / no_d1 / celsius (floor_heater_consts.py)
    floor_heater_max_level: int = 9      # E1 の上限。rinnai は D1 で返す、no_d1 は丸めに使う
    floor_heater_area_power_w: float = 400.0  # 運転中の 1 エリアの消費電力 (W)

class SimulationSettings(BaseModel):
    update_interval_sec: float = 1.0
    scenario_file: str = "data/scenarios/default_scenario.csv"
    weather_mode: str = "auto" # "auto" or "manual"
    manual_weather: str = "sunny" # "sunny", "cloudy", "rainy"
    latitude: float = 35.465786  # Default: Yokohama Station
    longitude: float = 139.622313

class Settings(BaseSettings):
    system: SystemSettings = SystemSettings()
    communication: CommunicationSettings = CommunicationSettings()
    echonet: EchonetSettings = EchonetSettings()
    simulation: SimulationSettings = SimulationSettings()

    @classmethod
    def load_from_yaml(cls, default_path: str = "config/default_config.yaml") -> "Settings":
        # Start with internal defaults (Pydantic fields)
        # Note: If default_config.yaml exists, we should load it.

        final_data = {}

        # 1. Load Defaults from YAML
        if os.path.exists(default_path):
            try:
                with open(default_path, 'r', encoding='utf-8') as f:
                    default_data = yaml.safe_load(f) or {}
                    final_data.update(default_data)
                    # print(f"DEBUG: Loaded default settings from {default_path}")
            except Exception as e:
                print(f"Failed to load default settings: {e}")
        else:
            print(f"Warning: Default config not found at {default_path}")

        # 2. Override with User Settings
        user_path = "config/user_settings.yaml"
        if os.path.exists(user_path):
            try:
                with open(user_path, 'r', encoding='utf-8') as f:
                    user_data = yaml.safe_load(f) or {}

                    _deep_update(final_data, user_data)
                    # print(f"DEBUG: Loaded user settings from {user_path}")
            except Exception as e:
                print(f"Failed to load user settings: {e}")
                pass

        # 3. Create Instance (Pydantic will treat dict keys as fields, missing keys use class defaults)
        # We need to handle nested models. Pydantic accepts nested dicts.
        return cls(**final_data)

    def save_to_yaml(self):
        # Save current state to user_settings.yaml
        try:
            with open(_USER_CONFIG_PATH, 'w', encoding='utf-8') as f:
                # Pydantic v2 use model_dump
                yaml.dump(self.model_dump(), f, default_flow_style=False)
        except Exception as e:
            print(f"Failed to save settings: {e}")

# Global settings instance
settings = Settings.load_from_yaml()
