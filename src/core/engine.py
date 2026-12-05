import time
import logging
from .models import SmartMeter, Solar, Battery, DeviceType, ElectricWaterHeater, V2H, AirConditioner, InstantWaterHeater, FuelCell, DistributionBoard, FloorHeater
from .floor_heater_consts import FLOOR_HEATER_AREAS_MAX
from .aircon_consts import AIRCON_COUNT_MAX
from src.services.weather_service import weather_service

logger = logging.getLogger(__name__)

from .battery_consts import BATTERY_STATIC_PROPS
from .water_heater_consts import WATER_HEATER_STATIC_PROPS
from .fuel_cell_consts import FUEL_CELL_STATIC_PROPS
import struct
from src.config.settings import settings

class SimulationEngine:
    def __init__(self):
        # Initialize devices with default IDs
        self.smart_meter = SmartMeter(device_id="sm_01")
        self.solar = Solar(device_id="sol_01")
        self.battery = Battery(device_id="bat_01")
        self.water_heater = ElectricWaterHeater(device_id="wh_01")
        self.instant_water_heater = InstantWaterHeater(device_id="iwh_01")
        self.v2h = V2H(device_id="v2h_01")
        # エアコンは 1〜4 台。1 台目 (air_conditioners[0]) は air_conditioner でも参照できる
        self.air_conditioners: list[AirConditioner] = [AirConditioner(device_id="ac_01")]
        self.resize_aircons(self.aircon_count())
        self.fuel_cell = FuelCell(device_id="fc_01")
        self.distribution_board = DistributionBoard(device_id="db_01")
        self.floor_heater = FloorHeater()
        self.floor_heater.resize(self.floor_heater_area_count())

        # Simulation State
        self.current_load_w: float = 500.0  # Base household load
        self.last_update_time: float = time.time()

        # Scenario Data
        self.use_scenario = True
        self.scenario_data = [] # List of {'time_sec': int, 'load': float, 'solar': float}
        # settings からシナリオファイルを読み込む
        try:
            _scenario_path = settings.simulation.scenario_file
        except Exception:
            _scenario_path = "data/scenarios/default_scenario.csv"
        self._load_scenario(_scenario_path)

        # Initialize properties from settings and consts
        self._init_device_settings()

        self._init_fuel_cell_settings()

        logger.info("Simulation Engine Initialized")

    def _init_device_settings(self):
        """設定ファイル(settings.yaml)や固定プロパティから各デバイスの初期値を設定する"""
        if 0xD0 in BATTERY_STATIC_PROPS:
            try:
                # 0xD0: Rated Electric Energy (4 bytes big endian Wh)
                data = BATTERY_STATIC_PROPS[0xD0]
                val = struct.unpack(">L", data)[0]
                self.battery.rated_capacity_wh = float(val)
                logger.info(f"Battery Rated Capacity initialized from property 0xD0: {val} Wh")
            except Exception as e:
                logger.error(f"Failed to parse Battery Property 0xD0: {e}")

        # Settings の値で上書き（Settings が 0 でなければ優先）
        try:
            cap = settings.echonet.battery_rated_capacity_wh
            if cap > 0:
                self.battery.rated_capacity_wh = cap
                logger.info(f"Battery Rated Capacity overridden by Settings: {cap} Wh")
            charge_w = settings.echonet.battery_charge_power_w
            if charge_w > 0:
                self.battery.max_charge_power_w = charge_w
                logger.info(f"Battery Charge Power set from Settings: {charge_w} W")
            discharge_w = settings.echonet.battery_discharge_power_w
            if discharge_w > 0:
                self.battery.max_discharge_power_w = discharge_w
                logger.info(f"Battery Discharge Power set from Settings: {discharge_w} W")
        except Exception as e:
            logger.error(f"Failed to load Battery settings: {e}")

        # Initialize Water Heater Properties
        # 1. Tank Capacity from Settings
        try:
            self.water_heater.tank_capacity = settings.echonet.water_heater_tank_capacity
            self.water_heater.heating_power_w = settings.echonet.water_heater_power_w
            logger.info(f"Water Heater configured: Cap={self.water_heater.tank_capacity}L, Power={self.water_heater.heating_power_w}W")
        except Exception as e:
            logger.error(f"Failed to load Water Heater settings: {e}")

        # 2. Remaining Hot Water = Half of Tank Capacity (User Request)
        self.water_heater.remaining_hot_water = float(self.water_heater.tank_capacity) / 2.0
        logger.info(f"Water Heater Remaining Hot Water initialized to half capacity: {self.water_heater.remaining_hot_water}L")

        # Initialize V2H Properties from Settings
        try:
            self.v2h.battery_capacity_wh = settings.echonet.v2h_battery_capacity_wh
            self.v2h.charge_power_w = settings.echonet.v2h_charge_power_w
            self.v2h.discharge_power_w = settings.echonet.v2h_discharge_power_w
            # 初期残容量 = 車載電池放電可能容量の50%
            self.v2h.remaining_capacity_wh = self.v2h.battery_capacity_wh * 0.5
            logger.info(f"V2H configured: Cap={self.v2h.battery_capacity_wh}Wh, "
                        f"Remain={self.v2h.remaining_capacity_wh}Wh, "
                        f"ChargePow={self.v2h.charge_power_w}W, DischargePow={self.v2h.discharge_power_w}W")
        except Exception as e:
            logger.error(f"Failed to load V2H settings: {e}")

    def _init_fuel_cell_settings(self):
        """燃料電池の初期値をconstsとsettingsから設定する"""
        # 1. 定格発電出力 (0xC2) を consts から読み込む
        if 0xC2 in FUEL_CELL_STATIC_PROPS:
            try:
                data = FUEL_CELL_STATIC_PROPS[0xC2]
                val = struct.unpack(">H", data)[0]
                self.fuel_cell.rated_power_w = float(val)
                logger.info(f"Fuel Cell rated power initialized from 0xC2: {val} W")
            except Exception as e:
                logger.error(f"Failed to parse Fuel Cell 0xC2: {e}")

        # 2. 系統連系状態 (0xD0) を consts から読み込む
        if 0xD0 in FUEL_CELL_STATIC_PROPS:
            try:
                val = FUEL_CELL_STATIC_PROPS[0xD0][0]
                self.fuel_cell.system_interconnection_status = val
                logger.info(f"Fuel Cell system interconnection status from 0xD0: 0x{val:02X}")
            except Exception as e:
                logger.error(f"Failed to parse Fuel Cell 0xD0: {e}")

        # 3. settings で上書き
        try:
            pw = settings.echonet.fuel_cell_rated_power_w
            if pw > 0:
                self.fuel_cell.rated_power_w = pw
                logger.info(f"Fuel Cell rated power overridden by settings: {pw} W")
        except Exception as e:
            logger.error(f"Failed to load Fuel Cell settings: {e}")

    def _load_scenario(self, filepath: str):
        import csv
        import os
        if not os.path.exists(filepath):
            logger.warning(f"Scenario file not found: {filepath}")
            return

        try:
            with open(filepath, 'r') as f:
                reader = csv.DictReader(f)
                for row in reader:
                    # Parse time HH:MM -> seconds from midnight
                    hh, mm = map(int, row['time'].split(':'))
                    t_sec = hh * 3600 + mm * 60
                    self.scenario_data.append({
                        'time_sec': t_sec,
                        'load': float(row['load_w']),
                        'solar': float(row['solar_w'])
                    })
            self.scenario_data.sort(key=lambda x: x['time_sec'])
            logger.info(f"Loaded {len(self.scenario_data)} scenario points")
        except Exception as e:
            logger.error(f"Failed to load scenario: {e}")

    def switch_scenario(self, filepath: str):
        """実行するシナリオを切り替える。再起動不要でエンジンに即時反映される。"""
        self.scenario_data = []
        self._load_scenario(filepath)
        logger.info(f"Scenario switched to: {filepath}")

    def _get_current_scenario_values(self):
        if not self.scenario_data:
            return 500.0, 0.0 # Default fallback

        # Get current time of day in seconds
        now_struct = time.localtime()
        current_sec = now_struct.tm_hour * 3600 + now_struct.tm_min * 60 + now_struct.tm_sec

        # Find interval
        prev_point = self.scenario_data[-1]
        next_point = self.scenario_data[0]

        for point in self.scenario_data:
            if point['time_sec'] > current_sec:
                next_point = point
                break
            prev_point = point

        # Linear Interpolation
        t1 = prev_point['time_sec']
        t2 = next_point['time_sec']

        if t1 == t2: return prev_point['load'], prev_point['solar']

        # Wrap around midnight case
        if t2 < t1:
             # e.g. t1=23:00 (82800), t2=06:00 (21600). current=02:00 (7200).
             # Shift t2 and current by +24h for calculation
             t2 += 86400
             if current_sec < t1: current_sec += 86400

        ratio = (current_sec - t1) / (t2 - t1)
        ratio = max(0.0, min(1.0, ratio))

        load = prev_point['load'] + (next_point['load'] - prev_point['load']) * ratio
        solar = prev_point['solar'] + (next_point['solar'] - prev_point['solar']) * ratio

        return load, solar

    def update_simulation(self):
        """
        Periodic update function to calculate power balance and update device states.
        Should be called every ~1 second.
        """
        now = time.time()
        dt = now - self.last_update_time
        self.last_update_time = now

        if self.use_scenario:
            s_load, s_solar = self._get_current_scenario_values()
            # Override only if not manually overridden?
            # For emulator, scenario usually drives unless manual override.
            # Let's overwrite for now, manual controls effectively offset or disable scenario logic?
            # Or simple: Scenario drives base values.
            self.current_load_w = s_load
            
            factor = weather_service.get_solar_factor(
                settings.simulation.weather_mode,
                settings.simulation.manual_weather,
                settings.simulation.latitude,
                settings.simulation.longitude
            )
            self.solar.instant_generation_power = s_solar * factor

        # 1. Update Battery State (SOC Logic)
        self._update_battery(dt)

        # 1.5 Update Water Heater State
        self._update_water_heater(dt)

        # 1.7 Update V2H State
        self._update_v2h(dt)

        # 1.9 Update Air Conditioner State
        self._update_aircon(dt)

        # 1.95 Update Floor Heater State
        self._update_floor_heater(dt)

        # 2. Update Grid Power (Power Balance Formula)
        # Formula: P_grid = (P_load + P_charge) - (P_solar + P_discharge)

        p_load = self.current_load_w
        p_charge = self.battery.instant_charge_power if self.battery.is_charging else 0.0
        p_discharge = self.battery.instant_discharge_power if self.battery.is_discharging else 0.0
        p_solar = self.solar.instant_generation_power

        # Guard: Solar power cannot be negative
        if p_solar < 0: p_solar = 0

        # Water Heater Load
        p_wh = self.water_heater.heating_power_w if self.water_heater.is_heating else 0.0

        # V2H Load / Discharge
        p_v2h_charge = self.v2h.current_charge_w
        p_v2h_discharge = self.v2h.current_discharge_w

        # Air Conditioner Load
        p_ac = self.aircon_instant_power_w

        # Floor Heater Load (全エリアの合計)。燃料電池・主幹の計算ではエアコンと同じ「その他の家電」に含める
        p_ac += self.floor_heater.instant_power_w

        # 2.0 Update Fuel Cell (depends on current load balance)
        self._update_fuel_cell(dt, p_load, p_charge, p_wh, p_v2h_charge, p_ac,
                               p_solar, p_discharge, p_v2h_discharge)
        p_fuel_cell = self.fuel_cell.instant_generation_power

        p_grid = (p_load + p_charge + p_wh + p_v2h_charge + p_ac) - (p_solar + p_discharge + p_v2h_discharge + p_fuel_cell)

        self.smart_meter.instant_current_power = p_grid

        # 3. Update Cumulative Values (Integration)
        # W * s / 3600 / 1000 = kWh
        kwh_increment_factor = dt / 3600.0 / 1000.0

        if p_grid > 0:
            self.smart_meter.cumulative_power_buy_kwh += p_grid * kwh_increment_factor
        else:
            self.smart_meter.cumulative_power_sell_kwh += abs(p_grid) * kwh_increment_factor

        self.solar.cumulative_generation_kwh += p_solar * kwh_increment_factor

        # CH3: その他負荷 (シナリオの load_w) の積算・瞬時値を分電盤に反映
        self.distribution_board.instant_load_w = p_load
        self.distribution_board.cumulative_load_wh += p_load * (dt / 3600.0)

    def _update_battery(self, dt: float):
        """
        Handle battery SOC and guards.
        """
        bat = self.battery

        # SOC Guard Logic
        if bat.soc >= 100.0:
            if bat.is_charging:
                logger.info("Battery fully charged. Stopping charge.")
                bat.operation_mode = 0x44
                bat.is_charging = False
                bat.instant_charge_power = 0.0

        if bat.soc <= 0.0:
            if bat.is_discharging:
                logger.info("Battery empty. Stopping discharge.")
                bat.operation_mode = 0x44
                bat.is_discharging = False
                bat.instant_discharge_power = 0.0

        # Calculate Energy Flow
        # Wh change
        energy_delta_wh = 0.0
        if bat.is_charging:
            wh_step = bat.instant_charge_power * (dt / 3600.0)
            energy_delta_wh += wh_step
            bat.cumulative_charge_wh += wh_step
        if bat.is_discharging:
            wh_step = bat.instant_discharge_power * (dt / 3600.0)
            energy_delta_wh -= wh_step
            bat.cumulative_discharge_wh += wh_step

        # Update SOC
        # soc_delta = (Wh change / Capacity) * 100
        if bat.rated_capacity_wh > 0:
            soc_delta = (energy_delta_wh / bat.rated_capacity_wh) * 100.0
            bat.soc += soc_delta

        # Clamp SOC
        bat.soc = max(0.0, min(100.0, bat.soc))

    def _update_water_heater(self, dt: float):
        """
        Handle Water Heater Logic
        """
        wh = self.water_heater
        if not wh.is_running:
            return

        # Decrease when stopped or auto (10 digit/hour)
        # Increase when heating (1 digit/minute = 60 digit/hour)

        # 0xB0 = 0x43 (Manual Stop) or 0x41 (Auto) -> Decrease 10/hour
        if wh.auto_setting == 0x43 or wh.auto_setting == 0x41:
            wh.is_heating = False
            # Decrease 10 per hour => 10/3600 per second
            decay_rate = 10.0 / 3600.0
            wh.remaining_hot_water -= decay_rate * dt

        # 0xB0 = 0x42 (Manual Start) -> Increase 1/minute
        elif wh.auto_setting == 0x42:
            wh.is_heating = True
            # Increase 60 per hour => 60/3600 per second = 1/60 per second
            fill_rate = 1.0 / 60.0
            wh.remaining_hot_water += fill_rate * dt

            # 積算消費電力量を追跡 (分電盤メータリング CH1 用)
            wh.cumulative_power_wh += wh.heating_power_w * (dt / 3600.0)

            # Stop if full
            if wh.remaining_hot_water >= wh.tank_capacity:
                wh.remaining_hot_water = float(wh.tank_capacity)
                wh.auto_setting = 0x41 # Revert to Auto
                wh.is_heating = False
                logger.info("Water Heater full. Stopping heating.")

        # Ensure bounds
        if wh.remaining_hot_water < 0:
            wh.remaining_hot_water = 0.0
        # Upper bound is tank capacity (handled above for heating, but clamp generally)
        if wh.remaining_hot_water > wh.tank_capacity:
            wh.remaining_hot_water = float(wh.tank_capacity)

    def _update_v2h(self, dt: float):
        """
        V2H (電気自動車充放電器) のシミュレーションロジック
        充電: V2Hを負荷としてグリッド計算式に加算（current_charge_wをセット）
        放電: V2Hを発電源としてグリッド計算式に加算（current_discharge_wをセット）
                放電判断は「正味ネット販電電力（太陽光/バッテリー差引後）」で判断
        """
        v2h = self.v2h
        # 前サイクルの電力値をリセット
        v2h.current_charge_w = 0.0
        v2h.current_discharge_w = 0.0

        if not v2h.is_running or not v2h.vehicle_connected:
            return

        mode = v2h.operation_mode

        if mode == 0x42:  # 充電
            # V2Hを負荷としてグリッド計算式に追加（グリッドから引く）
            charge_wh = v2h.charge_power_w * (dt / 3600.0)
            v2h.current_charge_w = v2h.charge_power_w
            v2h.remaining_capacity_wh += charge_wh
            v2h.cumulative_charge_wh += charge_wh  # 積算充電電力量を更新

            # 満充電Check
            if v2h.remaining_capacity_wh >= v2h.battery_capacity_wh:
                v2h.remaining_capacity_wh = v2h.battery_capacity_wh
                v2h.operation_mode = 0x44  # 待機
                v2h.current_charge_w = 0.0
                logger.info("V2H: Fully charged. Mode -> Standby (0x44)")

        elif mode == 0x43:  # 放電
            # 「ネット販電電力」を計算（堆键買電量）
            # 太陽光・バッテリー放電を差し引いた後の正味販電量をV2Hが不足する
            bat = self.battery
            wh = self.water_heater
            p_solar = max(0.0, self.solar.instant_generation_power)
            p_bat_discharge = bat.instant_discharge_power if bat.is_discharging else 0.0
            p_bat_charge    = bat.instant_charge_power    if bat.is_charging    else 0.0
            p_wh            = wh.heating_power_w          if wh.is_heating       else 0.0
            p_ac            = self.aircon_instant_power_w + self.floor_heater.instant_power_w  # エアコン (全台) + 床暖房

            # V2Hがない場合のネット販電電力（正=買電）
            net_grid = (self.current_load_w + p_bat_charge + p_wh + p_ac) - (p_solar + p_bat_discharge)

            # 買電量が50Wを超えている場合にのみ放電
            over_50 = net_grid - 50.0
            if over_50 > 0:
                discharge_w = min(over_50, v2h.discharge_power_w)
                discharge_wh = discharge_w * (dt / 3600.0)

                v2h.current_discharge_w = discharge_w
                v2h.remaining_capacity_wh -= discharge_wh
                v2h.cumulative_discharge_wh += discharge_wh  # 積算放電電力量を更新

                # 残量枯源Check
                if v2h.remaining_capacity_wh <= 0:
                    v2h.remaining_capacity_wh = 0.0
                    v2h.operation_mode = 0x44  # 待機
                    v2h.current_discharge_w = 0.0
                    logger.info("V2H: Battery empty. Mode -> Standby (0x44)")

        # 残容量クランプ
        v2h.remaining_capacity_wh = max(0.0, min(v2h.remaining_capacity_wh, v2h.battery_capacity_wh))

    @property
    def air_conditioner(self) -> AirConditioner:
        """1 台目のエアコン (0x013001)"""
        return self.air_conditioners[0]

    @property
    def aircon_instant_power_w(self) -> float:
        """全台のエアコンの瞬時消費電力の合計 (W)"""
        return sum(ac.instant_power_w for ac in self.air_conditioners)

    @staticmethod
    def aircon_count() -> int:
        """設定のエアコンの台数 (1〜4)"""
        try:
            n = int(settings.echonet.ac_count)
        except (TypeError, ValueError):
            n = 1
        return max(1, min(AIRCON_COUNT_MAX, n))

    def resize_aircons(self, count: int):
        """エアコンを count 台にそろえる。足す台は停止状態で作る (1 台目は残す)"""
        count = max(1, count)
        del self.air_conditioners[count:]
        while len(self.air_conditioners) < count:
            self.air_conditioners.append(
                AirConditioner(device_id=f"ac_{len(self.air_conditioners) + 1:02d}", is_running=False))

    def _get_aircon_power(self, ac: AirConditioner = None) -> float:
        """エアコン 1 台の現在の消費電力を返す (省略時は 1 台目)"""
        ac = ac or self.air_conditioner
        if not ac.is_running:
            return 0.0
        mode = ac.operation_mode
        if mode in (0x45, 0x40):  # 送風, その他
            return 50.0
        elif mode in (0x41, 0x42, 0x43, 0x44):  # 自動, 冷房, 暖房, 除湿
            return float(settings.echonet.ac_power_w)
        return 0.0

    def _update_aircon(self, dt: float):
        """全台のエアコンの消費電力を更新し積算する"""
        for ac in self.air_conditioners:
            p = self._get_aircon_power(ac)
            ac.instant_power_w = p
            ac.cumulative_power_wh += p * (dt / 3600.0)

    @staticmethod
    def floor_heater_area_count() -> int:
        """設定の床暖房のエリア数 (1〜6)"""
        return max(1, min(FLOOR_HEATER_AREAS_MAX, int(settings.echonet.floor_heater_areas)))

    def _update_floor_heater(self, dt: float):
        """床暖房の各エリアの消費電力を更新し積算する (運転中のエリアだけ 1 エリアの W を使う)。
        床暖房を公開していないとき (無効、または燃料電池と同時) は電力を 0 にする"""
        devs = settings.echonet.wifi_devices
        enabled = 'floor_heater' in devs and 'fuel_cell' not in devs
        p_area = float(settings.echonet.floor_heater_area_power_w) if enabled else 0.0
        for area in self.floor_heater.areas:
            area.instant_power_w = p_area if area.is_running else 0.0
            area.cumulative_power_wh += area.instant_power_w * (dt / 3600.0)

    def _update_fuel_cell(self, dt: float,
                          p_load: float, p_charge: float, p_wh: float,
                          p_v2h_charge: float, p_ac: float,
                          p_solar: float, p_discharge: float, p_v2h_discharge: float):
        """
        燃料電池のシミュレーションロジック

        0xCB (power_generation_setting):
          0x41: 発電動作 -> 発電する
          0x42: 発電停止 -> 発電しない

        0xD0 (system_interconnection_status):
          0x00: 逆潮流可能 -> 定格出力まで自由に発電 (余剰は売電)
          その他: 逆潮流不可 -> 自家消費分を超えて発電しない
        """
        fc = self.fuel_cell

        if not fc.is_running or fc.power_generation_setting == 0x42:
            fc.instant_generation_power = 0.0
            return

        if fc.system_interconnection_status == 0x00:
            # 逆潮流可能: 定格出力まで発電
            gen_w = fc.rated_power_w
        else:
            # 逆潮流不可: 現在の自家消費分 (燃料電池なしのネット買電量) を上限とする
            net_consumption = (p_load + p_charge + p_wh + p_v2h_charge + p_ac) - (p_solar + p_discharge + p_v2h_discharge)
            gen_w = max(0.0, min(fc.rated_power_w, net_consumption))

        fc.instant_generation_power = gen_w
        fc.cumulative_generation_wh += gen_w * (dt / 3600.0)


# Global Singleton
engine = SimulationEngine()
