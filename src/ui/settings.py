from nicegui import ui
from src.config.settings import settings
from src.core.wisun_dongle import DONGLE_CHOICES, WISUN_DONGLE_MAX
from src.config.settings import BRouteCredential
from src.core.floor_heater_consts import FLOOR_HEATER_VARIANTS, FLOOR_HEATER_AREAS_MAX, FLOOR_HEATER_LEVEL_MAX
from src.core.aircon_consts import AIRCON_COUNT_MAX
import os

def render():
    with ui.column().classes('w-full mx-auto'):
        ui.label('Configuration').classes('text-2xl font-bold mb-4')

        # Action Buttons Row (Placed at top)
        actions_row = ui.row().classes('w-full mb-4')

        # --- Settings Container (Grid Layout or Flex) ---
        with ui.row().classes('w-full items-start wrap gap-4'):

            # 1. Wi-SUN Settings Card
            with ui.card().classes('w-96 p-4'):
                ui.label('Wi-SUN Settings').classes('text-lg font-bold mb-2')
                ui.label('Requires Restart').classes('text-xs text-red-500 mb-2')

                id_input = ui.input('B-Route ID', value=settings.communication.b_route_id,
                                    placeholder='32 chars hex').classes('w-full')
                pwd_input = ui.input('B-Route Password', value=settings.communication.b_route_password,
                                     placeholder='12 chars').classes('w-full')
                dongle_select = ui.select(DONGLE_CHOICES, label='Dongle Type (auto = 自動判別)',
                                          value=settings.communication.wi_sun_dongle
                                          if settings.communication.wi_sun_dongle in DONGLE_CHOICES else 'auto'
                                          ).classes('w-full')
                from src.core.wisun import wisun_managers

                def dongle_status_lines() -> str:
                    if len(wisun_managers) <= 1:
                        return f'検出したドングル: {wisun_managers[0].status_text}'
                    return '\n'.join(f'#{m.index + 1} {m.device_path}: {m.status_text}' for m in wisun_managers)

                dongle_status = ui.label(dongle_status_lines()).classes('text-xs text-gray-500 mt-1 whitespace-pre-line')
                ui.timer(2.0, lambda: dongle_status.set_text(dongle_status_lines()))

                use_all_chk = ui.checkbox(f'つながっている他のドングルも使う (最大 {WISUN_DONGLE_MAX} 本)',
                                          value=settings.communication.wi_sun_use_all_dongles).classes('w-full mt-2')
                ui.label('ドングル 1 本 = スマートメーター 1 台。0x83 は 2 本目以降ノード・メーターとも末尾 +1, +2, ...、'
                         '計測値はどれも同じ').classes('text-xs text-gray-500')
                extra_inputs = []
                with ui.expansion('2 本目以降の B ルート認証 (空なら 1 本目と同じ)').classes('w-full'):
                    extras = settings.communication.b_route_extra
                    for n in range(2, WISUN_DONGLE_MAX + 1):
                        cur = extras[n - 2] if n - 2 < len(extras) else BRouteCredential()
                        e_id = ui.input(f'#{n} B-Route ID', value=cur.id, placeholder='空 = 1 本目と同じ').classes('w-full')
                        e_pwd = ui.input(f'#{n} B-Route Password', value=cur.password,
                                         placeholder='空 = 1 本目と同じ').classes('w-full')
                        extra_inputs.append((e_id, e_pwd))

            # 1.5 Wi-Fi Settings Card (New)
            with ui.card().classes('w-96 p-4'):
                ui.label('Wi-Fi Settings').classes('text-lg font-bold mb-2')
                ui.label('Requires Restart').classes('text-xs text-red-500 mb-2')
                # Checkboxes for devices
                wifi_devs = settings.echonet.wifi_devices

                # Node Profile is always mandatory
                ui.checkbox('Node Profile (0x0EF0)', value=True).props('disable').classes('w-full')

                chk_sm = ui.checkbox('Smart Meter (0x0288)', value='smart_meter' in wifi_devs).classes('w-full')
                chk_solar = ui.checkbox('Solar Power (0x0279)', value='solar' in wifi_devs).classes('w-full')
                chk_battery = ui.checkbox('Storage Battery (0x027D)', value='battery' in wifi_devs).classes('w-full')
                chk_wh = ui.checkbox('Elec. Water Heater (0x026B)', value='water_heater' in wifi_devs).classes('w-full')
                chk_v2h = ui.checkbox('EV Charger/Discharger V2H (0x027E)', value='v2h' in wifi_devs).classes('w-full')
                chk_ac = ui.checkbox('Air Conditioner (0x0130)', value='air_conditioner' in wifi_devs).classes('w-full')
                chk_db = ui.checkbox('Distribution Board (0x0287)', value='distribution_board' in wifi_devs).classes('w-full')
                chk_iwh = ui.checkbox('Inst. Water Heater (0x0272)', value='instant_water_heater' in wifi_devs).classes('w-full')
                chk_fh = ui.checkbox('Floor Heater (0x027B)', value='floor_heater' in wifi_devs).classes('w-full')

                def on_fuel_cell_change(e):
                    if e.value:
                        chk_sm.set_value(False)
                        chk_solar.set_value(False)
                        chk_battery.set_value(False)
                        chk_wh.set_value(False)
                        chk_v2h.set_value(False)
                        chk_ac.set_value(False)
                        chk_iwh.set_value(True)
                        chk_db.set_value(False)
                        chk_fh.set_value(False)

                chk_fc = ui.checkbox('Fuel Cell (0x027C)', value='fuel_cell' in wifi_devs,
                                     on_change=on_fuel_cell_change).classes('w-full')
                ui.label('※ Fuel Cell 有効化のときは Inst. Water Heater も有効にし、他はすべて無効にすること').classes('text-xs text-orange-500 ml-6')

            # 1.6 Simulation & Weather Settings Card
            with ui.card().classes('w-96 p-4 flex-col'):
                ui.label('Simulation & Weather Settings (Coordinates)').classes('text-lg font-bold mb-2')
                
                # Input boxes
                with ui.row().classes('w-full items-center gap-2 mb-2'):
                    lat_input = ui.number('Latitude', value=settings.simulation.latitude, format='%.5f', step=0.00001).classes('flex-1')
                    lon_input = ui.number('Longitude', value=settings.simulation.longitude, format='%.5f', step=0.00001).classes('flex-1')
                
                ui.label('Map: Click to set coordinates').classes('text-sm text-gray-500 mb-1')
                
                # Leaflet map
                m = ui.leaflet(center=(settings.simulation.latitude, settings.simulation.longitude), zoom=10).classes('w-full h-48')
                marker = m.marker(latlng=(settings.simulation.latitude, settings.simulation.longitude))
                
                def on_map_click(e):
                    lat = e.args['latlng']['lat']
                    lon = e.args['latlng']['lng']
                    marker.move(lat, lon)
                    lat_input.set_value(lat)
                    lon_input.set_value(lon)
                    
                m.on('map-click', on_map_click)

            # 2. ECHONET Lite Property Settings
            with ui.column().classes('flex-1 min-w-[300px] gap-4'):

                # Common Properties
                with ui.card().classes('w-full p-4'):
                    ui.label('ECHONET Common').classes('text-lg font-bold mb-2')
                    maker_input = ui.input('Maker Code (0x8A)', value=settings.echonet.maker_code,
                                           placeholder='e.g. 000000').classes('w-full')

                # Node Profile
                with ui.card().classes('w-full p-4'):
                    ui.label('Node Profile (0x0EF001)').classes('text-lg font-bold mb-2')
                    np_id_input = ui.input('Identification Number (0x83)', value=settings.echonet.node_profile_id,
                                           placeholder='17 bytes hex').classes('w-full')

                # Smart Meter
                with ui.card().classes('w-full p-4'):
                    ui.label('Smart Meter (0x028801)').classes('text-lg font-bold mb-2')
                    sm_id_input = ui.input('Identification Number (0x83)', value=settings.echonet.smart_meter_id,
                                           placeholder='17 bytes hex').classes('w-full')

                # Solar
                with ui.card().classes('w-full p-4'):
                    ui.label('Solar Power (0x027901)').classes('text-lg font-bold mb-2')
                    solar_id_input = ui.input('Identification Number (0x83)', value=settings.echonet.solar_id,
                                              placeholder='17 bytes hex').classes('w-full')

                # Battery
                with ui.card().classes('w-full p-4'):
                    ui.label('Storage Battery (0x027D01)').classes('text-lg font-bold mb-2')
                    bat_id_input = ui.input('Identification Number (0x83)', value=settings.echonet.battery_id,
                                            placeholder='17 bytes hex').classes('w-full')
                    bat_cap_input = ui.number('Rated Capacity (0xD0) [Wh]', value=settings.echonet.battery_rated_capacity_wh,
                                              step=100).classes('w-full')
                    bat_charge_input = ui.number('Charge Power Limit [W]', value=settings.echonet.battery_charge_power_w,
                                                 step=100).classes('w-full')
                    bat_discharge_input = ui.number('Discharge Power Limit [W]', value=settings.echonet.battery_discharge_power_w,
                                                    step=100).classes('w-full')

                # Water Heater
                with ui.card().classes('w-full p-4'):
                    ui.label('Elec. Water Heater (0x026B01)').classes('text-lg font-bold mb-2')
                    wh_id_input = ui.input('Identification Number (0x83)', value=settings.echonet.water_heater_id,
                                           placeholder='17 bytes hex').classes('w-full')
                    wh_cap_input = ui.number('Tank Capacity (0xE2) [L]', value=settings.echonet.water_heater_tank_capacity,
                                             step=10).classes('w-full')
                    wh_power_input = ui.number('Heating Power [W]', value=settings.echonet.water_heater_power_w,
                                               step=100).classes('w-full')
                    wh_instant_chk = ui.checkbox('Report Instantaneous Power (0x84)',
                                                 value=settings.echonet.water_heater_instant_power).classes('w-full')

                # V2H
                with ui.card().classes('w-full p-4'):
                    ui.label('EV Charger/Discharger V2H (0x027E01)').classes('text-lg font-bold mb-2')
                    v2h_id_input = ui.input('Identification Number (0x83)', value=settings.echonet.v2h_id,
                                            placeholder='17 bytes hex').classes('w-full')
                    v2h_cap_input = ui.number('Battery Capacity (0xC0) [Wh]',
                                             value=settings.echonet.v2h_battery_capacity_wh,
                                             step=1000).classes('w-full')
                    v2h_charge_input = ui.number('Charge Power (0xEB) [W]',
                                                 value=settings.echonet.v2h_charge_power_w,
                                                 step=100).classes('w-full')
                    v2h_discharge_input = ui.number('Discharge Power (0xEC) [W]',
                                                    value=settings.echonet.v2h_discharge_power_w,
                                                    step=100).classes('w-full')

                # Air Conditioner
                with ui.card().classes('w-full p-4'):
                    ui.label('Air Conditioner (0x013001〜)').classes('text-lg font-bold mb-2')
                    ac_id_input = ui.input('Identification Number (0x83, 2 台目以降は末尾 +1, +2, ...)',
                                           value=settings.echonet.ac_id,
                                           placeholder='17 bytes hex').classes('w-full')
                    ac_count_input = ui.number(f'Number of units (1-{AIRCON_COUNT_MAX})', value=settings.echonet.ac_count,
                                               min=1, max=AIRCON_COUNT_MAX, step=1).classes('w-full')
                    ac_power_input = ui.number('Power Auto/Cool/Heat/Dehum (0x84) [W]',
                                               value=settings.echonet.ac_power_w,
                                               step=10).classes('w-full')

                # Distribution Board Metering
                with ui.card().classes('w-full p-4'):
                    ui.label('Distribution Board (0x028701)').classes('text-lg font-bold mb-2')
                    db_id_input = ui.input('Identification Number (0x83)', value=settings.echonet.distribution_board_id,
                                           placeholder='17 bytes hex').classes('w-full')

                # Instantaneous Water Heater
                with ui.card().classes('w-full p-4'):
                    ui.label('Inst. Water Heater (0x027201)').classes('text-lg font-bold mb-2')
                    iwh_id_input = ui.input('Identification Number (0x83)', value=settings.echonet.instant_water_heater_id,
                                            placeholder='17 bytes hex').classes('w-full')

                # Fuel Cell
                with ui.card().classes('w-full p-4'):
                    ui.label('Fuel Cell (0x027C01)').classes('text-lg font-bold mb-2')
                    fc_id_input = ui.input('Identification Number (0x83)', value=settings.echonet.fuel_cell_id,
                                           placeholder='17 bytes hex').classes('w-full')
                    fc_power_input = ui.number('Rated Power Generation Output (0xC2) [W]',
                                               value=settings.echonet.fuel_cell_rated_power_w,
                                               step=10).classes('w-full')

                # Floor Heater
                with ui.card().classes('w-full p-4'):
                    ui.label('Floor Heater (0x027B01〜)').classes('text-lg font-bold mb-2')
                    ui.label('※ Fuel Cell と同時には公開しない (エネファームのノード扱いになり検出されないため)').classes('text-xs text-orange-500')
                    fh_id_input = ui.input('Identification Number (0x83, 全エリア共通)', value=settings.echonet.floor_heater_id,
                                           placeholder='17 bytes hex').classes('w-full')
                    fh_areas_input = ui.number('Number of areas (1-6)', value=settings.echonet.floor_heater_areas,
                                               min=1, max=FLOOR_HEATER_AREAS_MAX, step=1).classes('w-full')
                    fh_variant_select = ui.select({
                        'rinnai': 'rinnai: E1 (レベル) + D1 (0x31〜) + E2',
                        'no_d1': 'no_d1: E1 + E2、D1 なし・上限に丸める',
                        'celsius': 'celsius: E0 (°C) + E2',
                    }, label='Variant', value=settings.echonet.floor_heater_variant
                       if settings.echonet.floor_heater_variant in FLOOR_HEATER_VARIANTS else 'rinnai').classes('w-full')
                    fh_max_input = ui.number('Max level of E1 (1-15, rinnai: D1 / no_d1: 丸める上限)',
                                             value=settings.echonet.floor_heater_max_level,
                                             min=1, max=FLOOR_HEATER_LEVEL_MAX, step=1).classes('w-full')
                    fh_power_input = ui.number('Power per running area [W]', value=settings.echonet.floor_heater_area_power_w,
                                               step=10).classes('w-full')

        def save_settings():
            settings.communication.b_route_id = id_input.value
            settings.communication.b_route_password = pwd_input.value
            settings.communication.wi_sun_dongle = dongle_select.value or 'auto'
            settings.communication.wi_sun_use_all_dongles = bool(use_all_chk.value)
            extra_creds = [BRouteCredential(id=(e_id.value or '').strip(), password=(e_pwd.value or '').strip())
                           for e_id, e_pwd in extra_inputs]
            while extra_creds and not (extra_creds[-1].id or extra_creds[-1].password):
                extra_creds.pop()  # 後ろの空の行は保存しない
            settings.communication.b_route_extra = extra_creds

            # Save Wi-Fi Devices
            new_wifi_devs = []
            if chk_sm.value: new_wifi_devs.append('smart_meter')
            if chk_solar.value: new_wifi_devs.append('solar')
            if chk_battery.value: new_wifi_devs.append('battery')
            if chk_wh.value: new_wifi_devs.append('water_heater')
            if chk_v2h.value: new_wifi_devs.append('v2h')
            if chk_ac.value: new_wifi_devs.append('air_conditioner')
            if chk_db.value: new_wifi_devs.append('distribution_board')
            if chk_iwh.value: new_wifi_devs.append('instant_water_heater')
            if chk_fc.value: new_wifi_devs.append('fuel_cell')
            if chk_fh.value: new_wifi_devs.append('floor_heater')
            settings.echonet.wifi_devices = new_wifi_devs

            settings.echonet.maker_code = maker_input.value
            settings.echonet.node_profile_id = np_id_input.value
            settings.echonet.solar_id = solar_id_input.value
            settings.echonet.battery_id = bat_id_input.value
            settings.echonet.battery_rated_capacity_wh = float(bat_cap_input.value or 0)
            settings.echonet.battery_charge_power_w = float(bat_charge_input.value or 0)
            settings.echonet.battery_discharge_power_w = float(bat_discharge_input.value or 0)
            settings.echonet.water_heater_id = wh_id_input.value
            settings.echonet.water_heater_tank_capacity = int(wh_cap_input.value or 0)
            settings.echonet.water_heater_power_w = float(wh_power_input.value or 0)
            settings.echonet.water_heater_instant_power = bool(wh_instant_chk.value)
            settings.echonet.smart_meter_id = sm_id_input.value
            settings.echonet.v2h_id = v2h_id_input.value
            settings.echonet.v2h_battery_capacity_wh = float(v2h_cap_input.value or 0)
            settings.echonet.v2h_charge_power_w = float(v2h_charge_input.value or 0)
            settings.echonet.v2h_discharge_power_w = float(v2h_discharge_input.value or 0)
            settings.echonet.ac_id = ac_id_input.value
            settings.echonet.ac_power_w = float(ac_power_input.value or 0)
            settings.echonet.ac_count = max(1, min(AIRCON_COUNT_MAX, int(ac_count_input.value or 1)))
            settings.echonet.instant_water_heater_id = iwh_id_input.value
            settings.echonet.fuel_cell_id = fc_id_input.value
            settings.echonet.fuel_cell_rated_power_w = float(fc_power_input.value or 0)
            settings.echonet.distribution_board_id = db_id_input.value
            settings.echonet.floor_heater_id = fh_id_input.value
            settings.echonet.floor_heater_areas = max(1, min(FLOOR_HEATER_AREAS_MAX, int(fh_areas_input.value or 2)))
            settings.echonet.floor_heater_variant = fh_variant_select.value or 'rinnai'
            settings.echonet.floor_heater_max_level = max(1, min(FLOOR_HEATER_LEVEL_MAX, int(fh_max_input.value or 9)))
            settings.echonet.floor_heater_area_power_w = float(fh_power_input.value or 0)
            
            settings.simulation.latitude = float(lat_input.value or settings.simulation.latitude)
            settings.simulation.longitude = float(lon_input.value or settings.simulation.longitude)

            settings.save_to_yaml()
            ui.notify('Settings saved. Please restart the application.', type='positive')

        def reset_settings():
            user_path = "config/user_settings.yaml"
            if os.path.exists(user_path):
                os.remove(user_path)
                ui.notify('Settings reset to defaults. Please restart the application.', type='warning')
            else:
                ui.notify('Already using default settings.', type='info')

        with actions_row:
            ui.button('Save Settings', on_click=save_settings).classes('flex-1')
            ui.button('Reset to Defaults', on_click=reset_settings, color='red').classes('flex-1 ml-4')
