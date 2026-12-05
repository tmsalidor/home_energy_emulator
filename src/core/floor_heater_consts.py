# 床暖房プロパティ定数
# ECHONET Lite クラスコード：0x027B
# 1 エリア = 1 instance (0x027B01, 0x027B02, ...)。どのエリアも同じ値を返す。
# EPC (Hex) -> EDT (List of Hex)
#
# 型によって変わるプロパティ (0x80, 0xD1, 0xE0, 0xE1, 0xE2, プロパティマップ 0x9D/0x9E/0x9F) は
# FloorHeaterAreaAdapter で作る。

USER_JSON_FLOOR_HEATER = [
    {"epc": 0x81, "edt": [0x00]},                    # 設置場所: 未設定
    {"epc": 0x82, "edt": [0x00, 0x00, 0x4A, 0x00]},  # 規格 Version 情報: Release J
    {"epc": 0x88, "edt": [0x42]},                    # 異常発生状態: 異常なし
]

FLOOR_HEATER_STATIC_PROPS: dict[int, bytes] = {}
for item in USER_JSON_FLOOR_HEATER:
    FLOOR_HEATER_STATIC_PROPS[item['epc']] = bytes(item['edt'])

# 機種の型
# rinnai : 温度設定2 (E1, レベル) + 最大レベル (D1, リンナイ形式 0x31〜0x3F) + 室温 (E2)
# no_d1  : E1 + E2。D1 を返さず、上限を超える E1 は上限に丸める (コロナなど)
# celsius: 温度設定1 (E0, ℃) + E2 (長府など)
FLOOR_HEATER_VARIANTS = ("rinnai", "no_d1", "celsius")

# 型ごとの Get / Set できる EPC (0x80 以外の型による部分)
FLOOR_HEATER_VARIANT_GET_EPCS: dict[str, list[int]] = {
    "rinnai": [0xD1, 0xE1, 0xE2],
    "no_d1": [0xE1, 0xE2],
    "celsius": [0xE0, 0xE2],
}
FLOOR_HEATER_VARIANT_SET_EPCS: dict[str, list[int]] = {
    "rinnai": [0xE1],
    "no_d1": [0xE1],
    "celsius": [0xE0],
}

# 温度設定2 (E1) のレベル 1〜15 は 0x31〜0x3F
FLOOR_HEATER_LEVEL_OFFSET = 0x30
FLOOR_HEATER_LEVEL_MIN = 1
FLOOR_HEATER_LEVEL_MAX = 15
# 温度設定1 (E0) は 0〜50 ℃
FLOOR_HEATER_CELSIUS_MAX = 50
# E0 / E1 の自動
FLOOR_HEATER_AUTO = 0x41
# 1 ノードのエリア数の上限 (本番で見つかった最大が 6)
FLOOR_HEATER_AREAS_MAX = 6
