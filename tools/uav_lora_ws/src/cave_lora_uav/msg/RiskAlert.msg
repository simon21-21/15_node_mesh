# Risk / anomaly alert generated from the 15-node cave LoRa sensor network.
std_msgs/Header header

uint8 node_id            # 1..15 sensor point ID in the known cave layout
string point_name        # e.g. "P01".."P15" from point_map.json
uint8 node_kind          # 1=distance, 2=inclinometer, 4=environment, 5=temphum, 6=water
string node_kind_name    # sensor group name
string risk_level        # "normal", "warning", "high"
uint8 risk_level_code    # 0=normal, 1=warning, 2=high
float32 risk_score       # 0.0..100.0
string[] reasons         # human-readable anomaly reasons
uint16 sequence          # mesh packet sequence number
uint8 hops               # hop count heard by UAV E290
float32 rssi_dbm         # received signal strength at UAV
float32 snr_db           # signal-to-noise ratio at UAV
string source            # "local_analyzer" or "gateway_gear"
string detail_json       # JSON snapshot of key sensor values and alert metadata
