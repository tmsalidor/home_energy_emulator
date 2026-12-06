import asyncio
import logging
import socket
import struct
from src.config.settings import settings
from src.core.echonet import wifi_echonet_ctrl, wisun_echonet_ctrl
from src.core.adapters import SolarAdapter, BatteryAdapter, NodeProfileAdapter, SmartMeterAdapter, ElectricWaterHeaterAdapter, V2HAdapter, AirConditionerAdapter, InstantWaterHeaterAdapter, FuelCellAdapter, DistributionBoardAdapter, FloorHeaterAreaAdapter, offset_identifier
from src.core.echonet import EchonetController
from src.core.wisun import start_wisun_dongles
from src.core.engine import engine

logger = logging.getLogger("uvicorn")

class EchonetProtocol(asyncio.DatagramProtocol):
    def connection_made(self, transport):
        self.transport = transport
        logger.info(f"ECHONET Lite UDP Server (Wi-Fi) listening on port {settings.communication.echonet_port}")

    def datagram_received(self, data, addr):
        # Dispatch to Wi-Fi controller
        # Note: addr is (ip, port)
        res = wifi_echonet_ctrl.handle_packet(data, addr)
        if res:
            self.transport.sendto(res, addr)

def setup_wisun_controller(ctrl: EchonetController, index: int):
    """index 本目 (0 始まり) の Wi-SUN ドングルのノードを登録する。

    どのドングルもノードプロファイルとスマートメーター 0x028801 を 1 つずつ持つ別ノード。
    計測値は共通の engine.smart_meter、識別番号 (0x83) はノード・メーターとも末尾に index を足した値。
    """
    instances = [(0x02, 0x88, 0x01)]
    node_id = offset_identifier(settings.echonet.node_profile_id, index)
    ctrl.register_instance(0x0E, 0xF0, 0x01, NodeProfileAdapter(instances, config_id=node_id))
    ctrl.register_instance(0x02, 0x88, 0x01, SmartMeterAdapter(engine.smart_meter, index))


async def start_echonet_service():
    # --- 1. Wi-Fi Controller Setup (Solar + Battery) ---
    # --- 1. Wi-Fi Controller Setup (Solar + Battery) ---
    # Node Profile for Wi-Fi: Solar(0279) and Battery(027D)
    
    wifi_instances = []
    
    # Always check settings for enabled devices
    enabled_devs = settings.echonet.wifi_devices

    # 床暖房: 燃料電池と瞬間式給湯器が同じノードにあると、Nature はエネファームのノードとして扱い、
    # 床暖房をグループに入れない。燃料電池と同時には公開しない
    floor_heater_enabled = 'floor_heater' in enabled_devs
    if floor_heater_enabled and 'fuel_cell' in enabled_devs:
        logger.warning("Floor Heater is not registered because Fuel Cell is enabled (the node would be treated as ENE-FARM)")
        floor_heater_enabled = False
    floor_heater_instances = [(0x02, 0x7B, i + 1) for i in range(len(engine.floor_heater.areas))] if floor_heater_enabled else []
    
    if 'smart_meter' in enabled_devs:
        wifi_instances.append((0x02, 0x88, 0x01))

    if 'solar' in enabled_devs:
        wifi_instances.append((0x02, 0x79, 0x01))
        
    if 'battery' in enabled_devs:
        wifi_instances.append((0x02, 0x7D, 0x01))

    if 'water_heater' in enabled_devs:
        wifi_instances.append((0x02, 0x6B, 0x01))

    if 'v2h' in enabled_devs:
        wifi_instances.append((0x02, 0x7E, 0x01))

    if 'air_conditioner' in enabled_devs:
        # エアコンは 1 台 = 1 instance (0x013001〜0x013004)
        wifi_instances.extend((0x01, 0x30, i + 1) for i in range(len(engine.air_conditioners)))

    if 'distribution_board' in enabled_devs:
        wifi_instances.append((0x02, 0x87, 0x01))

    if 'instant_water_heater' in enabled_devs:
        wifi_instances.append((0x02, 0x72, 0x01))

    if 'fuel_cell' in enabled_devs:
        wifi_instances.append((0x02, 0x7C, 0x01))

    wifi_instances.extend(floor_heater_instances)

    wifi_echonet_ctrl.register_instance(0x0E, 0xF0, 0x01, NodeProfileAdapter(wifi_instances))
    
    if 'smart_meter' in enabled_devs:
        # Wi-Fi側にも Smart Meter を登録（engine.smart_meter は Wi-SUN 側と共通インスタンス）
        wifi_echonet_ctrl.register_instance(0x02, 0x88, 0x01, SmartMeterAdapter(engine.smart_meter))

    if 'solar' in enabled_devs:
        wifi_echonet_ctrl.register_instance(0x02, 0x79, 0x01, SolarAdapter(engine.solar))
        
    if 'battery' in enabled_devs:
        wifi_echonet_ctrl.register_instance(0x02, 0x7D, 0x01, BatteryAdapter(engine.battery))

    if 'water_heater' in enabled_devs:
        wifi_echonet_ctrl.register_instance(0x02, 0x6B, 0x01, ElectricWaterHeaterAdapter(engine.water_heater))

    if 'v2h' in enabled_devs:
        wifi_echonet_ctrl.register_instance(0x02, 0x7E, 0x01, V2HAdapter(engine.v2h))

    if 'air_conditioner' in enabled_devs:
        for i, ac in enumerate(engine.air_conditioners):
            wifi_echonet_ctrl.register_instance(0x01, 0x30, i + 1, AirConditionerAdapter(ac, i))

    if 'distribution_board' in enabled_devs:
        wifi_echonet_ctrl.register_instance(0x02, 0x87, 0x01, DistributionBoardAdapter(
            engine.distribution_board,
            engine.smart_meter,
            engine.water_heater,
            engine.air_conditioners,  # CH2 は全台の合計
            engine.floor_heater if floor_heater_enabled else None
        ))

    if 'instant_water_heater' in enabled_devs:
        wifi_echonet_ctrl.register_instance(0x02, 0x72, 0x01, InstantWaterHeaterAdapter(engine.instant_water_heater))

    if 'fuel_cell' in enabled_devs:
        wifi_echonet_ctrl.register_instance(0x02, 0x7C, 0x01, FuelCellAdapter(engine.fuel_cell, engine.instant_water_heater))

    for (group, code, inst), area in zip(floor_heater_instances, engine.floor_heater.areas):
        wifi_echonet_ctrl.register_instance(group, code, inst, FloorHeaterAreaAdapter(area))
    
    # --- 2. Wi-SUN Controller Setup (Smart Meter) ---
    # Node Profile for Wi-SUN: Smart Meter(0288)
    # 1 本目のドングルのノード。2 本目以降は start_wisun_dongles() がドングルを見つけてから登録する
    setup_wisun_controller(wisun_echonet_ctrl, 0)

    
    # --- 3. Start UDP Server (Wi-Fi) with Multicast Support ---
    try:
        loop = asyncio.get_running_loop()
        
        # Create Socket manually for Multicast
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        
        # Bind to all interfaces
        sock.bind(('0.0.0.0', settings.communication.echonet_port))
        
        # Join Multicast Group 224.0.23.0
        mreq = struct.pack("4sl", socket.inet_aton("224.0.23.0"), socket.INADDR_ANY)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
        
        # Set Multicast TTL
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        
        await loop.create_datagram_endpoint(
            lambda: EchonetProtocol(),
            sock=sock
        )
        logger.info("ECHONET Lite UDP Server started with Multicast (224.0.23.0) support.")

        # --- 3.5 Send Instance List Notification (INF) ---
        # Announce presence to the network via Multicast
        try:
            # 1. Get Instance List (D5) from Node Profile
            # Node Profile instance tuple: (0x0E, 0xF0, 0x01)
            node_profile = wifi_echonet_ctrl._objects.get((0x0E, 0xF0, 0x01))
            if node_profile:
                d5_value = node_profile.get_property(0xD5) # Instance List Notification
                if d5_value:
                    # 2. Build ECHONET Lite Frame (Format 1)
                    # EHD(2) + TID(2) + SEOJ(3) + DEOJ(3) + ESV(1) + OPC(1) + EPC(1) + PDC(1) + EDT(N)
                    tid = b'\x00\x00' # Transaction ID
                    seoj = b'\x0E\xF0\x01' # Source: Node Profile
                    deoj = b'\x0E\xF0\x01' # Dest: Node Profile (Broadcast to all nodes)
                    esv = b'\x73' # INF (Property Value Notification)
                    opc = b'\x01'
                    epc = b'\xD5'
                    pdc = bytes([len(d5_value)])
                    edt = d5_value
                    
                    frame = b'\x10\x81' + tid + seoj + deoj + esv + opc + epc + pdc + edt
                    
                    # 3. Send to Multicast
                    sock.sendto(frame, ('224.0.23.0', 3610))
                    logger.info("Sent Initial Instance List Notification (INF) to 224.0.23.0:3610")
        except Exception as e:
            logger.error(f"Failed to send initial announcement: {e}")
            
    except Exception as e:
        logger.error(f"Failed to start UDP server: {e}")

    # 4. Start Wi-SUN Manager (B-Route)
    # ドングル 1 本 = スマートメーター 1 台。wi_sun_use_all_dongles なら他のドングルも使う
    asyncio.create_task(start_wisun_dongles(setup_wisun_controller))
