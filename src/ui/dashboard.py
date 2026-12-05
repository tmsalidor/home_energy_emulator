from nicegui import ui
from src.core.engine import engine
from src.core.version import get_git_info
from src.config.settings import settings
from src.services.weather_service import weather_service
from src.core.adapters import floor_heater_variant, floor_heater_max_level
from src.core.floor_heater_consts import FLOOR_HEATER_LEVEL_OFFSET, FLOOR_HEATER_AUTO, FLOOR_HEATER_CELSIUS_MAX

def render():
    is_updating_ui = False

    with ui.column().classes('w-full items-center'):
        ui.label('Home Energy Emulator').classes('text-4xl font-bold my-4')

        with ui.row().classes('w-full justify-center gap-4'):
            # Dashboard Card
            with ui.card().classes('w-96'):
                ui.label('System Status').classes('text-xl font-bold mb-2')

                # Status Labels
                lbl_grid = ui.label().classes('text-lg')
                lbl_solar = ui.label().classes('text-lg')
                lbl_battery = ui.label().classes('text-lg')
                lbl_wh = ui.label().classes('text-lg')
                lbl_v2h = ui.label().classes('text-lg')
                lbl_ac = ui.label().classes('text-lg')
                lbl_iwh = ui.label().classes('text-lg')
                lbl_fuel_cell = ui.label().classes('text-lg')
                lbl_fh = ui.label().classes('text-lg')

                # Application Version
                ui.separator().classes('my-2')
                ui.label(get_git_info()).classes('text-xs text-gray-400 text-center w-full')
                
            # Weather Simulation Card
            with ui.card().classes('w-96'):
                ui.label('Weather Simulation').classes('text-xl font-bold mb-2')
                
                with ui.row().classes('items-center gap-4 w-full'):
                    ui.label('Mode:').classes('font-bold')
                    weather_mode_toggle = ui.toggle(['auto', 'manual'], value=settings.simulation.weather_mode, 
                                                    on_change=lambda e: (setattr(settings.simulation, 'weather_mode', e.value), settings.save_to_yaml(), update_weather_ui()))
                
                manual_weather_select = ui.select({'sunny': 'Sunny', 'cloudy': 'Cloudy', 'rainy': 'Rainy'}, 
                                                  value=settings.simulation.manual_weather, label='Manual Weather', 
                                                  on_change=lambda e: (setattr(settings.simulation, 'manual_weather', e.value), settings.save_to_yaml(), update_weather_ui())).classes('w-full')
                
                lbl_solar_factor = ui.label().classes('text-lg font-bold mt-2 text-blue-600')

        with ui.row().classes('w-full justify-center mt-4'):
            with ui.card().classes('w-full max-w-4xl p-4'):
                ui.label("Today's Scenario (Weather Adjusted)").classes('text-xl font-bold mb-2')
                scenario_chart = ui.echart({}).classes('w-full h-64')

        def _get_adjusted_scenario_chart():
            if not engine.scenario_data:
                return {}
            factors = weather_service.get_daily_factors(
                settings.simulation.weather_mode,
                settings.simulation.manual_weather,
                settings.simulation.latitude,
                settings.simulation.longitude
            )
            
            def get_interpolated_values(target_sec):
                data = engine.scenario_data
                if target_sec <= data[0]['time_sec']:
                    return data[0]['load'], data[0]['solar']
                if target_sec >= data[-1]['time_sec']:
                    return data[-1]['load'], data[-1]['solar']
                
                for i in range(len(data) - 1):
                    p1, p2 = data[i], data[i+1]
                    if p1['time_sec'] <= target_sec <= p2['time_sec']:
                        ratio = (target_sec - p1['time_sec']) / (p2['time_sec'] - p1['time_sec']) if p2['time_sec'] != p1['time_sec'] else 0
                        load = p1['load'] + (p2['load'] - p1['load']) * ratio
                        solar = p1['solar'] + (p2['solar'] - p1['solar']) * ratio
                        return load, solar
                return 0, 0

            times, loads, solars = [], [], []
            max_sec = engine.scenario_data[-1]['time_sec']
            step_sec = 300  # 5 minutes
            
            for t_sec in range(0, max_sec + step_sec, step_sec):
                if t_sec > max_sec:
                    t_sec = max_sec
                hour = (t_sec // 3600) % 24
                load, solar_base = get_interpolated_values(t_sec)
                
                times.append(f"{t_sec//3600:02d}:{(t_sec%3600)//60:02d}")
                loads.append(round(load, 1))
                solars.append(round(solar_base * factors[hour], 1))
                
            return {
                "tooltip": {"trigger": "axis"},
                "legend": {"data": ["Load (W)", "Adjusted Solar (W)"], "top": 0},
                "grid": {"left": "3%", "right": "4%", "bottom": "3%", "top": "40px", "containLabel": True},
                "xAxis": {
                    "type": "category", 
                    "boundaryGap": False, 
                    "data": times,
                    "axisLabel": {
                        "interval": 35  # 5分おきデータの場合、36ステップで3時間(i % 36 == 0で表示)
                    }
                },
                "yAxis": {"type": "value", "name": "Power (W)"},
                "series": [
                    {"name": "Load (W)", "type": "line", "smooth": False, "data": loads, "itemStyle": {"color": "#3b82f6"}},
                    {"name": "Adjusted Solar (W)", "type": "line", "smooth": False, "data": solars, "areaStyle": {"opacity": 0.3}, "itemStyle": {"color": "#10b981"}},
                ],
            }

        def update_weather_ui():
            factor = weather_service.get_solar_factor(
                settings.simulation.weather_mode, settings.simulation.manual_weather,
                settings.simulation.latitude, settings.simulation.longitude
            )
            lbl_solar_factor.set_text(f"Current Solar Factor: {factor*100:.1f} %")
            manual_weather_select.set_visibility(settings.simulation.weather_mode == 'manual')
            scenario_chart.options.clear()
            scenario_chart.options.update(_get_adjusted_scenario_chart())
            scenario_chart.update()

        # Initialize chart
        update_weather_ui()

    # Debug Controls
    with ui.row().classes('w-full justify-center mt-8'):
        with ui.card().classes('p-4'):
            ui.label('Debug Controls').classes('font-bold')

            # Scenario Control
            with ui.row().classes('items-center gap-4 w-full mb-2'):
                ui.label('Scenario:').classes('font-bold')
                scenario_sw = ui.toggle(['active', 'manual'], value='active' if getattr(engine, 'use_scenario', True) else 'manual',
                                        on_change=lambda e: setattr(engine, 'use_scenario', e.value == 'active'))

            def manual_override():
                if is_updating_ui: return
                engine.use_scenario = False
                scenario_sw.set_value('manual')

            ui.number('Load (W)', value=500, step=100,
                      on_change=lambda e: (manual_override(), setattr(engine, 'current_load_w', float(e.value or 0)))).classes('hidden')

            # --- Manual Sliders (Grouped by Class) ---

            with ui.row().classes('w-full items-start wrap gap-4'):

                # 1. Home Load Control
                with ui.card().classes('w-96 p-4'):
                    ui.label('Home Load').classes('text-lg font-bold mb-2')
                    with ui.row().classes('w-full items-center'):
                        ui.label('Power consumption:').classes('whitespace-nowrap font-bold')
                        sl_load = ui.slider(min=0, max=3000, step=10, value=500,
                                            on_change=lambda e: (manual_override(), setattr(engine, 'current_load_w', float(e.value)))
                                           ).classes('flex-grow')
                        ui.label().bind_text_from(sl_load, 'value', backward=lambda v: f"{v:.2f} W").classes('w-20 text-right')

                # 2. Solar Control
                with ui.card().classes('w-96 p-4'):
                    ui.label('Solar').classes('text-lg font-bold mb-2')
                    with ui.row().classes('w-full items-center'):
                        ui.label('Power generation:').classes('whitespace-nowrap font-bold')
                        sl_solar = ui.slider(min=0, max=5000, step=10, value=0,
                                             on_change=lambda e: (manual_override(), setattr(engine.solar, 'instant_generation_power', float(e.value)))
                                            ).classes('flex-grow')
                        ui.label().bind_text_from(sl_solar, 'value', backward=lambda v: f"{v:.2f} W").classes('w-20 text-right')

                # 3. Battery Control
                with ui.card().classes('w-96 p-4'):
                    ui.label('Battery').classes('text-lg font-bold mb-2')

                    # SOC Control
                    with ui.row().classes('w-full items-center mb-2'):
                        ui.label('SOC:').classes('whitespace-nowrap font-bold')
                        sl_soc = ui.slider(min=0, max=100, step=0.1, value=50,
                                           on_change=lambda e: (manual_override(), setattr(engine.battery, 'soc', float(e.value)))
                                          ).classes('flex-grow')
                        ui.label().bind_text_from(sl_soc, 'value', backward=lambda v: f"{v:.1f} %").classes('w-20 text-right')

                    # Power Control
                    with ui.row().classes('w-full items-center'):
                        ui.label('Power flow:').classes('whitespace-nowrap font-bold')
                        def update_battery(e):
                            if is_updating_ui: return
                            manual_override()
                            val = e.value
                            bat = engine.battery
                            if val > 0:
                                bat.is_charging = True
                                bat.is_discharging = False
                                bat.instant_charge_power = float(val)
                                bat.instant_discharge_power = 0.0
                            elif val < 0:
                                bat.is_charging = False
                                bat.is_discharging = True
                                bat.instant_charge_power = 0.0
                                bat.instant_discharge_power = abs(float(val))
                            else:
                                bat.is_charging = False
                                bat.is_discharging = False
                                bat.instant_charge_power = 0.0
                                bat.instant_discharge_power = 0.0

                        sl_bat = ui.slider(min=-3000, max=3000, step=10, value=0, on_change=update_battery).classes('flex-grow')
                        ui.label().bind_text_from(sl_bat, 'value', backward=lambda v: f"{v:.2f} W").classes('w-20 text-right')

                # 4. Water Heater Control
                with ui.card().classes('w-96 p-4'):
                    ui.label('Water Heater').classes('text-lg font-bold mb-2')

                    # Remaining Hot Water
                    with ui.row().classes('w-full items-center mb-2'):
                        ui.label('Remaining hot water amount:').classes('whitespace-nowrap font-bold')
                        def update_wh_amount(e):
                            if is_updating_ui: return
                            manual_override()
                            pct = float(e.value) / 100.0
                            engine.water_heater.remaining_hot_water = engine.water_heater.tank_capacity * pct
                        sl_wh = ui.slider(min=0, max=100, step=0.1, value=50,
                                          on_change=update_wh_amount
                                         ).classes('flex-grow')
                        ui.label().bind_text_from(sl_wh, 'value', backward=lambda v: f"{v:.1f} %").classes('w-20 text-right')

                    # Power Control
                    with ui.row().classes('w-full items-center'):
                        ui.label('Power consumption:').classes('whitespace-nowrap font-bold')

                        def update_wh_power(e):
                            if is_updating_ui: return
                            manual_override()
                            val = float(e.value)
                            wh = engine.water_heater
                            if val > 0:
                                wh.is_heating = True
                                wh.heating_power_w = val
                                wh.auto_setting = 0x42 # Manual Start
                            else:
                                wh.is_heating = False
                                wh.heating_power_w = 0.0
                                wh.auto_setting = 0x43 # Manual Stop

                        sl_wh_power = ui.slider(min=0, max=3000, step=10, value=0, on_change=update_wh_power).classes('flex-grow')
                        ui.label().bind_text_from(sl_wh_power, 'value', backward=lambda v: f"{int(v)} W").classes('w-20 text-right')

                # 5. V2H Control
                with ui.card().classes('w-96 p-4'):
                    ui.label('V2H (EV Charger/Discharger)').classes('text-lg font-bold mb-2')

                    # SOC (残容量)
                    with ui.row().classes('w-full items-center mb-2'):
                        ui.label('SOC:').classes('whitespace-nowrap font-bold')
                        def update_v2h_soc(e):
                            if is_updating_ui: return
                            manual_override()
                            v2h = engine.v2h
                            pct = float(e.value) / 100.0  # 0-100% -> 0.0-1.0
                            v2h.remaining_capacity_wh = v2h.battery_capacity_wh * pct
                        sl_v2h_soc = ui.slider(min=0, max=100, step=0.1, value=50,
                                               on_change=update_v2h_soc).classes('flex-grow')
                        ui.label().bind_text_from(sl_v2h_soc, 'value', backward=lambda v: f"{v:.1f} %").classes('w-20 text-right')

                    # 充電電力設定値 (0xEB)
                    with ui.row().classes('w-full items-center mb-2'):
                        ui.label('Charging power setting:').classes('whitespace-nowrap font-bold')
                        sl_v2h_charge = ui.slider(min=0, max=6000, step=10, value=3000,
                                                  on_change=lambda e: (manual_override(), setattr(engine.v2h, 'charge_power_w', float(e.value)))
                                                 ).classes('flex-grow')
                        ui.label().bind_text_from(sl_v2h_charge, 'value', backward=lambda v: f"{int(v)} W").classes('w-20 text-right')

                    # 放電電力設定値 (0xEC)
                    with ui.row().classes('w-full items-center'):
                        ui.label('Max discharging power setting:').classes('whitespace-nowrap font-bold')
                        sl_v2h_discharge = ui.slider(min=0, max=6000, step=10, value=3000,
                                                     on_change=lambda e: (manual_override(), setattr(engine.v2h, 'discharge_power_w', float(e.value)))
                                                    ).classes('flex-grow')
                        ui.label().bind_text_from(sl_v2h_discharge, 'value', backward=lambda v: f"{int(v)} W").classes('w-20 text-right')

                # 6. Air Conditioner Control
                with ui.card().classes('w-96 p-4'):
                    ui.label('Air Conditioner').classes('text-lg font-bold mb-2')

                    with ui.row().classes('w-full items-center'):
                        ui.label('Power consumption setting (Auto, Heat, Cool, Dehum):').classes('whitespace-nowrap font-bold')
                        sl_ac_power = ui.slider(min=0, max=3000, step=10, value=settings.echonet.ac_power_w,
                                                on_change=lambda e: (manual_override(), setattr(settings.echonet, 'ac_power_w', float(e.value)))
                                               ).classes('flex-grow')
                        ui.label().bind_text_from(sl_ac_power, 'value', backward=lambda v: f"{int(v)} W").classes('w-20 text-right')

                    # 台ごとの運転・運転モード・温度 (Remo から Set した値もここに出る)
                    ac_rows = []  # (switch, mode select, temp slider, ac)
                    ac_mode_options = {0x41: 'Auto', 0x42: 'Cool', 0x43: 'Heat', 0x44: 'Dehum', 0x45: 'Fan', 0x40: 'Other'}
                    for i, unit in enumerate(engine.air_conditioners):
                        with ui.row().classes('w-full items-center no-wrap'):
                            def update_ac_running(e, unit=unit):
                                if is_updating_ui: return
                                unit.is_running = bool(e.value)
                            sw = ui.switch(f'0x0130{i + 1:02X}', value=unit.is_running, on_change=update_ac_running)

                            def update_ac_mode(e, unit=unit):
                                if is_updating_ui or e.value is None: return
                                unit.operation_mode = int(e.value)
                            sel = ui.select(ac_mode_options, value=unit.operation_mode if unit.operation_mode in ac_mode_options else None,
                                            on_change=update_ac_mode).classes('w-24 shrink-0').props('dense')

                            def update_ac_temp(e, unit=unit):
                                if is_updating_ui: return
                                unit.temperature_setting = int(e.value)
                            sl = ui.slider(min=0, max=50, step=1, value=min(50, unit.temperature_setting),
                                           on_change=update_ac_temp).classes('flex-grow')
                            ui.label().bind_text_from(sl, 'value', backward=lambda v: f"{int(v)} °C").classes('w-12 text-right')
                            ac_rows.append((sw, sel, sl, unit))

                # 7. Instantaneous Water Heater Control
                with ui.card().classes('w-96 p-4'):
                    ui.label('Inst. Water Heater').classes('text-lg font-bold mb-2')

                    # 給湯温度設定値 (0xD1)
                    with ui.row().classes('w-full items-center mb-2'):
                        ui.label('Hot water temp (0xD1):').classes('whitespace-nowrap font-bold')
                        def update_iwh_d1(e):
                            if is_updating_ui: return
                            engine.instant_water_heater.d1_hot_water_temp = int(e.value)
                        sl_iwh_d1 = ui.slider(min=0, max=75, step=1,
                                              value=engine.instant_water_heater.d1_hot_water_temp,
                                              on_change=update_iwh_d1).classes('flex-grow')
                        ui.label().bind_text_from(sl_iwh_d1, 'value', backward=lambda v: f"{int(v)} °C").classes('w-20 text-right')

                    # 風呂温度設定値 (0xE1)
                    with ui.row().classes('w-full items-center'):
                        ui.label('Bath temp (0xE1):').classes('whitespace-nowrap font-bold')
                        def update_iwh_e1(e):
                            if is_updating_ui: return
                            engine.instant_water_heater.e1_bath_temp = int(e.value)
                        sl_iwh_e1 = ui.slider(min=0, max=60, step=1,
                                              value=engine.instant_water_heater.e1_bath_temp,
                                              on_change=update_iwh_e1).classes('flex-grow')
                        ui.label().bind_text_from(sl_iwh_e1, 'value', backward=lambda v: f"{int(v)} °C").classes('w-20 text-right')

                    # 風呂湯量設定4 (0xD4)
                    with ui.row().classes('w-full items-center'):
                        ui.label('Bath volume (0xD4):').classes('whitespace-nowrap font-bold')
                        def update_iwh_d4(e):
                            if is_updating_ui: return
                            engine.instant_water_heater.d4_bath_volume = int(e.value)
                        sl_iwh_d4 = ui.slider(min=0,
                                              max=engine.instant_water_heater.d5_bath_volume_max,
                                              step=1,
                                              value=engine.instant_water_heater.d4_bath_volume,
                                              on_change=update_iwh_d4).classes('flex-grow')
                        ui.label().bind_text_from(sl_iwh_d4, 'value', backward=lambda v: f"{int(v)}").classes('w-20 text-right')

                # 8. Fuel Cell Control
                with ui.card().classes('w-96 p-4'):
                    ui.label('Fuel Cell').classes('text-lg font-bold mb-2')

                    with ui.row().classes('w-full items-center'):
                        ui.label('Power generation:').classes('whitespace-nowrap font-bold')
                        def update_fc_power(e):
                            if is_updating_ui: return
                            manual_override()
                            engine.fuel_cell.instant_generation_power = float(e.value)
                        sl_fc_power = ui.slider(min=0, max=int(engine.fuel_cell.rated_power_w), step=10, value=0,
                                                on_change=update_fc_power).classes('flex-grow')
                        ui.label().bind_text_from(sl_fc_power, 'value', backward=lambda v: f"{int(v)} W").classes('w-20 text-right')

                # 9. Floor Heater Control (エリアごとの運転と温度。Remo から Set した値もここに出る)
                fh_rows = []  # (switch, slider, area)
                with ui.card().classes('w-96 p-4'):
                    fh_variant = floor_heater_variant()
                    fh_celsius = fh_variant == 'celsius'
                    ui.label(f'Floor Heater ({fh_variant})').classes('text-lg font-bold mb-2')

                    with ui.row().classes('w-full items-center mb-2'):
                        ui.label('Power per area:').classes('whitespace-nowrap font-bold')
                        sl_fh_power = ui.slider(min=0, max=2000, step=10, value=settings.echonet.floor_heater_area_power_w,
                                                on_change=lambda e: setattr(settings.echonet, 'floor_heater_area_power_w', float(e.value))
                                               ).classes('flex-grow')
                        ui.label().bind_text_from(sl_fh_power, 'value', backward=lambda v: f"{int(v)} W").classes('w-20 text-right')

                    for i, area in enumerate(engine.floor_heater.areas):
                        with ui.row().classes('w-full items-center'):
                            def update_fh_running(e, area=area):
                                if is_updating_ui: return
                                area.is_running = bool(e.value)
                            sw = ui.switch(f'0x027B{i + 1:02X}', value=area.is_running, on_change=update_fh_running)

                            def update_fh_temp(e, area=area):
                                if is_updating_ui: return
                                if fh_celsius:
                                    area.e0_temperature = int(e.value)
                                else:
                                    area.e1_level = FLOOR_HEATER_LEVEL_OFFSET + int(e.value)
                            if fh_celsius:
                                sl = ui.slider(min=0, max=FLOOR_HEATER_CELSIUS_MAX, step=1, value=area.e0_temperature,
                                               on_change=update_fh_temp).classes('flex-grow')
                                ui.label().bind_text_from(sl, 'value', backward=lambda v: f"{int(v)} °C").classes('w-20 text-right')
                            else:
                                sl = ui.slider(min=1, max=floor_heater_max_level(), step=1,
                                               value=max(1, min(floor_heater_max_level(), area.e1_level - FLOOR_HEATER_LEVEL_OFFSET)),
                                               on_change=update_fh_temp).classes('flex-grow')
                                ui.label().bind_text_from(sl, 'value', backward=lambda v: f"Lv {int(v)}").classes('w-20 text-right')
                            fh_rows.append((sw, sl, area))


    def update_ui():
        nonlocal is_updating_ui

        # 1. Update Labels (Display)
        # Grid Power Color: Red for Buying (pos), Green for Selling (neg)
        p_grid = engine.smart_meter.instant_current_power
        color_grid = 'text-red-500' if p_grid > 0 else 'text-green-500'
        lbl_grid.set_text(f"Grid: {p_grid:.2f} W")
        lbl_grid.classes(replace=color_grid)

        lbl_solar.set_text(f"Solar: {engine.solar.instant_generation_power:.2f} W")

        bat = engine.battery
        state_str = "Idle"
        if bat.is_charging: state_str = "Charging"
        elif bat.is_discharging: state_str = "Discharging"

        lbl_battery.set_text(f"Battery: {bat.soc:.1f}% ({state_str})")

        # 2. Update Sliders from Engine State (Scenario or Manual or ECHONET Lite)

        is_updating_ui = True
        try:
            # Load
            if hasattr(engine, 'current_load_w'):
                 sl_load.value = engine.current_load_w

            # Solar
            sl_solar.value = engine.solar.instant_generation_power

            # Battery
            bat = engine.battery
            if bat.is_charging:
                sl_bat.value = bat.instant_charge_power
            elif bat.is_discharging:
                sl_bat.value = -bat.instant_discharge_power
            else:
                sl_bat.value = 0.0

            # Battery SOC
            sl_soc.value = bat.soc

            # Water Heater
            wh = engine.water_heater
            state_wh = "Stopped"
            if wh.is_heating: state_wh = "Heating"
            wh_pct = (wh.remaining_hot_water / wh.tank_capacity * 100.0) if wh.tank_capacity > 0 else 0.0
            lbl_wh.set_text(f"Water Heater: {wh_pct:.1f}% ({state_wh})")

            sl_wh.value = (wh.remaining_hot_water / wh.tank_capacity * 100.0) if wh.tank_capacity > 0 else 0

            # Water Heater Power
            if wh.is_heating:
                sl_wh_power.value = wh.heating_power_w
            else:
                sl_wh_power.value = 0.0

            # V2H
            v2h = engine.v2h
            v2h_mode_names = {0x42: 'Charging', 0x43: 'Discharging', 0x44: 'Standby', 0x47: 'Stop'}
            v2h_conn = 'Connected' if v2h.vehicle_connected else 'Disconnected'
            v2h_mode = v2h_mode_names.get(v2h.operation_mode, f'0x{v2h.operation_mode:02X}')
            if v2h.battery_capacity_wh > 0:
                v2h_soc_pct = v2h.remaining_capacity_wh / v2h.battery_capacity_wh * 100.0
            else:
                v2h_soc_pct = 0.0
            lbl_v2h.set_text(f"V2H: {v2h_soc_pct:.1f}% ({v2h_conn}, {v2h_mode})")

            # Air Conditioner
            acs = engine.air_conditioners
            if len(acs) == 1:
                ac = acs[0]
                ac_mode_names = {0x40: 'Other', 0x41: 'Auto', 0x42: 'Cool', 0x43: 'Heat', 0x44: 'Dehum', 0x45: 'Fan'}
                ac_state = 'ON' if ac.is_running else 'OFF'
                ac_mode = ac_mode_names.get(ac.operation_mode, f'0x{ac.operation_mode:02X}')
                lbl_ac.set_text(f"AC: {ac.instant_power_w:.0f}W ({ac_state}, {ac_mode})")
            else:
                ac_on = sum(1 for ac in acs if ac.is_running)
                lbl_ac.set_text(f"AC: {engine.aircon_instant_power_w:.0f}W ({ac_on}/{len(acs)} units ON)")
            sl_ac_power.value = settings.echonet.ac_power_w
            for sw, sel, sl, unit in ac_rows:
                sw.value = unit.is_running
                if unit.operation_mode in ac_mode_options:
                    sel.value = unit.operation_mode
                if 0 <= unit.temperature_setting <= 50:
                    sl.value = unit.temperature_setting

            # Instantaneous Water Heater
            iwh = engine.instant_water_heater
            iwh_state = 'ON' if iwh.is_running else 'OFF'
            e3_mode = 'Auto' if iwh.e3_bath_auto_mode == 0x41 else 'Off'
            e4_mode = 'Reheat' if iwh.e4_bath_reheating == 0x41 else 'Off'
            lbl_iwh.set_text(f"Inst.WH: ({iwh_state}) Bath:{e3_mode} Reheat:{e4_mode}")
            sl_iwh_d1.value = iwh.d1_hot_water_temp
            sl_iwh_e1.value = iwh.e1_bath_temp
            sl_iwh_d4.value = iwh.d4_bath_volume

            # V2H スライダー更新
            sl_v2h_soc.value = v2h_soc_pct
            sl_v2h_charge.value = v2h.charge_power_w
            sl_v2h_discharge.value = v2h.discharge_power_w

            # Fuel Cell
            fc = engine.fuel_cell
            fc_setting = 'Generating' if fc.power_generation_setting == 0x41 else 'Stopped'
            fc_interconnect = {0x00: 'Grid(Rev.OK)', 0x01: 'Grid(Rev.NG)', 0x02: 'Independent'}.get(fc.system_interconnection_status, f'0x{fc.system_interconnection_status:02X}')
            lbl_fuel_cell.set_text(f"Fuel Cell: {fc.instant_generation_power:.0f}W ({fc_setting}, {fc_interconnect})")
            sl_fc_power.value = fc.instant_generation_power

            # Floor Heater
            fh = engine.floor_heater
            fh_on = sum(1 for a in fh.areas if a.is_running)
            lbl_fh.set_text(f"Floor Heater: {fh.instant_power_w:.0f}W ({fh_on}/{len(fh.areas)} areas ON)")
            sl_fh_power.value = settings.echonet.floor_heater_area_power_w
            for sw, sl, area in fh_rows:
                sw.value = area.is_running
                if fh_celsius:
                    if area.e0_temperature != FLOOR_HEATER_AUTO:
                        sl.value = area.e0_temperature
                elif area.e1_level != FLOOR_HEATER_AUTO:
                    sl.value = area.e1_level - FLOOR_HEATER_LEVEL_OFFSET
        finally:
            is_updating_ui = False

    ui.timer(0.5, update_ui)
